from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Dict, List

import config
from adapters.base import BaseDeliveryAdapter, DeliveryResult


class SonoSuiteDeliveryAdapter(BaseDeliveryAdapter):
    name = "sonosuite"
    display_name = "SonoSuite White-Label API"
    description = (
        "Direct B2B white-label music distribution via SonoSuite (DDEX delivery to 200+ DSPs, "
        "automated royalty ingestion). Requires SONOSUITE_API_KEY in .env."
    )
    requires_credentials = True

    def is_configured(self) -> bool:
        return bool(config.SONOSUITE_API_KEY)

    def submit_release(
        self,
        release: Dict[str, Any],
        tracks: List[Dict[str, Any]],
        splits: List[Dict[str, Any]],
    ) -> DeliveryResult:
        if not self.is_configured():
            return DeliveryResult(
                success=False,
                status="draft",
                message=(
                    "SonoSuite API key is not configured. Set SONOSUITE_API_KEY in .env, "
                    "or switch to Sandbox / Concierge adapter in Settings."
                ),
            )

        payload = {
            "title": release.get("title"),
            "artist": release.get("artist_name"),
            "label": release.get("record_label") or "Independent",
            "release_type": release.get("release_type") or "single",
            "genre": release.get("genre"),
            "release_date": release.get("release_date"),
            "upc": release.get("upc") or None,
            "explicit": bool(release.get("explicit")),
            "stores": release.get("dsps") or [],
            "tracks": [
                {
                    "title": t.get("title"),
                    "isrc": t.get("isrc") or None,
                    "track_number": idx,
                    "explicit": bool(t.get("explicit")),
                    "audio_url": t.get("audio_url"),
                }
                for idx, t in enumerate(tracks, start=1)
            ],
        }

        req = urllib.request.Request(
            f"{config.SONOSUITE_API_URL.rstrip('/')}/albums",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {config.SONOSUITE_API_KEY}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return DeliveryResult(
                    success=True,
                    status="delivered",
                    external_id=str(data.get("id", "")),
                    upc=str(data.get("upc") or release.get("upc") or ""),
                    message="Submitted to SonoSuite for DSP inspection & delivery.",
                    raw_response=data,
                )
        except urllib.error.URLError as exc:
            return DeliveryResult(
                success=False,
                status="error",
                message=f"SonoSuite API error: {exc}",
            )

    def takedown_release(self, release: Dict[str, Any], reason: str = "") -> DeliveryResult:
        if not self.is_configured():
            return DeliveryResult(
                success=False,
                status=release.get("status") or "live",
                message="SonoSuite API key not configured.",
            )
        ext_id = release.get("external_delivery_id")
        if not ext_id:
            return DeliveryResult(success=True, status="takedown", message="Marked taken down locally.")

        req = urllib.request.Request(
            f"{config.SONOSUITE_API_URL.rstrip('/')}/albums/{ext_id}/takedown",
            data=json.dumps({"reason": reason}).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {config.SONOSUITE_API_KEY}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return DeliveryResult(
                    success=True,
                    status="takedown",
                    external_id=ext_id,
                    message="SonoSuite takedown request accepted.",
                    raw_response=data,
                )
        except urllib.error.URLError as exc:
            return DeliveryResult(success=False, status="error", message=f"SonoSuite API error: {exc}")
