from __future__ import annotations

import base64
import json
import mimetypes
import os
import random
import re
import uuid
from email.parser import BytesParser
from email.policy import default as email_default_policy
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional, Tuple
from urllib.parse import parse_qs, urlparse

import config
from adapters import get_adapter, list_adapters
from database import Database
from ddex_exporter import generate_ddex_ern_xml
from legal_pages import render_privacy_page, render_support_page, render_terms_page
from qc_validator import inspect_audio_file, inspect_image_file, validate_release_qc
from shopify_auth import (
    build_shopify_embedded_admin_url,
    build_shopify_oauth_url,
    create_shopify_billing_subscription,
    create_shopify_session_token,
    exchange_shopify_oauth_code,
    is_valid_shop_domain,
    normalize_shop_domain,
    shop_to_instance_id,
    verify_shopify_hmac,
    verify_shopify_session_token,
    verify_shopify_webhook_hmac,
)
from wix_auth import (
    build_wix_oauth_install_url,
    exchange_wix_oauth_code,
    map_wix_vendor_product_to_plan,
    verify_wix_instance,
)


def _safe_filename(original: str, fallback_ext: str) -> str:
    stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", Path(original or "file").stem)[:40] or "asset"
    ext = Path(original or "").suffix.lower()
    if not re.match(r"^\.[a-z0-9]{1,5}$", ext):
        ext = fallback_ext
    return f"{stem}_{uuid.uuid4().hex[:8]}{ext}"


def _parse_multipart(content_type: str, body: bytes) -> Tuple[Optional[str], Optional[bytes], Dict[str, str]]:
    """Parse multipart/form-data cleanly using Python stdlib email.parser (Python 3.9+ safe)."""
    header_block = f"Content-Type: {content_type}\r\nMIME-Version: 1.0\r\n\r\n".encode("utf-8")
    msg = BytesParser(policy=email_default_policy).parsebytes(header_block + body)
    filename = None
    file_bytes = None
    fields: Dict[str, str] = {}
    if msg.is_multipart():
        for part in msg.iter_parts():
            disp = part.get_content_disposition()
            if disp != "form-data":
                continue
            name = part.get_param("name", header="content-disposition")
            part_fn = part.get_filename()
            payload = part.get_payload(decode=True) or b""
            if part_fn:
                filename = part_fn
                file_bytes = payload
            elif name:
                fields[name] = payload.decode("utf-8", errors="replace")
    return filename, file_bytes, fields


class SoundBridgeHandler(BaseHTTPRequestHandler):
    db: Database = None  # type: ignore[assignment]
    server_version = "SoundBridgeWixApp/1.0"

    def log_message(self, format: str, *args: Any) -> None:
        if os.environ.get("QUIET_LOGS") == "1":
            return
        super().log_message(format, *args)

    # ---- Helpers ----
    def _set_common_headers(self, shop_origin: Optional[str] = None) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, PATCH, DELETE, OPTIONS")
        self.send_header(
            "Access-Control-Allow-Headers",
            "Content-Type, Authorization, X-Wix-Instance, X-Shopify-Token",
        )
        # Allow embedding inside Wix Dashboard/Editor/Studio AND Shopify Admin/Storefronts
        if shop_origin and is_valid_shop_domain(shop_origin):
            csp = f"frame-ancestors https://{normalize_shop_domain(shop_origin)} https://admin.shopify.com 'self'"
        else:
            csp = (
                "frame-ancestors 'self' https://*.wix.com https://*.editorx.com https://*.wixstudio.com "
                "https://*.wixsite.com https://*.myshopify.com https://admin.shopify.com http://localhost:* http://127.0.0.1:*"
            )
        self.send_header("Content-Security-Policy", csp)

    def _send_json(self, data: Any, status: int = 200) -> None:
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self._set_common_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _send_bytes(
        self,
        data: bytes,
        content_type: str,
        status: int = 200,
        extra_headers: Optional[Dict[str, str]] = None,
        shop_origin: Optional[str] = None,
    ) -> None:
        self.send_response(status)
        self._set_common_headers(shop_origin=shop_origin)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _serve_file(self, file_path: Path, shop_origin: Optional[str] = None) -> None:
        if not file_path.exists() or not file_path.is_file():
            self._send_json({"error": "Not found"}, status=404)
            return
        mime, _ = mimetypes.guess_type(str(file_path))
        if file_path.suffix == ".js":
            mime = "application/javascript; charset=utf-8"
        elif file_path.suffix == ".css":
            mime = "text/css; charset=utf-8"
        elif file_path.suffix == ".html":
            mime = "text/html; charset=utf-8"
        elif file_path.suffix == ".wav":
            mime = "audio/wav"
        elif file_path.suffix == ".flac":
            mime = "audio/flac"
        data = file_path.read_bytes()
        self._send_bytes(
            data,
            mime or "application/octet-stream",
            extra_headers={"Accept-Ranges": "bytes", "Cache-Control": "no-cache"},
            shop_origin=shop_origin,
        )

    def _serve_shopify_dashboard(self, clean_shop: str, session_tok: str = "", host_param: str = "") -> None:
        """Render the embedded Shopify dashboard directly with Shopify App Bridge CDN script first in <head>."""
        html = (config.STATIC_DIR / "dashboard.html").read_text(encoding="utf-8")
        api_key = (config.SHOPIFY_API_KEY or "").strip()
        boot_json = json.dumps(
            {
                "platform": "shopify",
                "shop": clean_shop,
                "host": host_param,
                "shopify_token": session_tok,
            },
            separators=(",", ":"),
        ).replace("</", "<\\/")
        bridge_head = (
            "<head>\n"
            f'  <meta name="shopify-api-key" content="{api_key}" />\n'
            '  <script src="https://cdn.shopify.com/shopifycloud/app-bridge.js"></script>\n'
            f"  <script>window.__SOUNDBRIDGE_BOOT__ = {boot_json};</script>"
        )
        html = html.replace("<head>", bridge_head, 1)
        html = (
            html.replace("SoundBridge — Wix Music Distribution Dashboard", "SoundBridge — Shopify Music Distribution")
            .replace("Music Distribution for Wix", "Music Distribution for Shopify")
            .replace("Plans, DSPs &amp; Wix Embed", "Plans, DSPs &amp; Shopify Embed")
            .replace("Distribute releases to 150+ DSPs directly from your Wix site", "Distribute releases to 150+ DSPs directly from your Shopify store")
            .replace("Wix Instance: —", f"Shopify: {clean_shop}")
        )
        self._send_bytes(
            html.encode("utf-8"),
            "text/html; charset=utf-8",
            extra_headers={"Cache-Control": "no-store"},
            shop_origin=clean_shop,
        )

    def _read_body(self) -> bytes:
        length = int(self.headers.get("Content-Length") or 0)
        if length > config.MAX_UPLOAD_BYTES:
            raise ValueError("Payload exceeds maximum upload limit.")
        return self.rfile.read(length) if length > 0 else b""

    def _read_json(self) -> Dict[str, Any]:
        raw = self._read_body()
        if not raw:
            return {}
        return json.loads(raw.decode("utf-8"))

    def _resolve_wix_context(self, query: Dict[str, list]) -> Optional[Dict[str, Any]]:
        # Check Shopify JWT session token first (supports Shopify Embedded Admin seamlessly)
        shopify_tok = (
            self.headers.get("X-Shopify-Token")
            or (query.get("shopify_token") or [None])[0]
        )
        if not shopify_tok:
            auth_hdr = self.headers.get("Authorization") or ""
            if auth_hdr.lower().startswith("bearer ") and not auth_hdr[7:].strip().startswith("sb_art_"):
                shopify_tok = auth_hdr[7:].strip()

        if shopify_tok:
            sctx = verify_shopify_session_token(shopify_tok)
            if not sctx.get("valid"):
                self._send_json({"error": sctx.get("error", "Unauthorized Shopify session")}, status=401)
                return None
            instance_id = sctx["instanceId"]
            tenant = self.db.ensure_tenant(instance_id)
            if tenant["site_name"] == "Nova Wave Records (Wix)":
                tenant = self.db.update_tenant(instance_id, {"site_name": sctx["shop"]})
            sctx["tenant"] = tenant
            return sctx

        token = (
            self.headers.get("X-Wix-Instance")
            or (query.get("instance") or [None])[0]
            or (query.get("instanceId") or [None])[0]
        )
        ctx = verify_wix_instance(token)
        if not ctx.get("valid"):
            self._send_json({"error": ctx.get("error", "Unauthorized Wix instance")}, status=401)
            return None

        instance_id = ctx["instanceId"]
        vendor_plan = map_wix_vendor_product_to_plan(ctx.get("vendorProductId")) if ctx.get("vendorProductId") else None
        tenant = self.db.ensure_tenant(instance_id, plan_id=vendor_plan)
        if instance_id == "demo-wix-site" or config.WIX_SANDBOX_MODE:
            self.db.seed_demo_data(instance_id)
            tenant = self.db.ensure_tenant(instance_id)
        ctx["platform"] = "wix"
        ctx["tenant"] = tenant
        return ctx

    def _resolve_portal_instance_id(self, query: Dict[str, list]) -> str:
        raw = (
            self.headers.get("X-Wix-Instance")
            or (query.get("instance") or [None])[0]
            or (query.get("instanceId") or [None])[0]
            or "demo-wix-site"
        )
        parsed = verify_wix_instance(raw)
        instance_id = parsed.get("instanceId") if parsed.get("valid") else raw
        self.db.ensure_tenant(instance_id)
        if instance_id == "demo-wix-site" or config.WIX_SANDBOX_MODE:
            self.db.seed_demo_data(instance_id)
        return instance_id

    def _require_portal_session(self) -> Optional[Dict[str, Any]]:
        auth = self.headers.get("Authorization") or ""
        token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
        sess = self.db.get_portal_session(token)
        if not sess:
            self._send_json({"error": "Please sign in to your Artist Portal account."}, status=401)
            return None
        return sess

    def _handle_upload(self, kind: str) -> None:
        ctype = self.headers.get("Content-Type") or ""
        try:
            raw = self._read_body()
            if "multipart/form-data" in ctype:
                orig_name, file_bytes, _ = _parse_multipart(ctype, raw)
            else:
                payload = json.loads(raw.decode("utf-8"))
                orig_name = payload.get("filename") or ("cover.png" if kind == "artwork" else "track.wav")
                b64 = payload.get("data_base64") or ""
                if "," in b64:
                    b64 = b64.split(",", 1)[1]
                file_bytes = base64.b64decode(b64)
        except Exception as exc:
            return self._send_json({"error": f"Upload parsing failed: {exc}"}, status=400)

        if not file_bytes:
            return self._send_json({"error": "No file data received."}, status=400)

        fallback_ext = ".png" if kind == "artwork" else ".wav"
        saved_name = _safe_filename(orig_name or "upload", fallback_ext)
        dest = self.db.upload_dir / saved_name
        dest.write_bytes(file_bytes)

        meta = inspect_image_file(dest) if kind == "artwork" else inspect_audio_file(dest)
        return self._send_json(
            {
                "ok": True,
                "filename": saved_name,
                "url": f"/uploads/{saved_name}",
                "meta": meta,
            },
            status=201,
        )

    # ---- HTTP Methods ----
    def do_OPTIONS(self) -> None:
        self.send_response(HTTPStatus.NO_CONTENT)
        self._set_common_headers()
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        # HTML pages
        if path in ("/", "/index.html"):
            return self._serve_file(config.STATIC_DIR / "index.html")
        if path in ("/dashboard", "/dashboard/"):
            shop_q = (query.get("shop") or [""])[0]
            return self._serve_file(
                config.STATIC_DIR / "dashboard.html",
                shop_origin=shop_q if is_valid_shop_domain(shop_q) else None,
            )
        if path in ("/shopify", "/shopify/"):
            strict_query = parse_qs(parsed.query, keep_blank_values=True)
            raw_shop = (strict_query.get("shop") or [""])[0]
            if raw_shop and is_valid_shop_domain(raw_shop):
                clean_shop = normalize_shop_domain(raw_shop)
                host_param = (strict_query.get("host") or [""])[0]
                embedded = (strict_query.get("embedded") or [""])[0]
                id_token = (strict_query.get("id_token") or [""])[0]

                # Verify Shopify query HMAC when present and configured
                if strict_query.get("hmac") and config.SHOPIFY_API_SECRET and not verify_shopify_hmac(strict_query):
                    return self._send_json({"error": "Invalid Shopify HMAC signature."}, status=401)

                inst_id = shop_to_instance_id(clean_shop)
                tenant = self.db.ensure_tenant(inst_id)
                if tenant["site_name"] == "Nova Wave Records (Wix)":
                    tenant = self.db.update_tenant(inst_id, {"site_name": clean_shop})

                # 1. Shopify Managed Installation: Shopify passes a signed `id_token` JWT directly on load
                if id_token:
                    tok_check = verify_shopify_session_token(id_token)
                    if config.SHOPIFY_API_SECRET and not tok_check.get("valid"):
                        return self._send_json({"error": tok_check.get("error", "Invalid Shopify id_token")}, status=401)
                    return self._serve_shopify_dashboard(clean_shop, session_tok=id_token, host_param=host_param)

                # 2. Top-level install / OAuth check (no embedded=1): immediately redirect to Shopify OAuth
                if embedded != "1" and config.SHOPIFY_API_KEY and config.SHOPIFY_API_SECRET:
                    state_nonce = uuid.uuid4().hex
                    install_url = build_shopify_oauth_url(clean_shop, state_nonce)
                    self.send_response(302)
                    self.send_header("Location", install_url)
                    self.end_headers()
                    return

                # 3. Embedded Shopify Admin load: render dashboard directly with App Bridge CDN script
                session_tok = create_shopify_session_token(clean_shop)
                return self._serve_shopify_dashboard(clean_shop, session_tok=session_tok, host_param=host_param)
            # Standalone Shopify install landing page
            install_html = (
                '<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                '<title>SoundBridge for Shopify</title>'
                '<style>body{margin:0;font-family:-apple-system,BlinkMacSystemFont,sans-serif;background:#0f172a;color:#fff;min-height:100vh;display:grid;place-items:center;padding:20px}'
                '.box{background:#1e293b;border:1px solid #334155;border-radius:16px;padding:32px;max-width:440px;width:100%;box-shadow:0 20px 50px rgba(0,0,0,.35)}'
                'input{width:100%;padding:11px 13px;border-radius:9px;border:1px solid #475569;background:#0f172a;color:#fff;font-size:14px;box-sizing:border-box;margin:12px 0}'
                'button{width:100%;padding:11px;border-radius:999px;border:none;background:#116dff;color:#fff;font-weight:700;font-size:14px;cursor:pointer}</style></head>'
                '<body><div class="box"><h2 style="margin:0 0 8px">SoundBridge for Shopify</h2>'
                '<p style="margin:0 0 14px;color:#94a3b8;font-size:13.5px">Enter your Shopify store domain to install or open your Music Distribution Dashboard.</p>'
                '<form action="/api/shopify/install" method="GET">'
                '<input name="shop" required placeholder="your-store.myshopify.com" />'
                '<button type="submit">Continue with Shopify →</button></form></div></body></html>'
            ).encode("utf-8")
            return self._send_bytes(install_html, "text/html; charset=utf-8")
        if path in ("/portal", "/portal/"):
            return self._serve_file(config.STATIC_DIR / "portal.html")
        if path in ("/widget", "/widget/") or path.startswith("/smartlink/"):
            return self._serve_file(config.STATIC_DIR / "widget.html")
        if path in ("/widget-settings", "/widget-settings/"):
            return self._serve_file(config.STATIC_DIR / "widget-settings.html")
        if path in ("/privacy", "/privacy/"):
            return self._send_bytes(render_privacy_page().encode("utf-8"), "text/html; charset=utf-8")
        if path in ("/terms", "/terms/"):
            return self._send_bytes(render_terms_page().encode("utf-8"), "text/html; charset=utf-8")
        if path in ("/support", "/support/"):
            return self._send_bytes(render_support_page().encode("utf-8"), "text/html; charset=utf-8")

        # Static & uploaded assets
        if path.startswith("/static/"):
            rel = Path(path[len("/static/") :]).as_posix().lstrip("/")
            target = (config.STATIC_DIR / rel).resolve()
            if str(target).startswith(str(config.STATIC_DIR.resolve())):
                return self._serve_file(target)
            return self._send_json({"error": "Forbidden"}, status=403)

        if path.startswith("/uploads/"):
            fn = Path(path[len("/uploads/") :]).name
            target = (self.db.upload_dir / fn).resolve()
            if str(target).startswith(str(self.db.upload_dir.resolve())):
                return self._serve_file(target)
            return self._send_json({"error": "Forbidden"}, status=403)

        # Health check
        if path == "/api/health":
            return self._send_json({"ok": True, "app": config.APP_NAME, "sandbox": config.WIX_SANDBOX_MODE})

        # Wix OAuth Install & Callback
        if path == "/api/wix/install":
            token = (query.get("token") or ["demo-install-token"])[0]
            install_url = build_wix_oauth_install_url(token)
            if (query.get("format") or [""])[0] == "json" or not config.WIX_APP_ID:
                return self._send_json(
                    {
                        "install_url": install_url,
                        "configured": bool(config.WIX_APP_ID),
                        "note": "Configure WIX_APP_ID & WIX_APP_SECRET in .env to enable live Wix OAuth redirects.",
                    }
                )
            self.send_response(302)
            self.send_header("Location", install_url)
            self.end_headers()
            return

        if path == "/api/wix/callback":
            code = (query.get("code") or [""])[0]
            instance_id = (query.get("instanceId") or ["demo-wix-site"])[0]
            if not code:
                return self._send_json({"error": "Missing OAuth authorization code."}, status=400)
            tokens = exchange_wix_oauth_code(code)
            self.db.update_tenant(
                instance_id,
                {
                    "wix_access_token": tokens.get("access_token", ""),
                    "wix_refresh_token": tokens.get("refresh_token", ""),
                },
            )
            access_token = tokens.get("access_token", "")
            if access_token and not tokens.get("sandbox") and (query.get("format") or [""])[0] != "json":
                from urllib.parse import urlencode
                close_url = f"https://www.wix.com/installer/close-window?{urlencode({'access_token': access_token})}"
                self.send_response(302)
                self.send_header("Location", close_url)
                self.end_headers()
                return
            return self._send_json({"ok": True, "instanceId": instance_id, "oauth": tokens})

        # Shopify OAuth Install, Callback & Billing Confirmation
        if path == "/api/shopify/install":
            raw_shop = (query.get("shop") or [""])[0]
            if not is_valid_shop_domain(raw_shop):
                return self._send_json({"error": "Invalid Shopify store domain. Use your-store.myshopify.com."}, status=400)
            clean_shop = normalize_shop_domain(raw_shop)
            state_nonce = uuid.uuid4().hex
            install_url = build_shopify_oauth_url(clean_shop, state_nonce)
            if (query.get("format") or [""])[0] == "json" or not config.SHOPIFY_API_KEY:
                return self._send_json(
                    {
                        "install_url": install_url,
                        "shop": clean_shop,
                        "configured": bool(config.SHOPIFY_API_KEY),
                        "note": "Add SHOPIFY_API_KEY and SHOPIFY_API_SECRET in Render Environment for live Shopify OAuth.",
                    }
                )
            self.send_response(302)
            self.send_header("Location", install_url)
            self.end_headers()
            return

        if path == "/api/shopify/callback":
            strict_query = parse_qs(parsed.query, keep_blank_values=True)
            raw_shop = (strict_query.get("shop") or [""])[0]
            code = (strict_query.get("code") or [""])[0]
            host_param = (strict_query.get("host") or [""])[0]
            if not is_valid_shop_domain(raw_shop) or not code:
                return self._send_json({"error": "Missing or invalid Shopify shop/code."}, status=400)
            if config.SHOPIFY_API_SECRET and not verify_shopify_hmac(strict_query):
                return self._send_json({"error": "Shopify OAuth HMAC verification failed."}, status=401)
            clean_shop = normalize_shop_domain(raw_shop)
            tokens = exchange_shopify_oauth_code(clean_shop, code)
            inst_id = shop_to_instance_id(clean_shop)
            self.db.ensure_tenant(inst_id)
            self.db.update_tenant(
                inst_id,
                {
                    "site_name": clean_shop,
                    "wix_access_token": tokens.get("access_token", ""),
                },
            )
            if config.SHOPIFY_API_KEY:
                dest = build_shopify_embedded_admin_url(clean_shop, host_param)
            else:
                session_tok = create_shopify_session_token(clean_shop)
                from urllib.parse import urlencode
                dest = f"/dashboard?{urlencode({'platform': 'shopify', 'shop': clean_shop, 'shopify_token': session_tok})}"
            self.send_response(302)
            self.send_header("Location", dest)
            self.end_headers()
            return

        if path == "/api/shopify/billing/confirm":
            raw_shop = (query.get("shop") or [""])[0]
            plan_id = (query.get("plan_id") or "").strip() if isinstance(query.get("plan_id"), str) else (query.get("plan_id") or [""])[0]
            if not is_valid_shop_domain(raw_shop) or plan_id not in config.BILLING_PLANS:
                return self._send_json({"error": "Invalid billing confirmation parameters."}, status=400)
            clean_shop = normalize_shop_domain(raw_shop)
            inst_id = shop_to_instance_id(clean_shop)
            self.db.ensure_tenant(inst_id)
            self.db.update_tenant(inst_id, {"plan_id": plan_id})
            session_tok = create_shopify_session_token(clean_shop)
            from urllib.parse import urlencode
            dest = f"/dashboard?{urlencode({'platform': 'shopify', 'shop': clean_shop, 'shopify_token': session_tok})}"
            self.send_response(302)
            self.send_header("Location", dest)
            self.end_headers()
            return

        # Public Smart Link / Site Widget API
        if path == "/api/public/widget":
            raw_instance = (query.get("instance") or query.get("instanceId") or ["demo-wix-site"])[0]
            parsed_ctx = verify_wix_instance(raw_instance)
            instance_id = parsed_ctx.get("instanceId") if parsed_ctx.get("valid") else raw_instance
            release_id = (query.get("release") or [None])[0]
            if instance_id == "demo-wix-site" or config.WIX_SANDBOX_MODE:
                self.db.seed_demo_data(instance_id)
            widget_cfg = self.db.get_widget_config(instance_id)
            target_release = None
            if release_id:
                target_release = self.db.get_release_public(release_id)
            if not target_release and widget_cfg.get("release_id"):
                target_release = self.db.get_release(instance_id, widget_cfg["release_id"])
            if not target_release:
                releases = self.db.list_releases(instance_id)
                target_release = next((r for r in releases if r["status"] in ("live", "delivered")), releases[0] if releases else None)
            return self._send_json(
                {
                    "config": widget_cfg,
                    "release": target_release,
                    "dsps": config.SUPPORTED_DSPS,
                }
            )

        # Public Artist Portal Config & Authenticated Artist Portal Bootstrap
        if path == "/api/portal/config":
            instance_id = self._resolve_portal_instance_id(query)
            tenant = self.db.ensure_tenant(instance_id)
            return self._send_json(
                {
                    "app_name": config.APP_NAME,
                    "site_name": tenant["site_name"],
                    "instance_id": instance_id,
                    "sandbox": config.WIX_SANDBOX_MODE,
                    "dsps": config.SUPPORTED_DSPS,
                    "genres": config.MUSIC_GENRES,
                }
            )

        if path == "/api/portal/me":
            sess = self._require_portal_session()
            if not sess:
                return
            instance_id = sess["instance_id"]
            artist_id = sess["artist_id"]
            tenant = self.db.ensure_tenant(instance_id)
            return self._send_json(
                {
                    "app_name": config.APP_NAME,
                    "site_name": tenant["site_name"],
                    "instance_id": instance_id,
                    "sandbox": bool(config.WIX_SANDBOX_MODE),
                    "account": {
                        "id": sess["account_id"],
                        "email": sess["email"],
                        "display_name": sess["display_name"],
                        "artist_id": artist_id,
                    },
                    "artist": sess["artist"],
                    "dsps": config.SUPPORTED_DSPS,
                    "genres": config.MUSIC_GENRES,
                    "releases": self.db.list_releases_for_artist(instance_id, artist_id),
                    "royalties": self.db.get_artist_royalties_summary(instance_id, artist_id, sess["email"]),
                    "presaves": self.db.list_presaves_for_artist(instance_id, artist_id),
                }
            )

        # Authenticated Wix Dashboard APIs
        ctx = self._resolve_wix_context(query)
        if not ctx:
            return
        instance_id = ctx["instanceId"]
        tenant = ctx["tenant"]

        if path == "/api/bootstrap":
            artists = self.db.list_artists(instance_id)
            releases = self.db.list_releases(instance_id)
            royalties = self.db.get_royalties_summary(instance_id)
            presaves = self.db.list_presaves(instance_id)
            widget_cfg = self.db.get_widget_config(instance_id)
            plan = config.BILLING_PLANS.get(tenant["plan_id"], config.BILLING_PLANS["free"])

            effective_tenant = dict(tenant)
            if not config.WIX_SANDBOX_MODE:
                prod_adapter = config.DEFAULT_DSP_ADAPTER if config.DEFAULT_DSP_ADAPTER != "sandbox" else "concierge"
                effective_tenant["dsp_adapter"] = prod_adapter

            return self._send_json(
                {
                    "app_name": config.APP_NAME,
                    "public_base_url": config.PUBLIC_BASE_URL,
                    "wix_context": {
                        "platform": ctx.get("platform", "wix"),
                        "shop": ctx.get("shop", ""),
                        "instanceId": instance_id,
                        "sandbox": bool(config.WIX_SANDBOX_MODE),
                        "permissions": ctx.get("permissions", "OWNER"),
                        "app_id_configured": bool(config.WIX_APP_ID),
                        "shopify_configured": bool(config.SHOPIFY_API_KEY),
                    },
                    "tenant": effective_tenant,
                    "current_plan": plan,
                    "plans": list(config.BILLING_PLANS.values()),
                    "dsps": config.SUPPORTED_DSPS,
                    "genres": config.MUSIC_GENRES,
                    "adapters": list_adapters(),
                    "artists": artists,
                    "releases": releases,
                    "royalties": royalties,
                    "presaves": presaves,
                    "widget_config": widget_cfg,
                }
            )

        if path == "/api/artists":
            return self._send_json({"artists": self.db.list_artists(instance_id)})

        if path == "/api/releases":
            status_filter = (query.get("status") or [None])[0]
            return self._send_json({"releases": self.db.list_releases(instance_id, status=status_filter)})

        m_ddex = re.match(r"^/api/releases/([^/]+)/ddex$", path)
        if m_ddex:
            rel_id = m_ddex.group(1)
            plan = config.BILLING_PLANS.get(tenant["plan_id"], config.BILLING_PLANS["free"])
            if not plan.get("ddex_export"):
                return self._send_json(
                    {"error": "DDEX ERN 4.3 XML export requires Indie Artist Pro or Label plan."},
                    status=403,
                )
            rel = self.db.get_release(instance_id, rel_id)
            if not rel:
                return self._send_json({"error": "Release not found."}, status=404)
            xml_str = generate_ddex_ern_xml(rel, rel.get("tracks", []))
            safe_title = re.sub(r"[^a-zA-Z0-9_-]+", "_", rel.get("title") or rel_id)
            return self._send_bytes(
                xml_str.encode("utf-8"),
                "application/xml; charset=utf-8",
                extra_headers={"Content-Disposition": f'attachment; filename="DDEX_ERN43_{safe_title}.xml"'},
            )

        m_rel = re.match(r"^/api/releases/([^/]+)$", path)
        if m_rel:
            rel = self.db.get_release(instance_id, m_rel.group(1))
            if not rel:
                return self._send_json({"error": "Release not found."}, status=404)
            return self._send_json({"release": rel})

        if path == "/api/royalties":
            return self._send_json(self.db.get_royalties_summary(instance_id))

        if path == "/api/presaves":
            return self._send_json({"presaves": self.db.list_presaves(instance_id)})

        if path == "/api/widget-config":
            return self._send_json({"config": self.db.get_widget_config(instance_id)})

        return self._send_json({"error": f"Unknown GET endpoint: {path}"}, status=404)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        # Public Webhook endpoint (Wix App Market events)
        if path == "/api/wix/webhooks":
            try:
                body = self._read_json()
            except Exception as exc:
                return self._send_json({"error": f"Invalid JSON: {exc}"}, status=400)
            event_type = body.get("eventType") or body.get("type") or "Unknown"
            instance_id = body.get("instanceId") or (body.get("data") or {}).get("instanceId") or ""
            self.db.log_webhook(instance_id, event_type, body)

            if instance_id:
                self.db.ensure_tenant(instance_id)
                data = body.get("data") or {}
                if event_type in ("PaidPlanPurchased", "PaidPlanChanged", "BillingPlanUpgraded"):
                    plan_id = map_wix_vendor_product_to_plan(data.get("vendorProductId") or data.get("planId"))
                    self.db.update_tenant(instance_id, {"plan_id": plan_id})
                elif event_type in ("PaidPlanAutoRenewalCancelled", "BillingPlanCancelled"):
                    self.db.update_tenant(instance_id, {"plan_id": "free"})
            return self._send_json({"received": True, "eventType": event_type})

        # Shopify Mandatory Compliance & App Lifecycle Webhooks (HMAC-SHA256 verified)
        if path == "/api/shopify/webhooks" or path.startswith("/api/shopify/webhooks/"):
            raw_body = self._read_body()
            hmac_hdr = self.headers.get("X-Shopify-Hmac-Sha256")
            if not verify_shopify_webhook_hmac(raw_body, hmac_hdr):
                return self._send_json({"error": "Invalid Shopify webhook HMAC signature."}, status=401)
            try:
                body = json.loads(raw_body.decode("utf-8")) if raw_body else {}
            except Exception:
                body = {}
            topic = (self.headers.get("X-Shopify-Topic") or path.split("/api/shopify/webhooks/")[-1] or "unknown").strip("/")
            shop_hdr = self.headers.get("X-Shopify-Shop-Domain") or body.get("shop_domain") or ""
            inst_id = shop_to_instance_id(shop_hdr) if is_valid_shop_domain(shop_hdr) else ""
            self.db.log_webhook(inst_id, f"shopify:{topic}", body)

            if inst_id:
                if topic == "app/uninstalled":
                    self.db.update_tenant(inst_id, {"wix_access_token": "", "plan_id": "free"})
                elif topic == "shop/redact":
                    self.db.delete_tenant(inst_id)
                elif topic == "customers/redact":
                    cust_email = (body.get("customer") or {}).get("email") or ""
                    if cust_email:
                        self.db.delete_presaves_by_email(inst_id, cust_email)
            return self._send_json({"received": True, "topic": topic})

        # Public fan Pre-Save & Smart Link click tracking
        if path == "/api/public/presave":
            try:
                body = self._read_json()
            except Exception as exc:
                return self._send_json({"error": str(exc)}, status=400)
            release_id = (body.get("release_id") or "").strip()
            email = (body.get("fan_email") or "").strip()
            if not release_id or "@" not in email:
                return self._send_json({"error": "Valid release_id and email are required."}, status=400)
            res = self.db.record_presave(
                release_id,
                fan_email=email,
                fan_name=body.get("fan_name") or "",
                preferred_dsp=body.get("preferred_dsp") or "spotify",
            )
            if not res:
                return self._send_json({"error": "Release not found."}, status=404)
            return self._send_json({"ok": True, "presave": res}, status=201)

        if path == "/api/public/click":
            try:
                body = self._read_json()
            except Exception:
                body = {}
            release_id = (body.get("release_id") or "").strip()
            if release_id:
                self.db.record_smartlink_click(release_id)
            return self._send_json({"ok": True})

        # ---- Public & Scoped Artist Portal POST Endpoints ----
        if path == "/api/portal/register":
            instance_id = self._resolve_portal_instance_id(query)
            try:
                body = self._read_json()
            except Exception as exc:
                return self._send_json({"error": str(exc)}, status=400)
            email = (body.get("email") or "").strip()
            password = str(body.get("password") or "")
            artist_name = (body.get("artist_name") or "").strip()
            if "@" not in email:
                return self._send_json({"error": "Please enter a valid email address."}, status=400)
            if len(password) < 6:
                return self._send_json({"error": "Password must be at least 6 characters."}, status=400)
            if not artist_name:
                return self._send_json({"error": "Artist or band name is required."}, status=400)
            try:
                res = self.db.register_portal_account(
                    instance_id,
                    email=email,
                    password=password,
                    artist_name=artist_name,
                    genre=body.get("genre") or "Pop",
                    instagram_handle=body.get("instagram_handle") or "",
                )
                return self._send_json(res, status=201)
            except ValueError as exc:
                return self._send_json({"error": str(exc)}, status=409)

        if path == "/api/portal/login":
            instance_id = self._resolve_portal_instance_id(query)
            try:
                body = self._read_json()
            except Exception as exc:
                return self._send_json({"error": str(exc)}, status=400)
            res = self.db.login_portal_account(
                instance_id,
                email=body.get("email") or "",
                password=str(body.get("password") or ""),
            )
            if not res:
                return self._send_json({"error": "Invalid email or password."}, status=401)
            return self._send_json(res)

        if path == "/api/portal/logout":
            auth = self.headers.get("Authorization") or ""
            if auth.lower().startswith("bearer "):
                self.db.logout_portal_session(auth[7:].strip())
            return self._send_json({"ok": True})

        if path in ("/api/portal/uploads/artwork", "/api/portal/uploads/audio"):
            if not self._require_portal_session():
                return
            return self._handle_upload("artwork" if path.endswith("artwork") else "audio")

        if path.startswith("/api/portal/"):
            sess = self._require_portal_session()
            if not sess:
                return
            instance_id = sess["instance_id"]
            artist_id = sess["artist_id"]
            artist = sess["artist"]
            try:
                body = self._read_json()
            except Exception as exc:
                return self._send_json({"error": f"Invalid JSON body: {exc}"}, status=400)

            if path == "/api/portal/qc-preview":
                draft = dict(body)
                draft["artist_id"] = artist_id
                draft["artist_name"] = artist["name"]
                qc = validate_release_qc(draft, body.get("tracks") or [], body.get("splits") or [], self.db.upload_dir)
                return self._send_json({"qc_report": qc})

            if path == "/api/portal/releases":
                if not (body.get("title") or "").strip():
                    return self._send_json({"error": "Release title is required."}, status=400)
                draft = dict(body)
                draft["artist_id"] = artist_id
                rel = self.db.create_or_update_release(instance_id, draft)
                return self._send_json({"release": rel}, status=201)

            m_psub = re.match(r"^/api/portal/releases/([^/]+)/submit$", path)
            if m_psub:
                rel_id = m_psub.group(1)
                rel = self.db.get_release(instance_id, rel_id)
                if not rel or rel["artist_id"] != artist_id:
                    return self._send_json({"error": "Release not found."}, status=404)
                qc = validate_release_qc(rel, rel.get("tracks", []), rel.get("splits", []), self.db.upload_dir)
                if not qc["passed"]:
                    return self._send_json(
                        {"error": "Release failed QC checks. Fix the blockers before submitting.", "qc_report": qc},
                        status=422,
                    )
                tenant = self.db.ensure_tenant(instance_id)
                if config.WIX_SANDBOX_MODE:
                    adapter_name = tenant.get("dsp_adapter") or config.DEFAULT_DSP_ADAPTER
                else:
                    adapter_name = config.DEFAULT_DSP_ADAPTER if config.DEFAULT_DSP_ADAPTER != "sandbox" else "concierge"
                adapter = get_adapter(adapter_name)
                result = adapter.submit_release(rel, rel.get("tracks", []), rel.get("splits", []))
                if not result.success:
                    return self._send_json({"error": result.message}, status=400)
                updated = self.db.update_release_delivery(
                    instance_id,
                    rel_id,
                    status=result.status,
                    adapter_used=adapter.name,
                    external_delivery_id=result.external_id,
                    upc=result.upc,
                    dsp_links=result.dsp_links,
                    track_isrcs=result.track_isrcs,
                    review_notes=result.message,
                )
                return self._send_json({"ok": True, "message": result.message, "release": updated})

            if path == "/api/portal/payouts":
                summary = self.db.get_artist_royalties_summary(instance_id, artist_id, sess["email"])
                amount = round(float(body.get("amount_usd") or 0), 2)
                if amount <= 0:
                    return self._send_json({"error": "Payout amount must be greater than $0."}, status=400)
                if amount > summary["available_balance_usd"] + 0.01:
                    return self._send_json(
                        {"error": f"Insufficient balance. Available: ${summary['available_balance_usd']:.2f}."},
                        status=400,
                    )
                payout = self.db.create_payout(
                    instance_id,
                    {
                        "recipient_name": artist["name"],
                        "recipient_email": sess["email"],
                        "amount_usd": amount,
                        "method": body.get("method") or "Bank Transfer (ACH)",
                    },
                )
                return self._send_json(
                    {
                        "ok": True,
                        "payout": payout,
                        "royalties": self.db.get_artist_royalties_summary(instance_id, artist_id, sess["email"]),
                    },
                    status=201,
                )

            return self._send_json({"error": f"Unknown portal POST endpoint: {path}"}, status=404)

        # Authenticated Admin Dashboard endpoints
        ctx = self._resolve_wix_context(query)
        if not ctx:
            return
        instance_id = ctx["instanceId"]
        tenant = ctx["tenant"]
        plan = config.BILLING_PLANS.get(tenant["plan_id"], config.BILLING_PLANS["free"])

        # File uploads (artwork & audio)
        if path in ("/api/uploads/artwork", "/api/uploads/audio"):
            return self._handle_upload("artwork" if path.endswith("artwork") else "audio")

        try:
            body = self._read_json()
        except Exception as exc:
            return self._send_json({"error": f"Invalid JSON body: {exc}"}, status=400)

        # Artists
        if path == "/api/artists":
            existing = self.db.list_artists(instance_id)
            demo_names = {"Maya Solis", "Kairo & The Echoes"}
            real_artists = [a for a in existing if a.get("name") not in demo_names]
            if len(real_artists) >= int(plan["max_artists"]):
                return self._send_json(
                    {
                        "error": f"Your {plan['name']} plan allows up to {plan['max_artists']} artist(s). Upgrade to Indie Pro or Label & Agency in Wix to add more artists."
                    },
                    status=403,
                )
            if not (body.get("name") or "").strip():
                return self._send_json({"error": "Artist name is required."}, status=400)
            artist = self.db.create_artist(instance_id, body)
            return self._send_json({"artist": artist}, status=201)

        if path == "/api/demo/clear":
            demo_names = {"Maya Solis", "Kairo & The Echoes"}
            removed = 0
            for art in self.db.list_artists(instance_id):
                if art.get("name") in demo_names:
                    if self.db.delete_artist(instance_id, art["id"]):
                        removed += 1
            return self._send_json({"ok": True, "removed_artists": removed})

        # Live QC preview for unsaved release form
        if path == "/api/releases/qc-preview":
            artist_name = body.get("artist_name") or ""
            if not artist_name and body.get("artist_id"):
                art = self.db.get_artist(instance_id, body["artist_id"])
                if art:
                    artist_name = art["name"]
            rel_draft = dict(body)
            rel_draft["artist_name"] = artist_name
            qc = validate_release_qc(rel_draft, body.get("tracks") or [], body.get("splits") or [], self.db.upload_dir)
            return self._send_json({"qc_report": qc})

        # Create release draft
        if path == "/api/releases":
            if not (body.get("title") or "").strip():
                return self._send_json({"error": "Release title is required."}, status=400)
            rel = self.db.create_or_update_release(instance_id, body)
            return self._send_json({"release": rel}, status=201)

        # Submit release for DSP delivery
        m_submit = re.match(r"^/api/releases/([^/]+)/submit$", path)
        if m_submit:
            rel_id = m_submit.group(1)
            rel = self.db.get_release(instance_id, rel_id)
            if not rel:
                return self._send_json({"error": "Release not found."}, status=404)

            # Re-run QC gate
            qc = validate_release_qc(rel, rel.get("tracks", []), rel.get("splits", []), self.db.upload_dir)
            if not qc["passed"]:
                return self._send_json(
                    {
                        "error": "Release failed QC validation. Fix the highlighted issues before submitting.",
                        "qc_report": qc,
                    },
                    status=422,
                )

            # Billing gate for Starter (Free) plan
            if plan["id"] == "free":
                active_count = sum(
                    1
                    for r in self.db.list_releases(instance_id)
                    if r["status"] in ("in_review", "delivered", "live") and r["id"] != rel_id
                )
                if active_count >= int(plan["max_active_releases"]) and int(tenant["credits"]) <= 0:
                    return self._send_json(
                        {
                            "error": "Starter plan release limit reached with 0 release credits. Purchase a credit or upgrade to Indie Artist Pro."
                        },
                        status=402,
                    )
                if int(tenant["credits"]) > 0 and rel["status"] == "draft":
                    self.db.update_tenant(instance_id, {"credits": int(tenant["credits"]) - 1})

            if config.WIX_SANDBOX_MODE:
                adapter_name = body.get("adapter") or tenant.get("dsp_adapter") or config.DEFAULT_DSP_ADAPTER
            else:
                adapter_name = config.DEFAULT_DSP_ADAPTER if config.DEFAULT_DSP_ADAPTER != "sandbox" else "concierge"
            adapter = get_adapter(adapter_name)
            result = adapter.submit_release(rel, rel.get("tracks", []), rel.get("splits", []))
            if not result.success:
                return self._send_json({"error": result.message, "result": result.__dict__}, status=400)

            updated = self.db.update_release_delivery(
                instance_id,
                rel_id,
                status=result.status,
                adapter_used=adapter.name,
                external_delivery_id=result.external_id,
                upc=result.upc,
                dsp_links=result.dsp_links,
                track_isrcs=result.track_isrcs,
                review_notes=result.message,
            )
            return self._send_json({"ok": True, "message": result.message, "release": updated})

        # Concierge QC Admin Review (Approve / Reject)
        m_review = re.match(r"^/api/releases/([^/]+)/review$", path)
        if m_review:
            rel_id = m_review.group(1)
            rel = self.db.get_release(instance_id, rel_id)
            if not rel:
                return self._send_json({"error": "Release not found."}, status=404)
            action = (body.get("action") or "").lower()
            notes = (body.get("notes") or "").strip()

            if action == "approve":
                custom_links = body.get("dsp_links")
                if not custom_links:
                    # Generate default smart links using sandbox helper if admin didn't paste custom URLs
                    sim = get_adapter("sandbox").submit_release(rel, rel.get("tracks", []), rel.get("splits", []))
                    custom_links = sim.dsp_links
                    upc = rel.get("upc") or sim.upc
                    track_isrcs = sim.track_isrcs
                else:
                    upc = rel.get("upc") or ""
                    track_isrcs = {}
                updated = self.db.update_release_delivery(
                    instance_id,
                    rel_id,
                    status="live",
                    upc=upc,
                    dsp_links=custom_links,
                    track_isrcs=track_isrcs,
                    review_notes=notes or "Approved by Concierge QC & delivered to DSPs.",
                )
                return self._send_json({"ok": True, "release": updated})
            elif action == "reject":
                updated = self.db.update_release_delivery(
                    instance_id,
                    rel_id,
                    status="rejected",
                    review_notes=notes or "Needs metadata or audio revisions before DSP delivery.",
                )
                return self._send_json({"ok": True, "release": updated})
            return self._send_json({"error": "Action must be 'approve' or 'reject'."}, status=400)

        # Takedown
        m_take = re.match(r"^/api/releases/([^/]+)/takedown$", path)
        if m_take:
            rel_id = m_take.group(1)
            rel = self.db.get_release(instance_id, rel_id)
            if not rel:
                return self._send_json({"error": "Release not found."}, status=404)
            reason = (body.get("reason") or "Requested by artist").strip()
            adapter = get_adapter(rel.get("adapter_used") or tenant.get("dsp_adapter"))
            res = adapter.takedown_release(rel, reason)
            updated = self.db.update_release_delivery(
                instance_id,
                rel_id,
                status="takedown",
                dsp_links={},
                review_notes=res.message,
            )
            return self._send_json({"ok": True, "message": res.message, "release": updated})

        # Simulate monthly DSP royalty statement (sandbox only)
        if path == "/api/royalties/simulate":
            if not config.WIX_SANDBOX_MODE:
                return self._send_json({"error": "Royalty simulation is disabled in production."}, status=403)
            live_rels = [r for r in self.db.list_releases(instance_id) if r["status"] in ("live", "delivered")]
            if not live_rels:
                return self._send_json({"error": "Publish at least one live release first."}, status=400)
            period = (body.get("period") or "2026-12").strip()
            rates = {
                "spotify": 0.0039,
                "apple_music": 0.0075,
                "tiktok": 0.0015,
                "youtube_music": 0.0027,
                "amazon_music": 0.0042,
                "tidal": 0.0110,
                "deezer": 0.0040,
            }
            created = []
            for rel in live_rels:
                for dsp in (rel.get("dsps") or ["spotify", "apple_music"])[:4]:
                    streams = random.randint(4500, 48000)
                    gross = round(streams * rates.get(dsp, 0.0035), 2)
                    created.append(self.db.add_royalty_entry(instance_id, rel["id"], dsp, period, streams, gross))
            return self._send_json(
                {
                    "ok": True,
                    "entries_added": len(created),
                    "royalties": self.db.get_royalties_summary(instance_id),
                },
                status=201,
            )

        # Shopify Billing API Subscription Creation
        if path == "/api/shopify/billing/subscribe":
            if ctx.get("platform") != "shopify" or not ctx.get("shop"):
                return self._send_json({"error": "Shopify Billing is only available for Shopify stores."}, status=400)
            plan_id = (body.get("plan_id") or "").strip().lower()
            from urllib.parse import urlencode
            ret_url = f"{config.PUBLIC_BASE_URL}/api/shopify/billing/confirm?{urlencode({'shop': ctx['shop'], 'plan_id': plan_id})}"
            res = create_shopify_billing_subscription(
                ctx["shop"],
                tenant.get("wix_access_token") or "",
                plan_id,
                ret_url,
            )
            if not res.get("ok"):
                return self._send_json({"error": res.get("error", "Shopify Billing failed.")}, status=400)
            return self._send_json(res)

        # Request payout
        if path == "/api/payouts":
            summary = self.db.get_royalties_summary(instance_id)
            amount = round(float(body.get("amount_usd") or 0), 2)
            if amount <= 0:
                return self._send_json({"error": "Payout amount must be greater than $0."}, status=400)
            if amount > summary["available_balance_usd"] + 0.01:
                return self._send_json(
                    {"error": f"Insufficient balance. Available: ${summary['available_balance_usd']:.2f}."},
                    status=400,
                )
            payout = self.db.create_payout(instance_id, body)
            return self._send_json(
                {"ok": True, "payout": payout, "royalties": self.db.get_royalties_summary(instance_id)},
                status=201,
            )

        return self._send_json({"error": f"Unknown POST endpoint: {path}"}, status=404)

    def do_PUT(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        # Artist Portal scoped release edit
        m_prel = re.match(r"^/api/portal/releases/([^/]+)$", path)
        if m_prel:
            sess = self._require_portal_session()
            if not sess:
                return
            rel_id = m_prel.group(1)
            existing = self.db.get_release(sess["instance_id"], rel_id)
            if not existing or existing["artist_id"] != sess["artist_id"]:
                return self._send_json({"error": "Release not found."}, status=404)
            try:
                body = self._read_json()
            except Exception as exc:
                return self._send_json({"error": str(exc)}, status=400)
            body["artist_id"] = sess["artist_id"]
            rel = self.db.create_or_update_release(sess["instance_id"], body, release_id=rel_id)
            return self._send_json({"release": rel})

        ctx = self._resolve_wix_context(query)
        if not ctx:
            return
        instance_id = ctx["instanceId"]
        try:
            body = self._read_json()
        except Exception as exc:
            return self._send_json({"error": str(exc)}, status=400)

        m_rel = re.match(r"^/api/releases/([^/]+)$", path)
        if m_rel:
            rel = self.db.create_or_update_release(instance_id, body, release_id=m_rel.group(1))
            return self._send_json({"release": rel})

        if path == "/api/widget-config":
            cfg = self.db.update_widget_config(instance_id, body)
            return self._send_json({"config": cfg})

        return self._send_json({"error": f"Unknown PUT endpoint: {path}"}, status=404)

    def do_PATCH(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        if path == "/api/portal/profile":
            sess = self._require_portal_session()
            if not sess:
                return
            try:
                body = self._read_json()
            except Exception as exc:
                return self._send_json({"error": str(exc)}, status=400)
            artist = self.db.update_artist_profile(sess["instance_id"], sess["artist_id"], body)
            return self._send_json({"artist": artist})

        ctx = self._resolve_wix_context(query)
        if not ctx:
            return
        instance_id = ctx["instanceId"]
        try:
            body = self._read_json()
        except Exception as exc:
            return self._send_json({"error": str(exc)}, status=400)

        if path == "/api/tenant":
            if not config.WIX_SANDBOX_MODE and any(k in body for k in ("dsp_adapter", "plan_id", "add_credits")):
                return self._send_json(
                    {"error": "Plan upgrades and delivery backends are managed via Wix Billing in production."},
                    status=403,
                )
            updates: Dict[str, Any] = {}
            if "site_name" in body:
                updates["site_name"] = str(body["site_name"]).strip()
            if config.WIX_SANDBOX_MODE:
                if "dsp_adapter" in body:
                    updates["dsp_adapter"] = str(body["dsp_adapter"]).strip().lower()
                if "plan_id" in body and body["plan_id"] in config.BILLING_PLANS:
                    updates["plan_id"] = body["plan_id"]
                if "add_credits" in body:
                    cur = self.db.ensure_tenant(instance_id)
                    updates["credits"] = int(cur["credits"]) + max(0, int(body["add_credits"]))
            tenant = self.db.update_tenant(instance_id, updates)
            plan = config.BILLING_PLANS.get(tenant["plan_id"], config.BILLING_PLANS["free"])
            return self._send_json({"tenant": tenant, "current_plan": plan})

        return self._send_json({"error": f"Unknown PATCH endpoint: {path}"}, status=404)

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        query = parse_qs(parsed.query)

        m_pdel = re.match(r"^/api/portal/releases/([^/]+)$", path)
        if m_pdel:
            sess = self._require_portal_session()
            if not sess:
                return
            rel = self.db.get_release(sess["instance_id"], m_pdel.group(1))
            if not rel or rel["artist_id"] != sess["artist_id"]:
                return self._send_json({"error": "Release not found."}, status=404)
            if rel["status"] not in ("draft", "rejected"):
                return self._send_json({"error": "Only drafts or rejected releases can be deleted from the portal."}, status=400)
            ok = self.db.delete_release(sess["instance_id"], m_pdel.group(1))
            return self._send_json({"deleted": ok})

        ctx = self._resolve_wix_context(query)
        if not ctx:
            return
        instance_id = ctx["instanceId"]

        m_art = re.match(r"^/api/artists/([^/]+)$", path)
        if m_art:
            ok = self.db.delete_artist(instance_id, m_art.group(1))
            return self._send_json({"deleted": ok}, status=200 if ok else 404)

        m_rel = re.match(r"^/api/releases/([^/]+)$", path)
        if m_rel:
            ok = self.db.delete_release(instance_id, m_rel.group(1))
            return self._send_json({"deleted": ok}, status=200 if ok else 404)

        return self._send_json({"error": f"Unknown DELETE endpoint: {path}"}, status=404)


def create_server(
    host: str = config.HOST,
    port: int = config.PORT,
    db: Optional[Database] = None,
) -> ThreadingHTTPServer:
    database = db or Database()
    database.seed_demo_data("demo-wix-site")

    class BoundHandler(SoundBridgeHandler):
        pass

    BoundHandler.db = database
    return ThreadingHTTPServer((host, port), BoundHandler)
