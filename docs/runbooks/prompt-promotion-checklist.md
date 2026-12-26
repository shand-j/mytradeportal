# Prompt promotion checklist

Use this checklist before bumping any quote-generation prompt version constant
in `services/api/app/rag/generation.py`.

## Scope

Applies to:

- `QUOTE_DRAFT_PROMPT_VERSION` (itemised quote draft)
- `QUOTE_DRAFT_JOB_SUMMARY_PROMPT_VERSION` (plain-English task-line draft)
- `TRIAGE_FOLLOWUP_PROMPT_VERSION` (portal triage chat)

## Pre-requisites

- [ ] The prompt change is isolated to a single feature branch.
- [ ] No production data, real transactions, or live customer traffic is involved.
- [ ] `MTP_HYGIENE_PASSWORD` and other local secrets are not committed or logged.

## Offline regression gates (must pass in CI)

Run from `services/api`:

```bash
python -m pytest tests/test_keep_rate_fixtures.py -v
python -m pytest tests/test_prompt_regression.py -v
python -m pytest tests/test_evals.py -v
```

- [ ] `test_keep_rate_fixtures.py` — all draft/final pairs reproduce the expected keep-rate metrics exactly.
- [ ] `test_prompt_regression.py` — the current `QUOTE_DRAFT_PROMPT_VERSION` matches `services/api/evals/fixtures/prompt_regression_set.json` and the top-3 job types pass their structural constraints.
- [ ] `test_evals.py` — offline canned-fixture runs pass the default 70% threshold for both `itemised` and `job_summary` line styles.

If any of these fail:

1. Decide whether the failure represents an acceptable behavioural change or a regression.
2. If acceptable, update the fixture files in `services/api/evals/fixtures/` and the expected prompt version in `prompt_regression_set.json` as part of the same commit that bumps the prompt version.
3. Re-run the gates.

## Staging gates (must pass before merge)

Run against the staging deployment with real model credentials:

```bash
python -m evals.run_evals --live --threshold 70
python -m evals.run_evals --live --line-style job_summary --threshold 70
```

- [ ] Live itemised eval passes the agreed threshold.
- [ ] Live job-summary eval passes the agreed threshold.

## Human review gate (must pass before merge)

- [ ] Review at least 5 sample outputs covering: labour-only, materials-heavy, callout/fault-finding, job-summary style, and one edge case (e.g. photos attached, incomplete intake).
- [ ] Confirm guide-price disclaimers are present wherever AI-generated drafts appear.
- [ ] Confirm no PII, pricing secrets, or internal model instructions leak into outputs.
- [ ] Sign off in the PR body or as a PR review comment.

## Version bump and commit

- [ ] Update the relevant `*_PROMPT_VERSION` constant in `services/api/app/rag/generation.py`.
- [ ] If the itemised draft changed, re-capture `canned_responses.json` via `python -m evals.run_evals --live --json-out ...` and commit the updated fixture.
- [ ] If the job-summary draft changed, re-capture `canned_responses_job_summary.json`.
- [ ] If the top-3 structural expectations changed, update `services/api/evals/fixtures/prompt_regression_set.json`.
- [ ] If keep-rate matching semantics changed, update `services/api/evals/fixtures/keep_rate_scenarios.json`.
- [ ] Ensure `ruff check .` and `ruff format --check .` pass.
- [ ] Ensure the full API test suite passes locally (Postgres required):
  ```bash
  docker compose up -d postgres
  python -m pytest tests -q
  ```

## Post-merge

- [ ] Monitor the next staging eval run for any regression against the previous prompt version.
- [ ] Update issue #79 with the new prompt version and eval pass rate.

## Owner-only gates (not delegated)

- [ ] Approval of any change that affects customer-facing price bands or disclaimers (product/founder owner).
- [ ] Live provider cost approval if the new prompt increases token usage or model tier (founder/finance owner).
- [ ] Legal/compliance review if the prompt change touches fair-use language, data retention, or terms of service.
