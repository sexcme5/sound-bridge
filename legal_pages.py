from __future__ import annotations

import html
import config


def _layout(title: str, subtitle: str, body_html: str) -> str:
    app = html.escape(config.APP_NAME)
    email = html.escape(config.SUPPORT_EMAIL)
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>{html.escape(title)} — {app}</title>
  <style>
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Inter, sans-serif;
      background: #f4f7fb;
      color: #162d3d;
      line-height: 1.65;
    }}
    .hero {{
      background: linear-gradient(135deg, #0f172a 0%, #1e3a8a 60%, #4c1d95 100%);
      color: #fff;
      padding: 42px 24px 36px;
    }}
    .hero-inner {{
      max-width: 820px;
      margin: 0 auto;
    }}
    .pill {{
      display: inline-block;
      background: rgba(255,255,255,0.16);
      padding: 4px 12px;
      border-radius: 999px;
      font-size: 12px;
      font-weight: 700;
      letter-spacing: 0.04em;
      text-transform: uppercase;
      margin-bottom: 12px;
    }}
    h1 {{ margin: 0 0 8px; font-size: 30px; }}
    .sub {{ margin: 0; color: rgba(255,255,255,0.82); font-size: 14.5px; }}
    .container {{
      max-width: 820px;
      margin: -18px auto 48px;
      background: #fff;
      border: 1px solid #dfe5eb;
      border-radius: 14px;
      padding: 32px 30px;
      box-shadow: 0 6px 24px rgba(15, 23, 42, 0.06);
    }}
    h2 {{
      font-size: 18px;
      margin: 24px 0 8px;
      color: #0f172a;
      border-bottom: 1px solid #eef2f6;
      padding-bottom: 6px;
    }}
    h2:first-child {{ margin-top: 0; }}
    p, li {{ font-size: 14.5px; color: #334e68; }}
    ul {{ padding-left: 20px; }}
    li {{ margin-bottom: 6px; }}
    .callout {{
      background: #f0f6ff;
      border-left: 4px solid #116dff;
      padding: 14px 16px;
      border-radius: 8px;
      margin: 16px 0;
      font-size: 14px;
    }}
    .footer-nav {{
      max-width: 820px;
      margin: 0 auto 40px;
      padding: 0 12px;
      display: flex;
      justify-content: space-between;
      flex-wrap: wrap;
      gap: 12px;
      font-size: 13px;
      color: #577083;
    }}
    a {{ color: #116dff; text-decoration: none; font-weight: 600; }}
    a:hover {{ text-decoration: underline; }}
    .btn {{
      display: inline-block;
      background: #116dff;
      color: #fff !important;
      padding: 10px 18px;
      border-radius: 999px;
      font-weight: 700;
      font-size: 14px;
      margin-top: 8px;
    }}
  </style>
</head>
<body>
  <header class="hero">
    <div class="hero-inner">
      <div class="pill">{app} · Wix App Market</div>
      <h1>{html.escape(title)}</h1>
      <p class="sub">{html.escape(subtitle)}</p>
    </div>
  </header>
  <main class="container">
    {body_html}
  </main>
  <footer class="footer-nav">
    <div>&copy; 2026 {app}. All rights reserved.</div>
    <div style="display:flex;gap:16px;">
      <a href="/portal">Artist Portal</a>
      <a href="/privacy">Privacy Policy</a>
      <a href="/terms">Terms of Service</a>
      <a href="/support">Support</a>
      <a href="mailto:{email}">{email}</a>
    </div>
  </footer>
</body>
</html>
"""


def render_privacy_page() -> str:
    app = html.escape(config.APP_NAME)
    email = html.escape(config.SUPPORT_EMAIL)
    body = f"""
    <p><strong>Effective Date:</strong> December 2026</p>
    <p>{app} ("we", "our", "us") provides music distribution management, automated quality-control (QC) validation, royalty split tracking, Artist Portal accounts, and embeddable Smart Link &amp; Pre-Save widgets for Wix websites.</p>

    <h2>1. Information We Collect</h2>
    <ul>
      <li><strong>Wix Site &amp; App Instance Data:</strong> Your Wix <code>instanceId</code>, active Wix App Market billing plan tier, and OAuth tokens required to operate the app on your Wix site.</li>
      <li><strong>Artist &amp; Release Metadata:</strong> Artist names, bios, social/DSP links, track titles, ISRC/UPC codes, release dates, royalty split collaborator names/emails, and uploaded audio masters (WAV/FLAC) and cover artwork (PNG/JPEG).</li>
      <li><strong>Artist Portal Accounts:</strong> Email address, display name, and securely salted &amp; hashed passwords (PBKDF2-HMAC-SHA256) when artists register through an embedded Artist Portal.</li>
      <li><strong>Fan Pre-Save Data:</strong> When website visitors submit a Pre-Save form on a Smart Link widget, we store the fan's email address, optional name, and preferred streaming platform solely on behalf of the Wix site owner / artist.</li>
    </ul>

    <h2>2. How We Use Information</h2>
    <ul>
      <li>To perform automated technical quality control (audio sample rate/bit depth and artwork resolution inspection).</li>
      <li>To prepare DDEX ERN 4.3 delivery packages or transmit approved releases to connected Digital Service Providers (DSPs) and white-label distribution partners.</li>
      <li>To calculate collaborator royalty splits, display streaming statements, and log payout requests.</li>
      <li>To power embeddable Smart Link &amp; Pre-Save widgets and provide fan Pre-Save lists to the site owner.</li>
    </ul>

    <h2>3. Data Sharing &amp; Third Parties</h2>
    <p>We do <strong>not</strong> sell personal data. Release metadata and assets are shared only with authorized music distribution partners or DSPs selected by the site owner for delivery. Each Wix site's catalog is logically isolated by its Wix <code>instanceId</code>.</p>

    <h2>4. Data Retention &amp; Deletion (GDPR / CCPA)</h2>
    <p>We retain data while your Wix app installation is active. When the app is uninstalled from a Wix site or upon written request to <a href="mailto:{email}">{email}</a>, we will export or permanently delete your site's data, artist portal accounts, and fan Pre-Save records within 30 days, subject to royalty accounting and legal obligations.</p>

    <h2>5. Security</h2>
    <p>All traffic is encrypted over HTTPS. Wix Dashboard requests are verified via HMAC-SHA256 signed Wix instance tokens, and Artist Portal passwords are stored using salted PBKDF2-HMAC-SHA256 hashes.</p>

    <h2>6. Contact Us</h2>
    <p>For privacy inquiries, data access, or deletion requests, email <a href="mailto:{email}">{email}</a>.</p>
    """
    return _layout("Privacy Policy", f"How {app} collects, uses, and protects Wix site owner, artist, and fan data.", body)


def render_terms_page() -> str:
    app = html.escape(config.APP_NAME)
    email = html.escape(config.SUPPORT_EMAIL)
    body = f"""
    <p><strong>Effective Date:</strong> December 2026</p>
    <p>By installing or using {app} on Wix, or submitting music through an embedded {app} Artist Portal, you agree to these Terms of Service.</p>

    <div class="callout">
      <strong>Important Rights Notice:</strong> You retain 100% ownership of your master recordings and compositions. You grant {app} and its authorized distribution partners a non-exclusive license strictly to inspect, encode, deliver, promote via Smart Links, and collect royalties for the releases you submit.
    </div>

    <h2>1. Artist Rights Warranty &amp; Originality</h2>
    <p>For every release submitted through {app}, you represent and warrant that:</p>
    <ul>
      <li>You own or hold valid written licenses for 100% of the sound recordings, musical compositions, samples, beats, featured vocals, and cover artwork.</li>
      <li>Your submission does not infringe any third-party copyright, trademark, publicity, or moral rights.</li>
      <li>All royalty split percentages and collaborator emails entered accurately reflect your agreements with co-writers, producers, and performers.</li>
    </ul>

    <h2>2. Prohibited Content &amp; Anti-Streaming Fraud Policy</h2>
    <ul>
      <li><strong>No Artificial Streaming:</strong> Using bots, click farms, paid playlist schemes promising guaranteed streams, or manipulated playback is strictly prohibited.</li>
      <li><strong>No Unauthorized AI Clones or Uncleared Samples:</strong> Releases mimicking another artist's voice/likeness without written consent or containing uncleared samples will be rejected or taken down immediately.</li>
      <li>We reserve the right to reject, withhold royalties on, or issue immediate DSP takedowns for any release flagged for copyright infringement or fraudulent streaming activity.</li>
    </ul>

    <h2>3. Quality Control (QC) &amp; DSP Delivery</h2>
    <p>DSPs (such as Spotify, Apple Music, TikTok, YouTube Music, and Amazon Music) maintain independent content and formatting guidelines. Passing {app}'s technical QC check does not guarantee acceptance by every store. Final delivery timelines depend on the selected delivery workflow (Concierge Review or connected white-label distributor) and DSP processing windows.</p>

    <h2>4. Billing, Subscriptions &amp; Royalties</h2>
    <ul>
      <li>App subscriptions are billed and managed through the <strong>Wix App Market Billing</strong> system in accordance with Wix's billing and cancellation policies.</li>
      <li>Commission rates (if applicable to your selected plan tier) are displayed transparently inside your Dashboard before submission.</li>
      <li>Royalty payouts are subject to receipt of cleared funds from DSPs/distribution partners and minimum payout verification.</li>
    </ul>

    <h2>5. Limitation of Liability &amp; Indemnification</h2>
    <p>You agree to indemnify and hold {app} harmless from any third-party claim, takedown fee, or legal cost arising from uncleared content or breach of these Terms. The service is provided "as is" without warranty of uninterrupted availability or specific streaming revenue.</p>

    <h2>6. Contact</h2>
    <p>Questions about these Terms or copyright takedown notices (DMCA): <a href="mailto:{email}">{email}</a>.</p>
    """
    return _layout("Terms of Service", f"Distribution rights, anti-fraud policy, and Wix App Market terms for {app}.", body)


def render_support_page() -> str:
    app = html.escape(config.APP_NAME)
    email = html.escape(config.SUPPORT_EMAIL)
    body = f"""
    <h2>Need Help with {app}?</h2>
    <p>We support Wix site owners, record labels, and independent artists using {app} for music distribution, Smart Links, and Pre-Save campaigns.</p>
    <a class="btn" href="mailto:{email}?subject={html.escape(config.APP_NAME)}%20Support%20Request">Email Support: {email}</a>

    <h2>Quick Setup Checklist for Wix Site Owners</h2>
    <ul>
      <li><strong>Admin Dashboard:</strong> Open your Wix Site Dashboard → <strong>Music Distribution</strong> to manage releases, inspect Concierge QC submissions, export DDEX ERN 4.3 XML, and track royalties.</li>
      <li><strong>Smart Link &amp; Pre-Save Widget:</strong> Add the <strong>Smart Link &amp; Pre-Save</strong> widget in the Wix Editor and open its Settings panel to choose your featured release, theme, accent color, and countdown.</li>
      <li><strong>Public Artist Portal:</strong> Embed your site's <code>/portal</code> link on any public Wix page so artists can create accounts, upload WAV/FLAC masters, and submit releases directly to your catalog.</li>
    </ul>

    <h2>DSP Technical Spec Quick Reference</h2>
    <ul>
      <li><strong>Audio Format:</strong> Uncompressed WAV or lossless FLAC, 16-bit or 24-bit, minimum 44.1 kHz stereo (MP3 files are rejected by DSP QC).</li>
      <li><strong>Cover Artwork:</strong> 1:1 square RGB PNG or JPEG, 3000 &times; 3000 px recommended (1400 &times; 1400 px minimum). No blurry upscales, URLs, or store logos.</li>
      <li><strong>Lead Time:</strong> Submit at least 14–21 days before your release date for Spotify editorial playlist pitching and Pre-Save campaigns.</li>
      <li><strong>Royalty Splits:</strong> Collaborator split percentages must total exactly 100%.</li>
    </ul>

    <h2>Copyright / DMCA Takedown Requests</h2>
    <p>If you believe content distributed via {app} infringes your copyright, send the release title, artist name, UPC/ISRC (if known), and proof of ownership to <a href="mailto:{email}">{email}</a> for expedited review.</p>
    """
    return _layout("Support & Help Center", f"Setup help, audio/artwork specs, and direct support for {app}.", body)
