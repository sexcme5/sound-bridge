from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List


@dataclass
class DeliveryResult:
    success: bool
    status: str  # in_review | delivered | live | takedown | rejected | error
    external_id: str = ""
    upc: str = ""
    dsp_links: Dict[str, str] = field(default_factory=dict)
    track_isrcs: Dict[str, str] = field(default_factory=dict)
    message: str = ""
    raw_response: Dict[str, Any] = field(default_factory=dict)


class BaseDeliveryAdapter(ABC):
    """Abstract interface for pluggable DSP distribution backends."""

    name: str = "base"
    display_name: str = "Base Adapter"
    description: str = ""
    requires_credentials: bool = False

    def is_configured(self) -> bool:
        return True

    def describe(self) -> Dict[str, Any]:
        return {
            "id": self.name,
            "name": self.display_name,
            "description": self.description,
            "requires_credentials": self.requires_credentials,
            "configured": self.is_configured(),
        }

    @abstractmethod
    def submit_release(
        self,
        release: Dict[str, Any],
        tracks: List[Dict[str, Any]],
        splits: List[Dict[str, Any]],
    ) -> DeliveryResult:
        raise NotImplementedError

    @abstractmethod
    def takedown_release(self, release: Dict[str, Any], reason: str = "") -> DeliveryResult:
        raise NotImplementedError
