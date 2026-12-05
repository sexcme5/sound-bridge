from __future__ import annotations

import hashlib
import random
import re
from typing import Any, Dict, List

from adapters.base import BaseDeliveryAdapter, DeliveryResult


def _slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (value or "release").lower()).strip("-") or "release"


def _generate_upc(seed: str) -> str:
    digest = int(hashlib.sha256(seed.encode("utf-8")).hexdigest()[:12], 16)
    return f"1980{digest % 100000000:08d}"


def _generate_isrc(seed: str, idx: int) -> str:
    digest = int(hashlib.sha256(f"{seed}-{idx}".encode("utf-8")).hexdigest()[:8], 16)
    return f"US-SB1-26-{digest % 100000:05d}"


class SandboxDeliveryAdapter(BaseDeliveryAdapter):
    name = "sandbox"
    display_name = "Sandbox DSP Simulator"
    description = (
        "Instant end-to-end DSP delivery simulator. Auto-assigns UPC/ISRC codes, "
        "generates Smart Links for all selected stores, and marks releases live for local testing."
    )
    requires_credentials = False

    def submit_release(
        self,
        release: Dict[str, Any],
        tracks: List[Dict[str, Any]],
        splits: List[Dict[str, Any]],
    ) -> DeliveryResult:
        rel_id = str(release.get("id") or "rel")
        slug = _slugify(release.get("title") or rel_id)
        upc = (release.get("upc") or "").strip() or _generate_upc(rel_id)

        track_isrcs: Dict[str, str] = {}
        for idx, track in enumerate(tracks, start=1):
            t_id = str(track.get("id") or idx)
            existing = (track.get("isrc") or "").strip()
            track_isrcs[t_id] = existing or _generate_isrc(rel_id, idx)

        dsp_templates = {
            "spotify": f"https://open.spotify.com/album/{hashlib.md5((rel_id + 'sp').encode()).hexdigest()[:22]}",
            "apple_music": f"https://music.apple.com/us/album/{slug}/{random.randint(1700000000, 1799999999)}",
            "tiktok": f"https://www.tiktok.com/music/{slug}-{random.randint(7000000000, 7999999999)}",
            "youtube_music": f"https://music.youtube.com/playlist?list=OLAK5uy_{hashlib.md5((rel_id + 'yt').encode()).hexdigest()[:16]}",
            "amazon_music": f"https://music.amazon.com/albums/B0{hashlib.md5((rel_id + 'am').encode()).hexdigest()[:8].upper()}",
            "tidal": f"https://tidal.com/browse/album/{random.randint(300000000, 399999999)}",
            "deezer": f"https://www.deezer.com/album/{random.randint(500000000, 599999999)}",
            "instagram": f"https://www.instagram.com/reels/audio/{random.randint(100000000000, 999999999999)}/",
        }

        selected_dsps = release.get("dsps") or ["spotify", "apple_music"]
        dsp_links = {dsp: dsp_templates[dsp] for dsp in selected_dsps if dsp in dsp_templates}

        return DeliveryResult(
            success=True,
            status="live",
            external_id=f"SBX-{rel_id[:8].upper()}",
            upc=upc,
            dsp_links=dsp_links,
            track_isrcs=track_isrcs,
            message=f"Delivered in Sandbox mode to {len(dsp_links)} store(s). Smart Links are active.",
            raw_response={"adapter": self.name, "delivered_dsps": list(dsp_links.keys())},
        )

    def takedown_release(self, release: Dict[str, Any], reason: str = "") -> DeliveryResult:
        return DeliveryResult(
            success=True,
            status="takedown",
            external_id=release.get("external_delivery_id") or "",
            upc=release.get("upc") or "",
            dsp_links={},
            message=f"Sandbox takedown issued. Reason: {reason or 'Artist requested takedown'}.",
        )
