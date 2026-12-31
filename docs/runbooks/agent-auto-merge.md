# Agent auto-merge runbook

## Purpose

This runbook covers the label-gated auto-merge automation for pull requests
opened by the Kimi issue runner (`kimi-runner.yml`). It removes the CTO as a
manual merge bottleneck while keeping mandatory human approval and CI gating.

## Workflows involved

- `.github/workflows/kimi-runner.yml` — runs a Kimi assignment on an isolated
  branch and opens a **draft** pull request.
- `.github/workflows/agent-auto-merge.yml` — evaluates approved PRs and squash
  merges them when all guardrails are satisfied.

## Required repository settings and secrets

| Setting / secret | Purpose | Owner action |
|---|---|---|
| `ACTIONS_PAT` | Fine-grained PAT used by both workflows for checkout, PR creation/commenting, and merge. Needs **Contents** read/write, **Checks** read, and **Pull requests** read/write. | CTO creates/rotates in GitHub Actions secrets. |
| "Allow GitHub Actions to create and approve pull requests" repository setting | Lets `kimi-runner.yml` open PRs with `ACTIONS_PAT`. | CTO enables in repo settings. |
| Branch protection required checks | Auto-merge waits for these to be green. | Tech Lead / CTO maintains in branch rules. |
| Labels `techlead-approved` and `cto-approved` | Human approval signals. | Maintainers apply manually after review. |

Never commit token values. Refer to the secret by name only.

## Merge rules

The `agent-auto-merge.yml` workflow evaluates a PR when any of these events
occur:

- a label is added or removed
- the PR is opened, synchronized, edited, or marked ready for review
- a required check suite or check run completes for an open PR

If a completion payload does not include the associated PR, the `evaluate` job
is skipped. When the payload does include a PR but the number is missing, the
workflow looks up the open PR from the head branch or commit SHA before
evaluating merge guardrails.

A PR is squash merged and its branch deleted **only** when **all** of the
following are true:

1. The PR is open and **not a draft**.
2. The PR has the `techlead-approved` label.
3. The head commit has at least one required check, and **all** required checks
   are green (`SUCCESS` for status contexts; `COMPLETED` + `SUCCESS` for check
   runs).
4. If the PR changes any high-risk path, it also has the `cto-approved` label.

## High-risk paths

The following paths require the `cto-approved` label in addition to
`techlead-approved`:

| Path / pattern | Reason |
|---|---|
| `.github/workflows/*` | Workflow changes affect CI/CD and security boundaries. |
| `.github/kimi/*` | Runner configuration and prompt changes affect agent behavior. |
| `services/api/app/legal.py` | Legal/compliance logic. |
| `services/api/app/routers/payments.py` | Payment API surface. |
| `services/api/app/payment_margin.py` | Live payment margin and BNPL enablement gates. |
| `docs/payments-model.md` | Authoritative payment flow and live-provider documentation. |

To add a new high-risk path, update the `high_risk_patterns` array in
`.github/workflows/agent-auto-merge.yml` and this table in the same PR.

## Operating procedures

### Normal flow

1. A maintainer applies `agent:ready` to an issue or an owner comments to
dispatch the runner.
2. `kimi-runner.yml` creates a draft PR from a `kimi/issue-*` branch.
3. Tech Lead reviews the diff, waits for required checks, and applies
   `techlead-approved`.
4. If the PR is still draft, the author or a maintainer marks it ready for
   review.
5. `agent-auto-merge.yml` merges once all guardrails pass.

### Withholding or revoking approval

Removing `techlead-approved` (or `cto-approved` for high-risk PRs) stops the
workflow from merging on subsequent events.

### Manual override

If auto-merge cannot be used (e.g. an incident requires an immediate merge),
a maintainer with admin access can merge manually through the GitHub UI. Do not
weaken the workflow to bypass checks.

## Troubleshooting

| Symptom | Likely cause | Action |
|---|---|---|
| PR is not merging after label | PR is still draft | Mark the PR ready for review. |
| PR is not merging after checks | Required checks are not all green, or no required checks are configured | Inspect the failing check or update branch protection. |
| High-risk PR not merging | Missing `cto-approved` label | CTO reviews and applies the label. |
| Workflow run shows "No PR number resolved" | Event was for a push/check without an associated PR | Expected; no action needed. |
| Merge fails with a permissions error | `ACTIONS_PAT` is missing, expired, or lacks scopes | CTO rotates the PAT and confirms repository settings. |

## Audit and safety notes

- Auto-merge activity appears in the PR timeline and in workflow run logs.
- Required checks are read from GitHub branch protection via the GraphQL API;
  the workflow does not maintain a separate allow-list of check names.
- The workflow uses `gh pr merge --squash --delete-branch` and never uses
  admin bypass.
