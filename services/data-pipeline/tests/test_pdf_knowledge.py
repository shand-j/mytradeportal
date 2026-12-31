"""Tests for manifest-driven OGL PDF ingestion (no real PDFs needed)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from data_pipeline.pdf_knowledge import (
    ManifestDocument,
    chunk_document,
    chunk_manifest_documents,
    citation_label,
    load_manifest,
    verify_sha256,
)

DOC = ManifestDocument(
    document_id="DOC-010",
    title="HSE A33 Asbestos-containing fuse boxes",
    publisher="HSE",
    edition="09/17",
    jurisdiction="UK",
    source_url="https://www.hse.gov.uk/pubns/guidance/a33.pdf",
    source_file="HSE_A33.pdf",
    sha256="0" * 64,
    licence="Open Government Licence v3.0",
    attribution="Contains public sector information published by HSE.",
    doc_type="safety",
)


def test_chunk_document_carries_citation_payload() -> None:
    pages = [
        "Removing the fuse box\n"
        + "Isolate and lock off the supply before starting work. " * 10
        + "\n© Crown copyright\nPage 1 of 3"
    ]
    chunks = chunk_document(DOC, pages)
    assert chunks
    chunk = chunks[0]
    assert chunk.document_id == "DOC-010"
    assert chunk.edition == "09/17"
    assert chunk.page == 1
    assert chunk.verified is True
    assert "Crown copyright" not in chunk.text
    # Deterministic IDs: re-ingest overwrites, never duplicates.
    assert chunk_document(DOC, pages)[0].id == chunk.id


def test_missing_documents_skipped_with_warning(tmp_path: Path) -> None:
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "version": 1,
                "documents": [
                    {**DOC.model_dump(), "document_id": "DOC-001", "status": "missing"},
                ],
            }
        )
    )
    chunks, warnings = chunk_manifest_documents(load_manifest(manifest_path), tmp_path)
    assert chunks == []
    assert any("missing" in w for w in warnings)


def test_sha256_verification(tmp_path: Path) -> None:
    f = tmp_path / "doc.pdf"
    f.write_bytes(b"pdf-bytes")
    assert verify_sha256(f, hashlib.sha256(b"pdf-bytes").hexdigest())
    assert not verify_sha256(f, "0" * 64)
    assert not verify_sha256(f, "")  # fail closed: no digest, no pass


def test_citation_label() -> None:
    label = citation_label({"title": "HSE GS38", "edition": "4th edition 2015", "page": 3})
    assert label == "HSE GS38 (4th edition 2015), p.3"


def test_repo_manifest_shape() -> None:
    manifest = load_manifest(
        Path(__file__).resolve().parents[1]
        / "src"
        / "data_pipeline"
        / "data"
        / "knowledge_manifest.json"
    )
    assert len(manifest.documents) == 12
    missing = {d.document_id for d in manifest.documents if d.status == "missing"}
    assert missing == {"DOC-001", "DOC-002"}  # HSR25 / HSG85 awaited
    assert all(d.licence.startswith("Open Government Licence") for d in manifest.documents)
    assert all(d.sha256 for d in manifest.documents)
