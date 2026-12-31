"""Fail-closed provenance guards: mock/demo/synthetic data cannot ingest.

CTO instruction 2026-12-31: the pipeline must not ingest mock seed data
(especially Screwfix product data), and the questionable AI-generated KB
stays quarantined until a certified real source replaces it.
"""

from __future__ import annotations

import hashlib
import json
from typing import TYPE_CHECKING

import pytest

if TYPE_CHECKING:
    from pathlib import Path

from data_pipeline.knowledge_loader import KnowledgeChunk, chunk_labour_norms, load_knowledge
from data_pipeline.loader import _upsert_cost_items, unified_product_to_cost_item
from data_pipeline.normalizer.unified_product import ProductNormalizer, Supplier, UnifiedProduct
from data_pipeline.pdf_knowledge import (
    KnowledgeManifest,
    ManifestDocument,
    chunk_manifest_documents,
)
from data_pipeline.provenance import (
    ProvenanceError,
    assert_cost_item_candidate_provenance,
    assert_knowledge_chunk_provenance,
    assert_not_production,
    assert_not_synthetic,
    assert_product_provenance,
)
from data_pipeline.scrapers.screwfix_scraper import ScrewfixScraper
from data_pipeline.scrapers.toolstation_scraper import ToolstationScraper


def _manifest_doc(**overrides: object) -> ManifestDocument:
    fields: dict[str, object] = {
        "document_id": "DOC-010",
        "title": "HSE A33 Asbestos-containing fuse boxes",
        "publisher": "HSE",
        "edition": "09/17",
        "jurisdiction": "UK",
        "source_url": "https://www.hse.gov.uk/pubns/guidance/a33.pdf",
        "source_file": "HSE_A33.pdf",
        "sha256": hashlib.sha256(b"real-pdf").hexdigest(),
        "licence": "Open Government Licence v3.0",
        "attribution": "Contains public sector information published by HSE.",
        "status": "available",
    }
    fields.update(overrides)
    return ManifestDocument(**fields)  # type: ignore[arg-type]


# --- Mock Screwfix / Toolstation product data -------------------------------


def test_screwfix_demo_products_tagged_and_rejected() -> None:
    demo = ScrewfixScraper(api_token="")._get_demo_data("https://www.screwfix.com/c/x", 10)
    assert demo and all(p.is_demo for p in demo)
    for product in demo:
        with pytest.raises(ProvenanceError, match="mock/demo/synthetic"):
            assert_product_provenance(product, context="screwfix product")
    # Even after normalisation the demo tag survives and is rejected.
    unified = ProductNormalizer().from_screwfix(demo[0])
    assert unified.is_demo is True
    with pytest.raises(ProvenanceError):
        assert_product_provenance(unified, context="normalized product")


def test_toolstation_demo_products_tagged_and_rejected() -> None:
    demo = ToolstationScraper(api_token="")._get_demo_data("query", 10)
    assert demo and all(p.is_demo for p in demo)
    with pytest.raises(ProvenanceError):
        assert_product_provenance(demo[0], context="toolstation product")
    unified = ProductNormalizer().from_toolstation(demo[0])
    assert unified.is_demo is True
    with pytest.raises(ProvenanceError):
        assert_product_provenance(unified, context="normalized product")


def test_toolstation_no_token_no_demo_unless_demo_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    from data_pipeline import config

    monkeypatch.setattr(config.settings, "pipeline_demo_mode", False)
    assert ToolstationScraper(api_token="").browse_category("/electrical/cable/cat1006") == []
    assert ToolstationScraper(api_token="").search_products("cable") == []
    assert ScrewfixScraper(api_token="").scrape_category("https://www.screwfix.com/c/x") == []


def test_product_without_provenance_rejected() -> None:
    product = UnifiedProduct(
        supplier=Supplier.SCREWFIX,
        supplier_product_id="123",
        sku="456",
        name="Socket",
        current_price=4.99,
        # no product_url: indistinguishable from invented seed data
    )
    with pytest.raises(ProvenanceError, match="without provenance"):
        assert_product_provenance(product)


def test_real_product_passes_and_candidate_gate() -> None:
    product = UnifiedProduct(
        supplier=Supplier.SCREWFIX,
        supplier_product_id="123",
        sku="456",
        name="British General 13A 2-Gang DP Switched Socket",
        brand="British General",
        current_price=4.99,
        product_url="https://www.screwfix.com/p/456",
    )
    assert_product_provenance(product)
    candidate = unified_product_to_cost_item(product)
    assert candidate is not None
    assert_cost_item_candidate_provenance(candidate)


def test_curated_seed_candidate_rejected() -> None:
    candidate = {
        "code": "ELEC-CU-10W-SPD",
        "source": "curated_seed",
        "extra_data": {"supplier": "Screwfix", "product_url": "https://www.screwfix.com/p/x"},
    }
    with pytest.raises(ProvenanceError, match=r"mock/demo/synthetic|only real"):
        assert_cost_item_candidate_provenance(candidate)


@pytest.mark.asyncio
async def test_upsert_rejects_mock_candidate_before_db() -> None:
    candidate = {
        "code": "DOM-screwfix-8947P",
        "source": "domestic_pipeline",
        "extra_data": {"supplier": "screwfix", "is_demo": True, "product_url": "https://x"},
    }
    with pytest.raises(ProvenanceError):
        await _upsert_cost_items(db=None, candidates=[candidate])  # type: ignore[arg-type]


# --- Synthetic records (training examples / job & price templates) ----------


@pytest.mark.parametrize(
    "record",
    [
        {"example_id": "SYNTHETIC-MARGIN-001", "is_synthetic": True},
        {"record_id": "DEMO-DELETE-001", "tenant_id": "SYNTHETIC-TENANT", "is_synthetic": "TRUE"},
        {"job_id": "DEMO-DELETE-JOB-001", "source_type": "synthetic_demo"},
        {"source": "curated_seed"},
        {"product_id": "SF_001", "sku": "8947P"},
    ],
)
def test_synthetic_records_rejected(record: dict[str, object]) -> None:
    with pytest.raises(ProvenanceError, match="mock/demo/synthetic"):
        assert_not_synthetic(record, context="template record")


# --- Knowledge manifest allowlist -------------------------------------------


def test_manifest_available_doc_missing_file_fails_closed(tmp_path: Path) -> None:
    manifest = KnowledgeManifest(documents=[_manifest_doc()])
    with pytest.raises(ProvenanceError, match="refusing partial ingestion"):
        chunk_manifest_documents(manifest, tmp_path)


def test_manifest_doc_without_provenance_fails_closed(tmp_path: Path) -> None:
    (tmp_path / "HSE_A33.pdf").write_bytes(b"real-pdf")
    for overrides in (
        {"licence": ""},
        {"attribution": ""},
        {"edition": "unknown — backfill on receipt"},
        {"sha256": ""},
        {"source_url": ""},
        {"publisher": ""},
    ):
        manifest = KnowledgeManifest(documents=[_manifest_doc(**overrides)])
        with pytest.raises(ProvenanceError, match="lacks provenance"):
            chunk_manifest_documents(manifest, tmp_path)


def test_manifest_sha_mismatch_fails_closed(tmp_path: Path) -> None:
    (tmp_path / "HSE_A33.pdf").write_bytes(b"tampered")
    manifest = KnowledgeManifest(documents=[_manifest_doc()])
    with pytest.raises(ProvenanceError, match="SHA-256 mismatch"):
        chunk_manifest_documents(manifest, tmp_path)


def test_mock_file_in_source_dir_rejected(tmp_path: Path) -> None:
    (tmp_path / "screwfix_demo_products.json").write_text("[]")
    manifest = KnowledgeManifest(documents=[_manifest_doc(status="missing")])
    with pytest.raises(ProvenanceError, match="mock/demo/synthetic file"):
        chunk_manifest_documents(manifest, tmp_path)


def test_non_manifest_file_never_ingested(tmp_path: Path) -> None:
    (tmp_path / "training_examples.jsonl").write_text("{}\n")
    manifest = KnowledgeManifest(documents=[_manifest_doc(status="missing")])
    chunks, warnings = chunk_manifest_documents(manifest, tmp_path)
    assert chunks == []
    assert any("not in manifest, not ingested" in w for w in warnings)


# --- Archived AI KB quarantine + labour norms provenance ---------------------


def test_unverified_chunk_rejected_by_default() -> None:
    chunk = KnowledgeChunk(
        text="Part P applies everywhere",
        source="uk_domestic_electrical_kb",
        verified=False,
    )
    with pytest.raises(ProvenanceError, match="unverified"):
        assert_knowledge_chunk_provenance(chunk)
    assert_knowledge_chunk_provenance(chunk, allow_unverified=True)


def test_verified_chunk_without_citation_provenance_rejected() -> None:
    chunk = KnowledgeChunk(text="x", source="somewhere", verified=True)
    with pytest.raises(ProvenanceError, match="lacks provenance"):
        assert_knowledge_chunk_provenance(chunk)


@pytest.mark.asyncio
async def test_include_archived_kb_refused_in_production(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from data_pipeline import knowledge_loader

    monkeypatch.setattr(knowledge_loader.settings, "environment", "production")
    with pytest.raises(ProvenanceError, match="in production"):
        await load_knowledge(dry_run=True, include_archived_kb=True)


def test_labour_norms_without_provenance_rejected(tmp_path: Path) -> None:
    path = tmp_path / "labour_norms.json"
    path.write_text(json.dumps({"norms": [{"task_key": "x", "title": "X"}]}))
    with pytest.raises(ProvenanceError, match="lacks provenance"):
        chunk_labour_norms(path, "labour_norms_uk")


def test_labour_norms_with_provenance_carry_citation(tmp_path: Path) -> None:
    path = tmp_path / "labour_norms.json"
    path.write_text(
        json.dumps(
            {
                "metadata": {
                    "title": "UK labour norms",
                    "publisher": "My Trade Portal",
                    "edition": "2026-12",
                    "licence": "Proprietary — commissioned",
                    "attribution": "My Trade Portal commissioned norms",
                },
                "norms": [
                    {
                        "task_key": "cu",
                        "title": "CU replacement",
                        "typical_hours": 6,
                        "min_hours": 4,
                        "max_hours": 10,
                    }
                ],
            }
        )
    )
    chunks = chunk_labour_norms(path, "labour_norms_uk")
    assert chunks[0].verified is True
    assert chunks[0].licence.startswith("Proprietary")
    assert_knowledge_chunk_provenance(chunks[0])


def test_assert_not_production() -> None:
    assert_not_production("development", what="seed")
    with pytest.raises(ProvenanceError, match="in production"):
        assert_not_production("production", what="seed")
