# Amendment 4 EICR staging-integration evidence

This directory holds the reproducible staging-integration evidence for issue #49
(AI-assisted BS 7671:2018+A4:2026 EICR drafts and C1/C2 remedial quotes).

## Files

- `collect_staging_evidence.py` — script that creates a synthetic Pro tenant on
  the staging API, exercises the full certificate intake → draft → remedial
  quote → review → issue → PDF path, and verifies cross-tenant isolation.
- `SUMMARY.md` — committed snapshot of the evidence run (requests/responses,
  timestamps, account used, assertions checked).
- `run/` — generated per-run artifacts (raw `responses.json` + `eicr-issued.pdf`).
  This directory is gitignored; regenerate it with the script.

## Run the evidence collection

```bash
python3 docs/evidence/issue-49-amendment4-staging/collect_staging_evidence.py
```

Optional environment variables:

- `STAGING_API_URL` — defaults to `https://api-staging-402432f9.up.railway.app`.

## Scope and limitations

- All data is synthetic; no real customer data is used.
- Tokens and passwords are redacted from committed artifacts.
- The script verifies the server-side PDF export (`GET /certificates/{id}/pdf`)
  that underpins the mobile share/export action. The native iOS share-sheet UI
  itself requires physical-device verification under CERTIFICATE-REVIEW-021/#464.
