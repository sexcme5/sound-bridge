from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from email.message import Message
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import config
from database import Database
from ddex_exporter import generate_ddex_ern_xml
from demo_assets import generate_cover_png, generate_demo_wav
from qc_validator import inspect_audio_file, inspect_image_file, validate_release_qc
from server import SoundBridgeHandler
from wix_auth import create_signed_wix_instance, verify_wix_instance


class _FakeSocket:
    def __init__(self, raw_request: bytes) -> None:
        self._rfile = io.BytesIO(raw_request)
        self._wfile = io.BytesIO()

    def makefile(self, mode: str, *args, **kwargs):
        return self._rfile if "r" in mode else self._wfile

    def sendall(self, data: bytes) -> None:
        self._wfile.write(data)

    def close(self) -> None:
        pass


def dispatch_http(db: Database, method: str, path: str, body: dict | None = None, instance: str = "demo-wix-site"):
    """Invoke SoundBridgeHandler end-to-end in-process (full HTTP parsing & serialization, no TCP socket needed)."""
    payload = json.dumps(body).encode("utf-8") if body is not None else b""
    lines = [
        f"{method} {path} HTTP/1.1",
        "Host: 127.0.0.1:8085",
        f"X-Wix-Instance: {instance}",
    ]
    if body is not None:
        lines.append("Content-Type: application/json")
        lines.append(f"Content-Length: {len(payload)}")
    raw_req = ("\r\n".join(lines) + "\r\n\r\n").encode("utf-8") + payload

    class BoundHandler(SoundBridgeHandler):
        pass

    BoundHandler.db = db
    sock = _FakeSocket(raw_req)
    BoundHandler(sock, ("127.0.0.1", 0), None)  # type: ignore[arg-type]

    raw_resp = sock._wfile.getvalue()
    head, _, resp_body = raw_resp.partition(b"\r\n\r\n")
    head_lines = head.decode("utf-8", errors="replace").split("\r\n")
    status_code = int(head_lines[0].split(" ")[1])
    headers = Message()
    for line in head_lines[1:]:
        if ":" in line:
            k, v = line.split(":", 1)
            headers[k.strip()] = v.strip()

    ctype = headers.get("Content-Type", "")
    if "application/json" in ctype:
        return status_code, headers, json.loads(resp_body.decode("utf-8"))
    return status_code, headers, resp_body.decode("utf-8", errors="replace")


class SoundBridgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        os.environ["QUIET_LOGS"] = "1"
        cls.tmpdir = tempfile.TemporaryDirectory()
        tmp_path = Path(cls.tmpdir.name)
        cls.db = Database(db_path=tmp_path / "test.db", upload_dir=tmp_path / "uploads")
        cls.db.seed_demo_data("demo-wix-site")

    @classmethod
    def tearDownClass(cls) -> None:
        cls.tmpdir.cleanup()

    def test_binary_qc_inspectors(self) -> None:
        tmp = Path(self.tmpdir.name)
        good_png = generate_cover_png(tmp / "good_3000.png", size=3000)
        small_png = generate_cover_png(tmp / "small_500.png", size=500)
        good_wav = generate_demo_wav(tmp / "good.wav", duration_sec=0.5)
        fake_mp3 = tmp / "lossy.mp3"
        fake_mp3.write_bytes(b"ID3" + b"\x00" * 128)

        img_ok = inspect_image_file(good_png)
        self.assertTrue(img_ok["valid"])
        self.assertEqual(img_ok["width"], 3000)
        self.assertEqual(img_ok["height"], 3000)

        img_small = inspect_image_file(small_png)
        self.assertEqual(img_small["width"], 500)

        wav_ok = inspect_audio_file(good_wav)
        self.assertTrue(wav_ok["valid"])
        self.assertTrue(wav_ok["lossless"])
        self.assertEqual(wav_ok["sample_rate"], 44100)
        self.assertEqual(wav_ok["bit_depth"], 16)

        mp3_meta = inspect_audio_file(fake_mp3)
        self.assertEqual(mp3_meta["format"], "MP3")
        self.assertFalse(mp3_meta["lossless"])

        qc_bad = validate_release_qc(
            {
                "title": "Test Drop",
                "artist_name": "Tester",
                "genre": "Pop",
                "release_date": "2027-01-15",
                "dsps": ["spotify"],
                "cover_filename": "small_500.png",
            },
            [{"title": "Track 1", "audio_filename": "lossy.mp3"}],
            [{"collaborator_name": "A", "percentage": 60}],
            upload_dir=tmp,
        )
        self.assertFalse(qc_bad["passed"])
        codes = {e["code"] for e in qc_bad["errors"]}
        self.assertIn("ARTWORK", codes)
        self.assertIn("SPLITS", codes)
        self.assertIn("TRACK_1_AUDIO", codes)

    def test_wix_hmac_instance_verification(self) -> None:
        old_secret = config.WIX_APP_SECRET
        old_sandbox = config.WIX_SANDBOX_MODE
        try:
            config.WIX_APP_SECRET = "super-secret-wix-key"
            config.WIX_SANDBOX_MODE = False
            token = create_signed_wix_instance(
                {"instanceId": "wix_inst_99", "vendorProductId": "soundbridge_indie_pro", "permissions": "OWNER"},
                secret="super-secret-wix-key",
            )
            verified = verify_wix_instance(token)
            self.assertTrue(verified["valid"])
            self.assertEqual(verified["instanceId"], "wix_inst_99")
            self.assertEqual(verified["vendorProductId"], "soundbridge_indie_pro")

            tampered = "AAAA" + token[4:]
            rejected = verify_wix_instance(tampered)
            self.assertFalse(rejected["valid"])
        finally:
            config.WIX_APP_SECRET = old_secret
            config.WIX_SANDBOX_MODE = old_sandbox

    def test_ddex_ern_xml_generation(self) -> None:
        xml_str = generate_ddex_ern_xml(
            {
                "id": "rel_test",
                "title": "Solar Drift",
                "artist_name": "Maya Solis",
                "release_type": "single",
                "genre": "Electronic",
                "release_date": "2027-02-01",
                "upc": "198011223344",
                "dsps": ["spotify", "apple_music"],
            },
            [{"title": "Solar Drift", "isrc": "US-SB1-26-99999", "duration_sec": 205, "audio_filename": "solar.wav"}],
        )
        root = ET.fromstring(xml_str)
        self.assertIn("NewReleaseMessage", root.tag)
        self.assertIn("198011223344", xml_str)
        self.assertIn("US-SB1-26-99999", xml_str)

    def test_end_to_end_api_lifecycle(self) -> None:
        # 1. Static HTML pages & Wix CSP headers
        status, headers, html = dispatch_http(self.db, "GET", "/dashboard")
        self.assertEqual(status, 200)
        self.assertIn("SoundBridge", html)
        self.assertIn("https://*.wix.com", headers.get("Content-Security-Policy", ""))

        status, _, widget_html = dispatch_http(self.db, "GET", "/widget")
        self.assertEqual(status, 200)
        self.assertIn("Smart Link", widget_html)

        # 2. Bootstrap returns seeded demo data
        status, _, boot = dispatch_http(self.db, "GET", "/api/bootstrap")
        self.assertEqual(status, 200)
        self.assertGreaterEqual(len(boot["artists"]), 2)
        self.assertGreaterEqual(len(boot["releases"]), 3)
        artist_id = boot["artists"][0]["id"]

        # 3. Create draft release with valid demo assets
        status, _, created = dispatch_http(
            self.db,
            "POST",
            "/api/releases",
            {
                "artist_id": artist_id,
                "title": "Golden Frequency",
                "release_type": "single",
                "genre": "Pop",
                "release_date": "2027-03-01",
                "dsps": ["spotify", "apple_music", "tiktok"],
                "cover_filename": "demo_cover_midnight.png",
                "tracks": [{"title": "Golden Frequency", "audio_filename": "demo_midnight_echoes.wav"}],
                "splits": [
                    {"collaborator_name": "Maya Solis", "email": "maya@novawave.io", "role": "Artist", "percentage": 100}
                ],
            },
        )
        self.assertEqual(status, 201)
        rel_id = created["release"]["id"]
        self.assertTrue(created["release"]["qc_report"]["passed"])

        # 4. Submit via Concierge Queue -> lands in_review
        status, _, sub = dispatch_http(self.db, "POST", f"/api/releases/{rel_id}/submit", {"adapter": "concierge"})
        self.assertEqual(status, 200)
        self.assertEqual(sub["release"]["status"], "in_review")

        # 5. Approve in Concierge Queue -> becomes live with Smart Links
        status, _, rev = dispatch_http(self.db, "POST", f"/api/releases/{rel_id}/review", {"action": "approve"})
        self.assertEqual(status, 200)
        self.assertEqual(rev["release"]["status"], "live")
        self.assertIn("spotify", rev["release"]["dsp_links"])

        # 6. Export DDEX ERN 4.3 XML
        status, _, xml_body = dispatch_http(self.db, "GET", f"/api/releases/{rel_id}/ddex")
        self.assertEqual(status, 200)
        self.assertIn("NewReleaseMessage", xml_body)

        # 7. Public Smart Link Widget + Fan Pre-Save + Click tracking
        status, _, pub = dispatch_http(self.db, "GET", f"/api/public/widget?instance=demo-wix-site&release={rel_id}")
        self.assertEqual(status, 200)
        self.assertEqual(pub["release"]["id"], rel_id)

        status, _, ps = dispatch_http(
            self.db,
            "POST",
            "/api/public/presave",
            {"release_id": rel_id, "fan_email": "superfan@example.com", "fan_name": "Super Fan", "preferred_dsp": "spotify"},
        )
        self.assertEqual(status, 201)
        self.assertTrue(ps["ok"])

        # 8. Royalties simulation + payout request
        status, _, sim = dispatch_http(self.db, "POST", "/api/royalties/simulate", {"period": "2026-12"})
        self.assertEqual(status, 201)
        self.assertGreater(sim["entries_added"], 0)

        status, _, pay = dispatch_http(
            self.db,
            "POST",
            "/api/payouts",
            {"recipient_name": "Maya Solis", "recipient_email": "maya@novawave.io", "amount_usd": 50.0, "method": "PayPal"},
        )
        self.assertEqual(status, 201)
        self.assertTrue(pay["ok"])

        # 9. Wix Billing Webhook updates tenant plan
        status, _, wh = dispatch_http(
            self.db,
            "POST",
            "/api/wix/webhooks",
            {
                "eventType": "PaidPlanPurchased",
                "instanceId": "new-artist-site",
                "data": {"vendorProductId": "soundbridge_indie_pro"},
            },
        )
        self.assertEqual(status, 200)
        status, _, new_boot = dispatch_http(self.db, "GET", "/api/bootstrap", instance="new-artist-site")
        self.assertEqual(new_boot["tenant"]["plan_id"], "indie")


if __name__ == "__main__":
    unittest.main(verbosity=2)
