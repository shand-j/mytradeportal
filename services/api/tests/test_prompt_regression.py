"""Golden prompt-regression set for the top-3 domestic job types.

Offline-only: replays the canned fixtures in ``evals/fixtures/canned_responses.json``
against the structural expectations in ``prompt_regression_set.json``. Bumps to
``QUOTE_DRAFT_PROMPT_VERSION`` must be paired with an update to the regression
fixture; otherwise this test fails and blocks prompt promotion.
"""

from __future__ import annotations

import json
from decimal import Decimal
from pathlib import Path
from typing import TypedDict, cast

import pytest
from app.rag.generation import QUOTE_DRAFT_PROMPT_VERSION
from app.rag.validation import QUOTE_LINE_STYLE_ITEMISED, validate_generated_quote
from evals.run_evals import GoldenJob, load_fixtures, score_job


class _JobSpec(TypedDict):
    id: str
    rationale: str
    expected_kinds: list[str]
    expected_keywords: list[str]
    min_keyword_hits: int
    price_band_gbp: list[int]
    min_line_count: int
    max_line_count: int
    required_phrases: list[str]


class _RegressionSet(TypedDict):
    prompt_version: str
    line_style: str
    fixture_source: str
    jobs: list[_JobSpec]


EVALS_DIR = Path(__file__).resolve().parents[1] / "evals"
REGRESSION_PATH = EVALS_DIR / "fixtures" / "prompt_regression_set.json"
CANNED_PATH = EVALS_DIR / "fixtures" / "canned_responses.json"


def _load_regression() -> _RegressionSet:
    return cast("_RegressionSet", json.loads(REGRESSION_PATH.read_text(encoding="utf-8")))


def _build_golden(job_spec: _JobSpec) -> GoldenJob:
    band = job_spec["price_band_gbp"]
    return GoldenJob(
        id=job_spec["id"],
        description=job_spec["rationale"],
        property_type=None,
        expected_kinds=job_spec["expected_kinds"],
        expected_keywords=job_spec["expected_keywords"],
        min_keyword_hits=job_spec["min_keyword_hits"],
        price_band_gbp=(Decimal(str(band[0])), Decimal(str(band[1]))),
    )


def test_prompt_version_matches_regression_fixture() -> None:
    regression = _load_regression()
    expected = regression["prompt_version"]
    assert expected == QUOTE_DRAFT_PROMPT_VERSION, (
        f"QUOTE_DRAFT_PROMPT_VERSION ({QUOTE_DRAFT_PROMPT_VERSION}) does not match "
        f"the regression fixture ({expected}). Update the fixture and re-capture "
        f"canned responses before promoting this prompt."
    )


@pytest.mark.parametrize("job_spec", _load_regression()["jobs"], ids=lambda j: j["id"])
def test_top3_prompt_regression(job_spec: _JobSpec) -> None:
    """Each top-3 job type must meet its structural constraints from the fixture."""
    fixtures = load_fixtures(CANNED_PATH)

    job_id = job_spec["id"]
    assert job_id in fixtures, f"no canned fixture for regression job {job_id}"
    generated = fixtures[job_id]

    tenant_settings = {
        "minimum_charge": "75.00",
        "markup_percent": "15",
        "hourly_labour_rate": "65.00",
        "quote_line_style": QUOTE_LINE_STYLE_ITEMISED,
    }
    validated = validate_generated_quote(
        generated=generated,
        retrieved_items=[],
        tenant_settings=tenant_settings,
        retrieval_quality=None,
        job_description=job_spec["rationale"],
    )
    job = _build_golden(job_spec)
    score = score_job(job, generated, validated, line_style=QUOTE_LINE_STYLE_ITEMISED)

    assert score.error is None, f"validation error for {job_id}: {score.error}"
    assert score.passed, f"{job_id} failed structural regression: {score.details}"

    min_count = job_spec["min_line_count"]
    max_count = job_spec["max_line_count"]
    assert min_count <= score.line_count <= max_count, (
        f"{job_id} line count {score.line_count} outside [{min_count}, {max_count}]"
    )

    descriptions = " ".join(
        str(line.get("description", "")).lower() for line in generated.get("line_items", [])
    )
    for phrase in job_spec["required_phrases"]:
        assert phrase.lower() in descriptions, (
            f"{job_id} missing required phrase {phrase!r} in descriptions"
        )
