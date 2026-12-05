from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Dict, List

import config
from adapters.base import BaseDeliveryAdapter, DeliveryResult


class RevelatorDeliveryAdapter(BaseDeliveryAdapter):
    name = "revelator"
    display_name = "Revelator Distribution API"
    description = (
        "Enterprise white-label DSP delivery, automated royalty accounting, and Web3/rights "
        "management via Revelator. Requires REVELATOR_API_KEY in .env."
    )
    requires_credentials = True

    def is_configured(self) -> bool:
        return bool(config.REVELATOR_API_KEY)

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
                    "Revelator API key is not configured. Set REVELATOR_API_KEY in .env, "
                    "or switch to Sandbox / Concierge adapter in Settings."
                ),
            )

        payload = {
            "releaseTitle": release.get("title"),
            "primaryArtist": release.get("artist_name"),
            "labelName": release.get("record_label") or "Independent",
            "releaseDate": release.get("release_date"),
            "primaryGenre": release.get("genre"),
            "upc": release.get("upc") or None,
            "targetStores": release.get("dsps") or [],
            "tracks": [
                {
                    "title": t.get("title"),
                    "isrc": t.get("isrc") or None,
                    "explicit": bool(t.get("explicit")),
                    "audioUrl": t.get("audio_url"),
                }
                for t in tracks
            ],
            "royaltySplits": splits,
        }

        req = urllib.request.Request(
            f"{config.REVELATOR_API_URL.rstrip('/')}/releases/distribute",
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "X-Api-Key": config.REVELATOR_API_KEY,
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
                    external_id=str(data.get("releaseId", "")),
                    upc=str(data.get("upc") or release.get("upc") or ""),
                    message="Submitted to Revelator for DSP delivery.",
                    raw_response=data,
                )
        except urllib.error.URLError as exc:
            return DeliveryResult(success=False, status="error", message=f"Revelator API error: {exc}")

    def takedown_release(self, release: Dict[str, Any], reason: str = "") -> DeliveryResult:
        if not self.is_configured():
            return DeliveryResult(
                success=False,
                status=release.get("status") or "live",
                message="Revelator API key not configured.",
            )
        ext_id = release.get("external_delivery_id")
        if not ext_id:
            return DeliveryResult(success=True, status="takedown", message="Marked taken down locally.")

        req = urllib.request.Request(
            f"{config.REVELATOR_API_URL.rstrip('/')}/releases/{ext_id}/takedown",
            data=json.dumps({"reason": reason}).encode("utf-8"),
            headers={
                "X-Api-Key": config.REVELATOR_API_KEY,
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
                    message="Revelator takedown issued.",
                    raw_response=data,
                )
        except urllib.error.URLError as exc:
            return DeliveryResult(success=False, status="error", message=f"Revelator API error: {exc}")
