"""Course catalog source adapters."""

from .bilibili_cheese import BilibiliCheeseSource
from .local import LocalSource
from .oppo_health import OppoHealthSource

__all__ = ["BilibiliCheeseSource", "LocalSource", "OppoHealthSource"]
