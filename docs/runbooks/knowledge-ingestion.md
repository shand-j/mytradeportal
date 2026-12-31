# Knowledge ingestion (licensed OGL guidance)

Manifest: `services/data-pipeline/src/data_pipeline/data/knowledge_manifest.json`
(title, publisher, edition, jurisdiction, licence, attribution, SHA-256 per document).

Source PDFs are **not committed** to this public repo. Supply them at seed
time from the operator pack / object storage / Railway volume:

```bash
pip install 'services/data-pipeline[ingest]'   # pypdf
python scripts/seed_knowledge.py --dry-run --pdf-source-dir /path/to/pdfs
python scripts/seed_knowledge.py --pdf-source-dir /path/to/pdfs
```

- Documents marked `missing` in the manifest (DOC-001 HSR25, DOC-002 HSG85
  at time of writing) are skipped with a warning; drop the file in and flip
  status to `available` to ingest — no code change.
- SHA-256 is verified before extraction; mismatch skips the document.
- Chunk IDs are deterministic, so re-ingest is idempotent.
- The unverified AI-generated archived KB is quarantined: excluded by
  default, `--include-archived-kb` restores it tagged `verified=false`.
- Chunks carry citation payload (title/edition/page/licence/attribution);
  quote and EICR drafting render citations. OGL v3.0 attribution must stay
  attached wherever citations surface.

## Production verification (owner)

Knowledge retrieval silently returns [] if the embedding key or seed is
missing, so verify in Railway before relying on it:

1. `EMBEDDING_API_KEY` (or `OPENAI_API_KEY`) set on API + data-pipeline.
2. Qdrant `quoting_knowledge` collection exists with point count > 0
   (expect ~286 chunks from the 10 OGL PDFs plus labour norms).
3. `QDRANT_KNOWLEDGE_COLLECTION_NAME` matches the seeded collection.

## No mock/synthetic ingestion (CTO 2026-12-31)

Fail-closed provenance guards (`data_pipeline/provenance.py`) cover every
ingestion path; mock data is a hard error, never a silent skip:

- Knowledge: manifest allowlist only. An `available` document must carry
  publisher, edition, jurisdiction, source URL, licence, attribution and
  SHA-256, and the file must match the digest. Non-manifest files are
  never ingested; mock/demo/synthetic files in the source directory abort
  the run. Synthetic training examples and job/price template rows
  (`DEMO-DELETE-*`, `SYNTHETIC-TENANT`, `is_synthetic`) are eval fixtures,
  not knowledge, and are rejected wherever offered.
- Products: Screwfix/Toolstation demo fallback records are tagged
  `is_demo` and rejected by the loader, the cost-item upsert and the
  Qdrant indexer. `PIPELINE_DEMO_MODE` refuses to run the product
  pipeline at all. Only `domestic_pipeline` rows with a supplier product
  URL enter the catalogue; retrieval (vector and lexical) returns only
  those rows, so `curated_seed` plausible prices can never ground a quote.
- Seed scripts (`seed_cost_items`, demo estate, `--include-archived-kb`)
  refuse to run in production.

## Archived AI-generated KB: quarantine and removal gate

The archived KB (`docs/archived/UK_Domestic_Electrical_Quoting_Knowledge_Base.md`,
extracted tables, job-capture model) is unverified AI-generated prose with
suspect regulatory claims. It is **quarantined, not yet deleted**:

- Excluded from seeding by default; `--include-archived-kb` restores it
  tagged `verified=false`, outside production only.
- Retrieval filters `verified=true`, so legacy unverified points still in
  a collection cannot ground customer-facing output.

Remove it only when **all** criteria hold (explicit migration PR, not
before — there is no certified replacement live yet):

1. Certified sources ingested: manifest OGL set (incl. HSR25/HSG85 once
   available) seeded to production Qdrant with citations, point count and
   spot-checked retrievals recorded.
2. Knowledge evals pass against the certified collection (margin,
   jurisdiction/Part P, asbestos routing, notification cases — see
   `knowledge_cases` in the ONS/evals PR), with no case depending on
   archived-KB chunks.
3. Coverage check: no quote/EICR/triage journey regresses with archived
   sources absent (retrieval already excludes them, so this is evidence,
   not a behaviour change).
4. Then, in one migration: delete archived KB files from the repo, delete
   `verified=false`/archived-source points from Qdrant, remove
   `--include-archived-kb`, and record the deletion in the PR + #528.
