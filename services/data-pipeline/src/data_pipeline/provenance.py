"""Fail-closed provenance guards for every ingestion path (CTO, 2026-12-31).

Mock, demo, synthetic or seed data must never reach Qdrant, the cost
catalogue, quoting/pricing or any customer-facing output. Ingestion is
allowlist-by-construction:

- Knowledge documents ingest only from the manifest, and only with full
  provenance (real publisher, edition, jurisdiction, source URL, licence,
  attribution, SHA-256). Missing provenance is a hard error, not a skip.
- Product records ingest only from a real supplier scrape/import with a
  supplier, SKU/product id and product URL. Demo/mock records (tagged
  ``is_demo``/``is_synthetic`` or matching known demo markers) are rejected
  with a clear error wherever they are offered.
- Generic records (training examples, job/price templates) carrying
  synthetic/demo markers are rejected: eval fixtures are not knowledge.

Seed scripts additionally refuse to run against production (see callers).
"""

from __future__ import annotations

import re
from typing import Any

# Sources that are seed/mock by definition; never customer-facing.
DENIED_SOURCES = {
    "curated_seed",
    "demo",
    "demo_seed",
    "mock",
    "mock_seed",
    "seed",
    "seed_demo_estate",
    "synthetic",
    "synthetic_demo",
}

# Known hard-coded demo product ids from the scraper demo fallbacks.
KNOWN_DEMO_PRODUCT_IDS = {f"SF_{i:03d}" for i in range(1, 9)}

_SYNTHETIC_FLAG_KEYS = ("is_synthetic", "is_demo", "is_mock", "synthetic", "demo", "mock")
_SYNTHETIC_ID_RE = re.compile(r"^(DEMO[-_]|SYNTHETIC[-_])", re.IGNORECASE)
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class ProvenanceError(ValueError):
    """Raised when data offered for ingestion lacks real provenance."""


def _truthy(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in {"true", "yes", "1"}
    return bool(value)


def _get(record: Any, key: str) -> Any:
    if isinstance(record, dict):
        return record.get(key)
    return getattr(record, key, None)


def synthetic_markers(record: Any) -> list[str]:
    """Return the synthetic/demo/mock markers present on a record, if any."""
    markers: list[str] = []
    for key in _SYNTHETIC_FLAG_KEYS:
        if _truthy(_get(record, key)):
            markers.append(f"{key}=true")
    for key in ("source", "source_type", "licence_class", "license_class"):
        value = str(_get(record, key) or "").strip().lower()
        if value in DENIED_SOURCES:
            markers.append(f"{key}={value}")
    for key in ("record_id", "job_id", "example_id", "tenant_id", "product_id", "sku", "code"):
        value = str(_get(record, key) or "").strip()
        if value and _SYNTHETIC_ID_RE.match(value):
            markers.append(f"{key}={value}")
        if key == "product_id" and value in KNOWN_DEMO_PRODUCT_IDS:
            markers.append(f"known demo product_id={value}")
    tenant = str(_get(record, "tenant_id") or "").strip().upper()
    if tenant == "SYNTHETIC-TENANT":
        markers.append("tenant_id=SYNTHETIC-TENANT")
    return markers


def assert_not_synthetic(record: Any, *, context: str) -> None:
    """Reject a mock/demo/synthetic record offered for ingestion."""
    markers = synthetic_markers(record)
    if markers:
        raise ProvenanceError(
            f"Refusing to ingest mock/demo/synthetic data ({context}): "
            + ", ".join(markers)
            + ". Only real, licensed sources may be ingested."
        )


def assert_manifest_document_provenance(doc: Any) -> None:
    """Require full real-source provenance before a manifest doc ingests.

    ``doc`` is a ManifestDocument (or dict with the same fields). Documents
    still marked ``missing`` are handled by the caller (skip with warning);
    anything marked available must prove provenance or ingestion fails.
    """
    assert_not_synthetic(doc, context=f"manifest document {_get(doc, 'document_id')}")
    missing = [
        field
        for field in (
            "document_id",
            "title",
            "publisher",
            "edition",
            "jurisdiction",
            "source_url",
            "source_file",
            "licence",
            "attribution",
        )
        if not str(_get(doc, field) or "").strip()
    ]
    edition = str(_get(doc, "edition") or "").strip().lower()
    if edition.startswith("unknown"):
        missing.append("edition (still 'unknown')")
    sha = str(_get(doc, "sha256") or "").strip().lower()
    if not _SHA256_RE.match(sha):
        missing.append("sha256 (64-hex digest required)")
    if missing:
        raise ProvenanceError(
            f"Manifest document {_get(doc, 'document_id')} lacks provenance: "
            + ", ".join(sorted(set(missing)))
            + ". Refusing to ingest without a real licensed source."
        )


def assert_knowledge_chunk_provenance(chunk: Any, *, allow_unverified: bool = False) -> None:
    """Require citation provenance on verified chunks; quarantine the rest."""
    assert_not_synthetic(chunk, context=f"knowledge chunk source={_get(chunk, 'source')}")
    if not _truthy(_get(chunk, "verified")):
        if not allow_unverified:
            raise ProvenanceError(
                "Refusing to ingest unverified knowledge chunk "
                f"(source={_get(chunk, 'source')!r}); the archived AI-generated "
                "KB stays quarantined unless explicitly allowed outside production."
            )
        return
    missing = [
        field
        for field in ("document_id", "title", "publisher", "edition", "licence", "attribution")
        if not str(_get(chunk, field) or "").strip()
    ]
    if missing:
        raise ProvenanceError(
            f"Verified knowledge chunk (source={_get(chunk, 'source')!r}) lacks "
            f"provenance: {', '.join(missing)}. Refusing to ingest."
        )


def assert_product_provenance(product: Any, *, context: str = "product") -> None:
    """Require a real supplier record before a product reaches the catalogue.

    Applies to raw scraper records and UnifiedProduct alike. Demo fallback
    records are tagged ``is_demo`` and rejected here even if demo mode was
    enabled; a record with no supplier identity or product URL has no
    provenance and is rejected rather than silently priced from.
    """
    assert_not_synthetic(product, context=context)
    supplier = _get(product, "supplier") or _get(product, "source")
    supplier_value = str(getattr(supplier, "value", supplier) or "").strip().lower()
    identifier = (
        _get(product, "sku") or _get(product, "supplier_product_id") or _get(product, "product_id")
    )
    product_url = str(_get(product, "product_url") or "").strip()
    missing = []
    if not supplier_value or supplier_value == "unknown":
        missing.append("supplier")
    if not str(identifier or "").strip():
        missing.append("sku/product_id")
    if not product_url.startswith(("http://", "https://")):
        missing.append("product_url")
    if missing:
        raise ProvenanceError(
            f"Refusing to ingest {context} without provenance "
            f"(missing: {', '.join(missing)}; name={_get(product, 'name')!r}). "
            "Mock/seed catalogue rows must not reach quoting or pricing."
        )


def assert_cost_item_candidate_provenance(candidate: dict[str, Any]) -> None:
    """Last gate before a cost-item candidate is upserted/indexed."""
    assert_not_synthetic(candidate, context=f"cost item {candidate.get('code')}")
    if candidate.get("source") != "domestic_pipeline":
        raise ProvenanceError(
            f"Refusing cost item {candidate.get('code')!r} from source "
            f"{candidate.get('source')!r}: only real supplier pipeline rows "
            "('domestic_pipeline') may enter the catalogue."
        )
    extra = candidate.get("extra_data") or {}
    assert_not_synthetic(extra, context=f"cost item {candidate.get('code')} extra_data")
    if not str(extra.get("product_url") or "").startswith(("http://", "https://")):
        raise ProvenanceError(
            f"Refusing cost item {candidate.get('code')!r} without a supplier "
            "product_url provenance link."
        )


def assert_not_production(environment: str, *, what: str) -> None:
    """Seed/demo tooling is default-off in production: hard refusal."""
    if str(environment or "").strip().lower() == "production":
        raise ProvenanceError(
            f"Refusing to run {what} in production. Seed/demo data must never "
            "reach production Qdrant, catalogue, quoting or pricing."
        )
