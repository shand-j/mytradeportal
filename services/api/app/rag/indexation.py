"""Deterministic ONS Construction Output Price Index escalation.

Indexation is arithmetic, not retrieval: the LLM must never do index maths.
This module loads the bundled ONS OPI table (OGL v3.0, attribution in the
JSON) and exposes a pure ``index_factor`` the quote validator/pricing code
can call to uplift a dated catalogue/labour norm to a target period.

Default series is Housing repair and maintenance — closest to domestic
electrical repair work; All new work overstates it. Refresh quarterly from
ONS (next release recorded in the JSON).
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, cast

_DATA = Path(__file__).parent / "data" / "ons_construction_opi.json"
DEFAULT_SERIES = "Repair & maintenance | Housing repair and maintenance"


@lru_cache(maxsize=1)
def _table() -> dict[str, Any]:
    return cast("dict[str, Any]", json.loads(_DATA.read_text(encoding="utf-8")))


def available_series() -> list[str]:
    return sorted(_table()["series"])


def index_value(period: str, series: str = DEFAULT_SERIES) -> float:
    """Index (2015=100) for ``period`` as YYYY-MM. Raises KeyError if absent."""
    try:
        return float(_table()["series"][series][period])
    except KeyError as exc:
        raise KeyError(f"No ONS OPI value for series={series!r} period={period!r}") from exc


def latest_period(series: str = DEFAULT_SERIES) -> str:
    return str(max(_table()["series"][series]))


def index_factor(from_period: str, to_period: str, series: str = DEFAULT_SERIES) -> float:
    """Multiplier to escalate a price from ``from_period`` to ``to_period``."""
    return index_value(to_period, series) / index_value(from_period, series)


def escalate(
    amount_gbp: float, from_period: str, to_period: str, series: str = DEFAULT_SERIES
) -> float:
    """Escalate ``amount_gbp`` between periods, rounded to pence."""
    return round(amount_gbp * index_factor(from_period, to_period, series), 2)
