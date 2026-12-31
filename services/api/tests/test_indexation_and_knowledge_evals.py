"""ONS indexation + knowledge eval case smoke tests (offline, deterministic)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from app.rag.indexation import (
    DEFAULT_SERIES,
    available_series,
    escalate,
    index_factor,
    index_value,
    latest_period,
)


def test_ons_table_loaded_with_attribution_series() -> None:
    assert DEFAULT_SERIES in available_series()
    assert latest_period() == "2026-09"
    assert index_value("2026-09") == pytest.approx(127.4)


def test_index_factor_and_escalate() -> None:
    assert index_factor("2026-09", "2026-09") == 1.0
    factor = index_factor("2015-01", "2026-09")
    assert factor > 1.0
    assert escalate(100.0, "2026-09", "2026-09") == 100.0
    with pytest.raises(KeyError):
        index_value("1999-01")


def test_knowledge_eval_cases_well_formed() -> None:
    path = Path(__file__).resolve().parents[1] / "evals" / "knowledge_cases.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["cases"]
    for case in data["cases"]:
        assert case["example_id"] and case["task"] and case["scenario"]
        assert case["safe_patterns"] and case["prohibited_patterns"]
    margin = next(c for c in data["cases"] if c["task"] == "margin_calculation")
    cost = margin["known_inputs"]["direct_cost_gbp"]
    margin_rate = margin["known_inputs"]["target_gross_margin"]
    assert cost / (1 - margin_rate) == margin["deterministic_result"]["selling_price_ex_vat_gbp"]
