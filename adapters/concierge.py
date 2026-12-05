from __future__ import annotations

from typing import Any, Dict, List

from adapters.base import BaseDeliveryAdapter, DeliveryResult
from adapters.sandbox import _generate_isrc, _generate_upc


class ConciergeDeliveryAdapter(BaseDeliveryAdapter):
    name = "concierge"
    display_name = "Concierge / Manual Review Queue"
    description = (
        "Routes submitted releases to your internal QC & Delivery Queue so your label or team "
        "can inspect assets, export DDEX ERN 4.3 XML, approve releases, and paste live store URLs."
    )
    requires_credentials = False

    def submit_release(
        self,
        release: Dict[str, Any],
        tracks: List[Dict[str, Any]],
        splits: List[Dict[str, Any]],
    ) -> DeliveryResult:
        rel_id = str(release.get("id") or "rel")
        upc = (release.get("upc") or "").strip() or _generate_upc(rel_id)
        track_isrcs: Dict[str, str] = {}
        for idx, track in enumerate(tracks, start=1):
            t_id = str(track.get("id") or idx)
            existing = (track.get("isrc") or "").strip()
            track_isrcs[t_id] = existing or _generate_isrc(rel_id, idx)

        return DeliveryResult(
            success=True,
            status="in_review",
            external_id=f"QUEUE-{rel_id[:8].upper()}",
            upc=upc,
            dsp_links=release.get("dsp_links") or {},
            track_isrcs=track_isrcs,
            message="Queued for Concierge QC review. Approve or export DDEX XML from the Review Queue tab.",
        )

    def takedown_release(self, release: Dict[str, Any], reason: str = "") -> DeliveryResult:
        return DeliveryResult(
            success=True,
            status="takedown",
            external_id=release.get("external_delivery_id") or "",
            upc=release.get("upc") or "",
            dsp_links={},
            message=f"Takedown logged in Concierge Queue. Reason: {reason or 'Requested by rights holder'}.",
        )
