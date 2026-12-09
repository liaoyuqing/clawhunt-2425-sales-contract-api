"""Copy rules between a quotation snapshot and a contract row.

Contracts never recompute money: the five amount fields and the five lease fields
are copied verbatim from sales_quotes.calc_snapshot at generation time. The same
ten keys are frozen for PATCH, so the read path can stay independent of the quote
table and a later quote revision cannot move an existing contract.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

MONEY_FIELDS: tuple[str, ...] = (
    "final_monthly_cents",
    "free_days",
    "contract_total_cents",
    "first_year_amount_cents",
    "deposit_cents",
)

LEASE_FIELDS: tuple[str, ...] = (
    "unit_ids",
    "start_date",
    "end_date",
    "term_months",
    "payment_cycle",
)

#: Ten columns PATCH must refuse: five money and five lease fields.
FROZEN_FIELDS: tuple[str, ...] = MONEY_FIELDS + LEASE_FIELDS

SNAPSHOT_REQUIRED_KEYS: tuple[str, ...] = FROZEN_FIELDS

PAYMENT_CYCLES: frozenset[str] = frozenset({"monthly", "quarterly", "semi_annual", "annual"})

USCC_PATTERN = re.compile(r"^[0-9A-HJ-NPQRTUWXY]{18}$")


class SnapshotError(Exception):
    """Raised when a quotation snapshot cannot seed a contract."""

    def __init__(self, missing: list[str], invalid: list[str] | None = None) -> None:
        self.missing = missing
        self.invalid = invalid or []
        super().__init__("snapshot missing keys: " + ", ".join(missing))


def _as_int(value: Any, key: str, problems: list[str]) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        problems.append(key + " must be an integer")
        return 0
    return value


def _as_date(value: Any, key: str, problems: list[str]) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError:
            problems.append(key + " must be an ISO date")
            return date(1970, 1, 1)
    problems.append(key + " must be an ISO date")
    return date(1970, 1, 1)


def extract_frozen(snapshot: dict[str, Any]) -> dict[str, Any]:
    """Return the ten contract columns copied from the snapshot.

    A missing key is a data defect, not a client error: the caller maps
    SnapshotError to 500 rather than silently storing zero.
    """
    missing = [key for key in SNAPSHOT_REQUIRED_KEYS if key not in snapshot]
    if missing:
        raise SnapshotError(missing)

    problems: list[str] = []
    values: dict[str, Any] = {}
    for key in MONEY_FIELDS:
        values[key] = _as_int(snapshot[key], key, problems)
    for key in ("term_months",):
        values[key] = _as_int(snapshot[key], key, problems)
    values["unit_ids"] = snapshot["unit_ids"]
    if not isinstance(values["unit_ids"], list) or not values["unit_ids"]:
        problems.append("unit_ids must be a non-empty list")
    elif not all(isinstance(item, str) for item in values["unit_ids"]):
        problems.append("unit_ids must contain strings")
    values["start_date"] = _as_date(snapshot["start_date"], "start_date", problems)
    values["end_date"] = _as_date(snapshot["end_date"], "end_date", problems)
    values["payment_cycle"] = snapshot["payment_cycle"]
    if values["payment_cycle"] not in PAYMENT_CYCLES:
        problems.append("payment_cycle is not a supported value")

    if problems:
        raise SnapshotError([], problems)
    if values["term_months"] <= 0:
        raise SnapshotError([], ["term_months must be positive"])
    if values["end_date"] <= values["start_date"]:
        raise SnapshotError([], ["end_date must be after start_date"])
    return values


def snapshot_keys_documented() -> list[str]:
    """Startup self-check helper: the fixture snapshot must cover every key."""
    return list(SNAPSHOT_REQUIRED_KEYS)
