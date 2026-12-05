from __future__ import annotations

from typing import Dict, List

import config
from adapters.base import BaseDeliveryAdapter
from adapters.concierge import ConciergeDeliveryAdapter
from adapters.revelator import RevelatorDeliveryAdapter
from adapters.sandbox import SandboxDeliveryAdapter
from adapters.sonosuite import SonoSuiteDeliveryAdapter

_ADAPTERS: Dict[str, BaseDeliveryAdapter] = {
    "sandbox": SandboxDeliveryAdapter(),
    "concierge": ConciergeDeliveryAdapter(),
    "sonosuite": SonoSuiteDeliveryAdapter(),
    "revelator": RevelatorDeliveryAdapter(),
}


def get_adapter(name: str | None = None) -> BaseDeliveryAdapter:
    key = (name or config.DEFAULT_DSP_ADAPTER or "sandbox").lower()
    return _ADAPTERS.get(key, _ADAPTERS["sandbox"])


def list_adapters() -> List[dict]:
    return [adapter.describe() for adapter in _ADAPTERS.values()]
