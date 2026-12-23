from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DATA_DIR", str(BASE_DIR / "data")))
UPLOAD_DIR = Path(os.environ.get("UPLOAD_DIR", str(BASE_DIR / "uploads")))
STATIC_DIR = BASE_DIR / "static"
DB_PATH = Path(os.environ.get("DB_PATH", str(DATA_DIR / "soundbridge.db")))

APP_NAME = os.environ.get("APP_NAME", "SoundBridge")
SUPPORT_EMAIL = os.environ.get("SUPPORT_EMAIL", "support@soundbridge.app")
HOST = os.environ.get("HOST", "127.0.0.1")
PORT = int(os.environ.get("PORT", "8085"))
PUBLIC_BASE_URL = (
    os.environ.get("PUBLIC_BASE_URL")
    or os.environ.get("RENDER_EXTERNAL_URL")
    or f"http://{HOST}:{PORT}"
).rstrip("/")

# Wix Developer Center credentials (leave blank for local Sandbox mode)
WIX_APP_ID = os.environ.get("WIX_APP_ID", "")
WIX_APP_SECRET = os.environ.get("WIX_APP_SECRET", "")
WIX_PUBLIC_KEY = os.environ.get("WIX_PUBLIC_KEY", "")
WIX_SANDBOX_MODE = os.environ.get("WIX_SANDBOX_MODE", "true").lower() == "true"

# Private Founder Admin Console (/admin) password — set in Render Environment!
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")

# Shopify Partner App Credentials (leave blank until registered at partners.shopify.com)
SHOPIFY_API_KEY = os.environ.get("SHOPIFY_API_KEY", "")
SHOPIFY_API_SECRET = os.environ.get("SHOPIFY_API_SECRET", "")
SHOPIFY_SCOPES = os.environ.get("SHOPIFY_SCOPES", "read_products")
SHOPIFY_API_VERSION = os.environ.get("SHOPIFY_API_VERSION", "2025-10")

# Pluggable DSP Delivery Adapter: sandbox | concierge | sonosuite | revelator
DEFAULT_DSP_ADAPTER = os.environ.get("DSP_ADAPTER", "sandbox")

# Optional White-Label Aggregator Credentials
EVEARA_API_URL = os.environ.get("EVEARA_API_URL", "https://staging.eveara.com/api/v2.1")
EVEARA_CLIENT_ID = os.environ.get("EVEARA_CLIENT_ID", "")
EVEARA_CLIENT_SECRET = os.environ.get("EVEARA_CLIENT_SECRET", "")
EVEARA_USER_UUID = os.environ.get("EVEARA_USER_UUID", "")
EVEARA_SUBSCRIPTION_ID = os.environ.get("EVEARA_SUBSCRIPTION_ID", "")

SONOSUITE_API_URL = os.environ.get("SONOSUITE_API_URL", "https://api.sonosuite.com/v1")
SONOSUITE_API_KEY = os.environ.get("SONOSUITE_API_KEY", "")

REVELATOR_API_URL = os.environ.get("REVELATOR_API_URL", "https://api.revelator.com/v1")
REVELATOR_API_KEY = os.environ.get("REVELATOR_API_KEY", "")

# Supported DSP catalog
SUPPORTED_DSPS = [
    {"id": "spotify", "name": "Spotify", "color": "#1DB954", "supports_presave": True},
    {"id": "apple_music", "name": "Apple Music", "color": "#FA243C", "supports_presave": True},
    {"id": "tiktok", "name": "TikTok / CapCut", "color": "#111111", "supports_presave": False},
    {"id": "youtube_music", "name": "YouTube Music", "color": "#FF0000", "supports_presave": False},
    {"id": "amazon_music", "name": "Amazon Music", "color": "#25D1DA", "supports_presave": True},
    {"id": "tidal", "name": "TIDAL", "color": "#000000", "supports_presave": False},
    {"id": "deezer", "name": "Deezer", "color": "#A238FF", "supports_presave": True},
    {"id": "instagram", "name": "Instagram / Meta", "color": "#E1306C", "supports_presave": False},
]

# Wix App Market Billing Plans
BILLING_PLANS = {
    "free": {
        "id": "free",
        "name": "Starter (Pay-Per-Release)",
        "price_monthly": 0,
        "per_release_price": 19,
        "max_artists": 1,
        "max_active_releases": 2,
        "royalty_commission_pct": 15,
        "custom_isrc": False,
        "ddex_export": False,
        "presave_widget": True,
        "description": "Great for your first single. Pay per release or upgrade for unlimited drops.",
    },
    "indie": {
        "id": "indie",
        "name": "Indie Artist Pro",
        "price_monthly": 19,
        "per_release_price": 0,
        "max_artists": 2,
        "max_active_releases": 999,
        "royalty_commission_pct": 0,
        "custom_isrc": True,
        "ddex_export": True,
        "presave_widget": True,
        "description": "Unlimited releases, 100% royalties, automatic royalty splits & Smart Link widgets.",
    },
    "label": {
        "id": "label",
        "name": "Label & Agency",
        "price_monthly": 59,
        "per_release_price": 0,
        "max_artists": 50,
        "max_active_releases": 9999,
        "royalty_commission_pct": 0,
        "custom_isrc": True,
        "ddex_export": True,
        "presave_widget": True,
        "description": "Up to 50 roster artists, priority concierge QC, DDEX ERN export & white-label widgets.",
    },
}

MUSIC_GENRES = [
    "Pop",
    "Hip-Hop / Rap",
    "R&B / Soul",
    "Electronic / Dance",
    "Rock",
    "Alternative / Indie",
    "Afrobeats",
    "Latin",
    "Country",
    "Jazz",
    "Classical",
    "Lo-Fi / Instrumental",
    "Reggae / Dancehall",
    "Metal",
    "Folk / Acoustic",
]

MAX_UPLOAD_BYTES = 150 * 1024 * 1024  # 150 MB
