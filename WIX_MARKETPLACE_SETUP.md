# SoundBridge — Music Distribution App for the Wix App Market

**SoundBridge** is a complete, multi-tenant **Self-Hosted Wix App** built for independent artists and record labels on Wix. It runs with zero third-party runtime dependencies on Python 3.9+ and implements Wix's official self-hosted app architecture (signed `instance` verification, OAuth 2.0, Billing Webhooks, Dashboard iframe, Site Widget, and Editor Settings Panel).

---

## 1. Run Locally Right Now

```bash
cd /Users/deejayteeski/.gemini/antigravity/scratch/wix-music-distribution
python3 app.py
```

Then open in your browser:
- **Wix App Dev Preview Shell (recommended):** `http://127.0.0.1:8085/`
  - Switch between **Wix Dashboard App**, **Wix Editor (Widget + Settings Panel side-by-side)**, and **Live Smart Link Page**.
- **Wix Dashboard iframe directly:** `http://127.0.0.1:8085/dashboard`
- **Smart Link & Pre-Save Site Widget:** `http://127.0.0.1:8085/widget`
- **Widget Settings Panel:** `http://127.0.0.1:8085/widget-settings`

Demo releases include generated **3000×3000px RGB PNG** cover art and **44.1kHz 16-bit stereo WAV** audio previews so you can test real binary QC validation, audio playback, DDEX ERN 4.3 XML exports, royalty payouts, and Pre-Saves immediately.

---

## 2. Included Features

1. **Multi-Tenant Wix Architecture:** Every Wix site installing the app gets isolated artists, releases, royalties, pre-saves, widget settings, and billing tiers keyed by Wix `instanceId`.
2. **4-Step Release Submission Wizard + Live Binary QC Inspector:**
   - Parses real PNG/JPEG binary headers to verify 1:1 square aspect ratio, RGB color mode, and 1400px–3000px dimensions.
   - Parses real WAV/FLAC binary headers to verify lossless format, ≥16-bit depth, and ≥44.1kHz sample rate (rejects lossy MP3s).
   - Validates ISRC/UPC formats, release date lead time, and royalty split totals (= 100%).
3. **Pluggable DSP Delivery Engine (`adapters/`):**
   - **Sandbox Simulator (`sandbox`):** Instant testing with auto-assigned UPC/ISRC codes and Smart Links.
   - **Concierge Review Queue (`concierge`):** Routes releases to your internal QC Queue tab where you can inspect tracks, download **DDEX ERN 4.3 XML**, approve & mark live, or request revisions.
   - **SonoSuite (`sonosuite`) & Revelator (`revelator`):** Ready-to-wire white-label aggregator adapters (just add your B2B API key in `.env`).
4. **Multi-Artist Roster + Wix App Market Billing Tiers:**
   - Enforces artist limits, release credits, DDEX access, and royalty commissions across **Starter (Pay-Per-Release)**, **Indie Artist Pro ($19/mo)**, and **Label & Agency ($59/mo)**.
   - Syncs automatically with Wix App Market billing webhooks (`PaidPlanPurchased`, `PaidPlanChanged`, `PaidPlanAutoRenewalCancelled`).
5. **Royalties, Splits & Payouts:** Per-DSP streaming breakdown, automatic collaborator split math, statement ledger, and payout requests.
6. **Smart Link & Pre-Save Site Widget + Wix Editor Settings Panel:**
   - Embeddable artist page widget with release countdown, lossless audio preview, DSP play/pre-save buttons, click analytics, fan email capture, and 3 themes (Dark, Light, Neon Glass).

---

## 3. Publishing to the Wix App Market

### Step A: Deploy to an HTTPS Host
Wix requires HTTPS URLs for all production app endpoints. Deploy this folder using the included `Dockerfile` to **Render**, **Fly.io**, **Railway**, or **Google Cloud Run**, and set your environment variables (copy from `.env.example`):

```env
HOST=0.0.0.0
PORT=8085
PUBLIC_BASE_URL=https://your-app-domain.com
WIX_APP_ID=<from Wix Developers Center>
WIX_APP_SECRET=<from Wix Developers Center>
WIX_SANDBOX_MODE=false
DSP_ADAPTER=concierge   # or sonosuite / revelator once connected
```

### Step B: Register in Wix Developers Center
1. Sign in at [dev.wix.com](https://dev.wix.com) and click **Create New App** → **Custom App (Self-Hosted)**.
2. Under **OAuth**:
   - **App URL:** `https://your-app-domain.com/api/wix/install`
   - **Redirect URL:** `https://your-app-domain.com/api/wix/callback`
   - Copy your **App ID** and **App Secret** into your host's `.env`.
3. Under **Extensions**, add:
   - **Dashboard Page:** `https://your-app-domain.com/dashboard`
   - **Site Widget (iframe):** `https://your-app-domain.com/widget`
   - **Widget Settings Panel:** `https://your-app-domain.com/widget-settings`
4. Under **Webhooks**:
   - Subscribe to **App Installed**, **App Removed**, **Paid Plan Purchased**, **Paid Plan Changed**, and **Paid Plan Auto-Renewal Cancelled** pointing to `https://your-app-domain.com/api/wix/webhooks`.
5. Under **Pricing**:
   - Create plans whose vendor product IDs include `free`, `indie`, and `label` (mapped automatically in `wix_auth.py`).
6. Test on a free **Wix Development Site**, then submit via **Market Listing → Submit for Review**!

---

## 4. Running Tests

```bash
python3 -m unittest discover -s tests -v
```
