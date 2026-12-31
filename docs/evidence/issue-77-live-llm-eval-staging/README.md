# Issue #77 — staging-only live LLM eval evidence

Staging-only slice as dispatched in the issue comment dated 2026-12-31.
Production reindex and production-data live evals are explicitly scoped out
of this run.

## Blocker: no LLM/retrieval provider credentials in runner

The runner environment has none of the variables required for a live LLM call
or for retrieval-backed evals:

- `LLM_API_BASE`
- `LLM_API_KEY`
- `LLM_MODEL`
- `OPENAI_API_KEY`
- `QDRANT_URL`
- `EMBEDDING_API_BASE`
- `EMBEDDING_API_KEY`

Because the repository's CI hard rules prohibit live LLM/Paddle calls from
automated runners (`.github/workflows/ci.yml`, `docs/ci-hard-rules.md`), and
the runner instruction prohibits calling live LLM providers, this run is an
evidence-stop rather than a speculative code change.

The missing variables are named above (values are not shown). Re-run with a
staging-safe LLM endpoint and optional Qdrant/embedding credentials to collect
live scores.

## Offline baseline run

Command executed (no API keys required):

```bash
cd services/api
python -m evals.run_evals --threshold 70
```

Result:

- Overall pass rate: **100% (15/15)**
- Threshold: **70%** — met
- Mean confidence (passing): **0.71**
- Kinds coverage: 100%
- Keyword hit-rate: 100%
- Price in band: 100%
- Count sanity: 100%

This proves the eval harness and scoring logic are intact. It does **not**
prove generation quality against a real model or retrieval quality; those
require the credentials listed above.

## Regression tests

The two regression tests named in the issue acceptance criteria were run
against a local Postgres/Redis/Qdrant stack and passed:

```bash
python -m pytest \
  tests/test_quotes_lifecycle.py::test_update_quote_preserves_ai_generated_flags \
  tests/test_quotes_lifecycle.py::test_refine_drops_duplicated_manual_lines \
  -q
# 2 passed
```

The full offline eval test suite also passed:

```bash
python -m pytest tests/test_evals.py -q
# 16 passed
```

The full API test suite was run as a broader regression gate and passed:

```bash
python -m pytest tests -q --no-cov
# 1630 passed, 4 skipped
```

## Recommended next step

1. Provide a staging-safe LLM configuration (`LLM_API_BASE`, `LLM_API_KEY`,
   `LLM_MODEL`) and, if retrieval-backed evals are required, Qdrant + embedding
   credentials (`QDRANT_URL`, `EMBEDDING_API_BASE`, `EMBEDDING_API_KEY`).
2. Re-run `python -m evals.run_evals --live --threshold 70` for the no-retrieval
   baseline, and `python -m evals.run_evals --live --with-retrieval --threshold 70`
   to exercise catalogue grounding.
3. If the live pass rate is below 70%, use the per-job table and confidence
   breakdown to identify whether the root cause is generation, retrieval, or
   validation; then apply a small, evidence-backed fix with targeted tests.

## Scope confirmation

- Production reindex: **not performed**.
- Production data access: **not performed**.
- Provider credential changes: **not performed**.
- Code changes: **none** (no retrieval/grounding fix could be justified without
  live evidence).
