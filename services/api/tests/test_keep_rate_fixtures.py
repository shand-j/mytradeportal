"""Keep-rate fixture library regression tests.

Loads the draft/final scenarios in ``services/api/evals/fixtures/keep_rate_scenarios.json``
and asserts that :func:`app.ai_quality.compute_quality_metrics` reproduces the
expected metrics exactly. If the matching algorithm changes, these fixtures must
be updated deliberately and re-approved.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import Any, TypedDict, cast

import pytest
from app.ai_quality import compute_quality_metrics


class _LineItem(TypedDict):
    description: str
    quantity: str
    unit_price: str
    unit: str


class _Snapshot(TypedDict):
    line_items: list[_LineItem]


class _Expected(TypedDict):
    keep_rate: str | None
    price_drift_pct: str | None
    lines_added: int
    lines_removed: int
    description_rewrites: int


class _Scenario(TypedDict):
    id: str
    description: str
    draft: _Snapshot
    final: _Snapshot
    expected: _Expected


FIXTURE_PATH = (
    Path(__file__).resolve().parents[1] / "evals" / "fixtures" / "keep_rate_scenarios.json"
)


def _load_scenarios() -> list[_Scenario]:
    return cast("list[_Scenario]", json.loads(FIXTURE_PATH.read_text(encoding="utf-8")))


SCENARIOS = _load_scenarios()
SCENARIO_IDS = [s["id"] for s in SCENARIOS]


def _decimal_or_none(value: str | None) -> Decimal | None:
    return None if value is None else Decimal(value)


@pytest.mark.parametrize("scenario", SCENARIOS, ids=SCENARIO_IDS)
def test_keep_rate_scenario(scenario: _Scenario) -> None:
    expected = scenario["expected"]
    metrics = compute_quality_metrics(
        cast("dict[str, Any]", scenario["draft"]),
        cast("dict[str, Any]", scenario["final"]),
    )

    assert metrics["keep_rate"] == _decimal_or_none(expected["keep_rate"])
    assert metrics["price_drift_pct"] == _decimal_or_none(expected["price_drift_pct"])
    assert metrics["lines_added"] == expected["lines_added"]
    assert metrics["lines_removed"] == expected["lines_removed"]
    assert metrics["description_rewrites"] == expected["description_rewrites"]
