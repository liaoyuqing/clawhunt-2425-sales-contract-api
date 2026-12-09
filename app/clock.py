"""Injectable clock.

Business rules such as "quote is not expired" and "contract number uses the
current month" must be testable without sleeping, so every call site asks this
module for the current instant instead of calling datetime.now() directly.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Callable

_override: Callable[[], datetime] | None = None


def now_utc() -> datetime:
    if _override is not None:
        value = _override()
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value
    return datetime.now(timezone.utc)


def set_clock(fn: Callable[[], datetime] | None) -> None:
    global _override
    _override = fn


def reset_clock() -> None:
    set_clock(None)
