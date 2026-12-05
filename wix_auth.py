from __future__ import annotations

import base64
import hashlib
import hmac
import json
import urllib.parse
import urllib.request
from typing import Any, Dict, Optional

import config


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * ((4 - len(segment) % 4) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def create_signed_wix_instance(payload: Dict[str, Any], secret: Optional[str] = None) -> str:
    """Create a Wix-compatible HMAC-SHA256 signed instance token (useful for tests & sandbox)."""
    key = (secret or config.WIX_APP_SECRET or "sandbox-dev-secret").encode("utf-8")
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    sig = hmac.new(key, payload_b64.encode("utf-8"), hashlib.sha256).digest()
    return f"{_b64url_encode(sig)}.{payload_b64}"


def verify_wix_instance(instance_token: Optional[str]) -> Dict[str, Any]:
    """
    Verify a Wix Dashboard / Widget signed `instance` parameter.
    Format: `<base64url(HMAC-SHA256(payload_b64, WIX_APP_SECRET))>.<base64url(json)>`.

    In local sandbox mode (WIX_SANDBOX_MODE=true and no WIX_APP_SECRET), allows a plain
    instance_id string or falls back to 'demo-wix-site' so developers can preview locally.
    """
    if not instance_token:
        if config.WIX_SANDBOX_MODE:
            return {
                "valid": True,
                "sandbox": True,
                "instanceId": "demo-wix-site",
                "vendorProductId": "label",
                "permissions": "OWNER",
                "siteOwnerId": "demo-owner",
            }
        return {"valid": False, "error": "Missing Wix instance token."}

    # Check if formatted as signed Wix instance (<sig>.<payload>)
    if "." in instance_token:
        parts = instance_token.split(".", 1)
        sig_b64, payload_b64 = parts[0], parts[1]
        try:
            payload_json = _b64url_decode(payload_b64).decode("utf-8")
            payload = json.loads(payload_json)
        except Exception:
            return {"valid": False, "error": "Malformed Wix instance payload."}

        if config.WIX_APP_SECRET:
            expected_sig = hmac.new(
                config.WIX_APP_SECRET.encode("utf-8"),
                payload_b64.encode("utf-8"),
                hashlib.sha256,
            ).digest()
            try:
                provided_sig = _b64url_decode(sig_b64)
            except Exception:
                return {"valid": False, "error": "Invalid signature encoding."}
            if not hmac.compare_digest(expected_sig, provided_sig):
                return {"valid": False, "error": "Wix instance HMAC signature mismatch."}

        return {
            "valid": True,
            "sandbox": not bool(config.WIX_APP_SECRET),
            "instanceId": payload.get("instanceId") or "demo-wix-site",
            "vendorProductId": payload.get("vendorProductId") or "free",
            "permissions": payload.get("permissions") or "OWNER",
            "siteOwnerId": payload.get("siteOwnerId") or "",
            "raw": payload,
        }

    # Plain instance ID allowed only in Sandbox mode
    if config.WIX_SANDBOX_MODE:
        safe_id = "".join(c for c in instance_token if c.isalnum() or c in ("-", "_"))[:64]
        return {
            "valid": True,
            "sandbox": True,
            "instanceId": safe_id or "demo-wix-site",
            "vendorProductId": None,  # defer to stored tenant plan
            "permissions": "OWNER",
            "siteOwnerId": "demo-owner",
        }

    return {"valid": False, "error": "Unsigned Wix instance rejected in production mode."}


def build_wix_oauth_install_url(token: str, redirect_url: Optional[str] = None) -> str:
    """Build the Wix App Market OAuth installation redirect URL."""
    params = {
        "token": token,
        "appId": config.WIX_APP_ID or "YOUR_WIX_APP_ID",
        "redirectUrl": redirect_url or f"{config.PUBLIC_BASE_URL}/api/wix/callback",
    }
    return f"https://www.wix.com/installer/install?{urllib.parse.urlencode(params)}"


def exchange_wix_oauth_code(code: str) -> Dict[str, Any]:
    """Exchange a Wix OAuth authorization code for access + refresh tokens."""
    if not config.WIX_APP_ID or not config.WIX_APP_SECRET:
        return {
            "sandbox": True,
            "access_token": f"sandbox_access_{code}",
            "refresh_token": f"sandbox_refresh_{code}",
            "note": "Configure WIX_APP_ID and WIX_APP_SECRET in .env for live Wix OAuth exchange.",
        }

    body = json.dumps(
        {
            "grant_type": "authorization_code",
            "client_id": config.WIX_APP_ID,
            "client_secret": config.WIX_APP_SECRET,
            "code": code,
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        "https://www.wixapis.com/oauth/access",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def map_wix_vendor_product_to_plan(vendor_product_id: Optional[str]) -> str:
    """Map a Wix App Market vendorProductId to an internal SoundBridge billing tier."""
    if not vendor_product_id:
        return "free"
    normalized = vendor_product_id.strip().lower()
    if "label" in normalized or "agency" in normalized or "enterprise" in normalized:
        return "label"
    if "indie" in normalized or "pro" in normalized or "artist" in normalized:
        return "indie"
    return "free"
