from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, Optional

import config

SHOP_DOMAIN_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9\-]*\.myshopify\.com$")


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * ((4 - len(segment) % 4) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def normalize_shop_domain(shop: Optional[str]) -> str:
    raw = (shop or "").strip().lower()
    raw = re.sub(r"^https?://", "", raw).split("/", 1)[0]
    if raw and "." not in raw:
        raw = f"{raw}.myshopify.com"
    return raw


def is_valid_shop_domain(shop: Optional[str]) -> bool:
    return bool(SHOP_DOMAIN_RE.match(normalize_shop_domain(shop)))


def shop_to_instance_id(shop: str) -> str:
    return f"shopify:{normalize_shop_domain(shop)}"


def build_shopify_embedded_admin_url(shop: str, host: str = "") -> str:
    """Build the Shopify Admin embedded app URL to redirect merchants into the app UI after OAuth."""
    clean_shop = normalize_shop_domain(shop)
    api_key = (config.SHOPIFY_API_KEY or "").strip()
    if host:
        try:
            decoded = _b64url_decode(host.strip()).decode("utf-8").strip().lstrip("https://").lstrip("http://").rstrip("/")
            if decoded.startswith("admin.shopify.com/") or decoded.endswith("/admin"):
                return f"https://{decoded}/apps/{api_key}" if api_key else f"https://{decoded}"
        except Exception:
            pass
    return f"https://{clean_shop}/admin/apps/{api_key}" if api_key else f"https://{clean_shop}/admin"


def verify_shopify_hmac(query_params: Dict[str, list], secret: Optional[str] = None) -> bool:
    """Verify Shopify OAuth / App Load query parameter HMAC-SHA256."""
    app_secret = (secret if secret is not None else config.SHOPIFY_API_SECRET).strip()
    if not app_secret:
        return config.WIX_SANDBOX_MODE
    provided = (query_params.get("hmac") or [""])[0]
    if not provided:
        return False

    pairs = []
    for k in sorted(query_params.keys()):
        if k in ("hmac", "signature"):
            continue
        for v in query_params[k]:
            pairs.append(f"{k}={v}")
    message = "&".join(pairs).encode("utf-8")
    digest = hmac.new(app_secret.encode("utf-8"), message, hashlib.sha256).hexdigest()
    return hmac.compare_digest(digest, provided.lower())


def verify_shopify_webhook_hmac(raw_body: bytes, hmac_header: Optional[str], secret: Optional[str] = None) -> bool:
    """
    Verify Shopify Webhook `X-Shopify-Hmac-Sha256` header (Base64 HMAC-SHA256 of raw body).
    Strictly required for Shopify App Store mandatory compliance webhooks.
    """
    app_secret = secret if secret is not None else config.SHOPIFY_API_SECRET
    if not app_secret or not hmac_header:
        return False
    computed = base64.b64encode(
        hmac.new(app_secret.encode("utf-8"), raw_body, hashlib.sha256).digest()
    ).decode("ascii")
    return hmac.compare_digest(computed, hmac_header.strip())


def create_shopify_session_token(shop: str, secret: Optional[str] = None, ttl_sec: int = 86400) -> str:
    """Create an HS256 JWT session token compatible with Shopify App Bridge / embedded dashboard."""
    key = (secret or config.SHOPIFY_API_SECRET or "shopify-sandbox-secret").encode("utf-8")
    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
    now = int(time.time())
    payload_dict = {
        "iss": f"https://{normalize_shop_domain(shop)}/admin",
        "dest": f"https://{normalize_shop_domain(shop)}",
        "aud": config.SHOPIFY_API_KEY or "soundbridge-shopify",
        "sub": normalize_shop_domain(shop),
        "iat": now,
        "exp": now + ttl_sec,
    }
    payload = _b64url_encode(json.dumps(payload_dict, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header}.{payload}".encode("utf-8")
    sig = _b64url_encode(hmac.new(key, signing_input, hashlib.sha256).digest())
    return f"{header}.{payload}.{sig}"


def verify_shopify_session_token(token: Optional[str], secret: Optional[str] = None) -> Dict[str, Any]:
    """Verify either a Shopify App Bridge HS256 JWT or a SoundBridge-issued Shopify session JWT."""
    if not token or token.count(".") != 2:
        return {"valid": False, "error": "Invalid Shopify session token format."}
    header_b64, payload_b64, sig_b64 = token.split(".", 2)
    key = (secret or config.SHOPIFY_API_SECRET or ("shopify-sandbox-secret" if config.WIX_SANDBOX_MODE else "")).encode("utf-8")
    if not key:
        return {"valid": False, "error": "SHOPIFY_API_SECRET is not configured."}

    signing_input = f"{header_b64}.{payload_b64}".encode("utf-8")
    expected_sig = _b64url_encode(hmac.new(key, signing_input, hashlib.sha256).digest())
    if not hmac.compare_digest(expected_sig, sig_b64):
        return {"valid": False, "error": "Shopify session token signature mismatch."}

    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception:
        return {"valid": False, "error": "Malformed Shopify JWT payload."}

    if int(payload.get("exp") or 0) + 15 < int(time.time()):
        return {"valid": False, "error": "Shopify session token expired."}

    if config.SHOPIFY_API_KEY and payload.get("aud") != config.SHOPIFY_API_KEY.strip():
        return {"valid": False, "error": "Shopify session token audience mismatch."}

    shop = normalize_shop_domain(payload.get("dest") or payload.get("sub") or "")
    if not is_valid_shop_domain(shop):
        return {"valid": False, "error": "Invalid shop domain in Shopify session token."}

    return {
        "valid": True,
        "platform": "shopify",
        "shop": shop,
        "instanceId": shop_to_instance_id(shop),
        "permissions": "OWNER",
        "sandbox": bool(config.WIX_SANDBOX_MODE),
    }


def build_shopify_oauth_url(shop: str, state: str, redirect_uri: Optional[str] = None) -> str:
    clean_shop = normalize_shop_domain(shop)
    params = {
        "client_id": config.SHOPIFY_API_KEY or "YOUR_SHOPIFY_API_KEY",
        "scope": config.SHOPIFY_SCOPES,
        "redirect_uri": redirect_uri or f"{config.PUBLIC_BASE_URL}/api/shopify/callback",
        "state": state,
    }
    return f"https://{clean_shop}/admin/oauth/authorize?{urllib.parse.urlencode(params)}"


def exchange_shopify_oauth_code(shop: str, code: str) -> Dict[str, Any]:
    clean_shop = normalize_shop_domain(shop)
    if not config.SHOPIFY_API_KEY or not config.SHOPIFY_API_SECRET:
        return {
            "sandbox": True,
            "access_token": f"shpat_sandbox_{code}",
            "scope": config.SHOPIFY_SCOPES,
        }
    body = json.dumps(
        {
            "client_id": config.SHOPIFY_API_KEY,
            "client_secret": config.SHOPIFY_API_SECRET,
            "code": code,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"https://{clean_shop}/admin/oauth/access_token",
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def create_shopify_billing_subscription(
    shop: str,
    access_token: str,
    plan_id: str,
    return_url: str,
) -> Dict[str, Any]:
    """Create a recurring Shopify App Subscription via Admin GraphQL API."""
    plan = config.BILLING_PLANS.get(plan_id)
    if not plan or plan["price_monthly"] <= 0:
        return {"ok": False, "error": "Select a paid recurring plan (indie or label)."}

    if not access_token or access_token.startswith("shpat_sandbox_") or not config.SHOPIFY_API_SECRET:
        return {
            "ok": True,
            "sandbox": True,
            "confirmation_url": return_url,
            "subscription_id": f"gid://shopify/AppSubscription/sandbox_{plan_id}",
        }

    clean_shop = normalize_shop_domain(shop)
    mutation = """
    mutation appSubscriptionCreate($name: String!, $returnUrl: URL!, $test: Boolean, $lineItems: [AppSubscriptionLineItemInput!]!) {
      appSubscriptionCreate(name: $name, returnUrl: $returnUrl, test: $test, lineItems: $lineItems) {
        userErrors { field message }
        confirmationUrl
        appSubscription { id status }
      }
    }
    """
    variables = {
        "name": f"{config.APP_NAME} — {plan['name']}",
        "returnUrl": return_url,
        "test": bool(config.WIX_SANDBOX_MODE),
        "lineItems": [
            {
                "plan": {
                    "appRecurringPricingDetails": {
                        "price": {"amount": float(plan["price_monthly"]), "currencyCode": "USD"},
                        "interval": "EVERY_30_DAYS",
                    }
                }
            }
        ],
    }

    req = urllib.request.Request(
        f"https://{clean_shop}/admin/api/{config.SHOPIFY_API_VERSION}/graphql.json",
        data=json.dumps({"query": mutation, "variables": variables}).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "X-Shopify-Access-Token": access_token,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        result = (data.get("data") or {}).get("appSubscriptionCreate") or {}
        errors = result.get("userErrors") or []
        if errors:
            return {"ok": False, "error": errors[0].get("message", "Shopify Billing error.")}
        return {
            "ok": True,
            "confirmation_url": result.get("confirmationUrl") or "",
            "subscription_id": (result.get("appSubscription") or {}).get("id") or "",
        }
    except urllib.error.URLError as exc:
        return {"ok": False, "error": f"Shopify Billing API error: {exc}"}
