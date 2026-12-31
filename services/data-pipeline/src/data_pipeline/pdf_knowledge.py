"""Manifest-driven ingestion of licensed (OGL) PDF guidance into Qdrant.

Source PDFs are NOT committed to the public repo. The manifest
(``services/data-pipeline/src/data_pipeline/data/knowledge_manifest.json``) records title,
publisher, edition, jurisdiction, licence, attribution and SHA-256 for each
document; the operator supplies the files at seed time from a directory
(object storage download / Railway volume / local pack). Documents marked
``missing`` in the manifest (e.g. HSR25/HSG85, not yet uploaded) are skipped
with a warning, so they can be added later by dropping the file in and
flipping the manifest status — no code change.

Chunks carry citation payload (document_id, title, edition, page, section,
jurisdiction, licence, attribution) so retrieval can surface attribution,
which OGL v3.0 requires. Chunk IDs are deterministic UUID5s derived from
document_id + page + section + index, making re-ingest idempotent.
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

from data_pipeline.knowledge_loader import (
    KnowledgeChunk,
    _chunk_id,
    _infer_job_types,
    _infer_rule_tier,
)
from data_pipeline.provenance import ProvenanceError, assert_manifest_document_provenance

DEFAULT_MANIFEST = Path("services/data-pipeline/src/data_pipeline/data/knowledge_manifest.json")
MAX_CHUNK_CHARS = 2400  # ~600 tokens
MIN_CHUNK_CHARS = 120


class ManifestDocument(BaseModel):
    document_id: str
    title: str
    publisher: str
    edition: str = ""
    jurisdiction: str = "UK"
    source_url: str = ""
    source_file: str
    sha256: str = ""
    licence: str = "Open Government Licence v3.0"
    attribution: str = ""
    doc_type: str = "safety"
    status: str = "available"  # available | missing
    next_review: str = ""


class KnowledgeManifest(BaseModel):
    version: int = 1
    collection_version: str = "quoting_knowledge_v2"
    documents: list[ManifestDocument] = Field(default_factory=list)


def load_manifest(path: Path = DEFAULT_MANIFEST) -> KnowledgeManifest:
    return KnowledgeManifest.model_validate(json.loads(path.read_text(encoding="utf-8")))


def verify_sha256(path: Path, expected: str) -> bool:
    # Fail closed: no recorded digest means no provenance, never a pass.
    if not expected:
        return False
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    return digest == expected.lower()


def extract_pdf_pages(path: Path) -> list[str]:
    """Extract text per page. pypdf is an ingestion-time dependency."""
    try:
        from pypdf import PdfReader
    except ImportError as exc:  # pragma: no cover - operator environment
        raise RuntimeError(
            "pypdf is required for PDF ingestion: pip install 'data-pipeline[ingest]'"
        ) from exc
    reader = PdfReader(str(path))
    return [(page.extract_text() or "") for page in reader.pages]


_HEADING_RE = re.compile(r"^(\d+(?:\.\d+)*\s+[A-Z][^\n]{2,80}|[A-Z][A-Za-z ,/&()'-]{2,80})$")
_BOILERPLATE_RE = re.compile(
    r"(© Crown copyright.*|Contains public sector information.*|"
    r"This publication is licensed under the terms of the Open Government Licence.*|"
    r"www\.hse\.gov\.uk.*|Page \d+ of \d+)",
    re.IGNORECASE,
)


def _clean_page(text: str) -> list[str]:
    lines = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or _BOILERPLATE_RE.fullmatch(line):
            continue
        lines.append(line)
    return lines


def chunk_document(doc: ManifestDocument, pages: list[str]) -> list[KnowledgeChunk]:
    """Chunk one document by headed section within page, capped by size."""
    chunks: list[KnowledgeChunk] = []
    for page_no, page_text in enumerate(pages, start=1):
        section = doc.title
        buf: list[str] = []

        def flush(section_name: str, lines: list[str], page: int = page_no) -> None:
            body = "\n".join(lines).strip()
            if len(body) < MIN_CHUNK_CHARS:
                return
            # Split oversize sections on paragraph-ish boundaries.
            parts = [body[i : i + MAX_CHUNK_CHARS] for i in range(0, len(body), MAX_CHUNK_CHARS)]
            for idx, part in enumerate(parts):
                section_path = [doc.title, section_name]
                text = f"# {doc.title} ({doc.edition}) — {section_name} (p.{page})\n\n{part}"
                chunks.append(
                    KnowledgeChunk(
                        id=_chunk_id(doc.document_id, [*section_path, f"p{page}"], idx),
                        text=text,
                        source=doc.document_id,
                        section_path=section_path,
                        rule_tier=_infer_rule_tier(text, section_path),
                        job_types=_infer_job_types(text, section_path),
                        doc_type=doc.doc_type,
                        document_id=doc.document_id,
                        title=doc.title,
                        publisher=doc.publisher,
                        edition=doc.edition,
                        jurisdiction=doc.jurisdiction,
                        licence=doc.licence,
                        attribution=doc.attribution,
                        source_url=doc.source_url,
                        page=page,
                        verified=True,
                    )
                )

        for line in _clean_page(page_text):
            if _HEADING_RE.match(line) and len(line) < 90 and buf:
                flush(section, buf)
                section, buf = line, []
            elif _HEADING_RE.match(line) and len(line) < 90 and not buf:
                section = line
            else:
                buf.append(line)
                if sum(len(x) for x in buf) >= MAX_CHUNK_CHARS:
                    flush(section, buf)
                    buf = []
        flush(section, buf)
    return chunks


def chunk_manifest_documents(
    manifest: KnowledgeManifest,
    source_dir: Path,
    *,
    strict_sha: bool = True,
) -> tuple[list[KnowledgeChunk], list[str]]:
    """Chunk all available manifest documents found in ``source_dir``.

    Allowlist by construction: only files named in the manifest are read.
    Documents marked ``missing`` are skipped with a warning (awaited real
    source). Everything else fails closed with ProvenanceError: incomplete
    provenance, an available document whose file is absent, a SHA-256
    mismatch, or mock/demo/synthetic files offered in the source directory.
    Non-manifest files are never ingested (warned, ignored).
    """
    chunks: list[KnowledgeChunk] = []
    warnings: list[str] = []
    manifest_files = {doc.source_file for doc in manifest.documents}
    if source_dir.exists():
        for extra in sorted(source_dir.iterdir()):
            if extra.is_file() and extra.name not in manifest_files:
                lowered = extra.name.lower()
                if any(marker in lowered for marker in ("demo", "mock", "synthetic")):
                    raise ProvenanceError(
                        f"Refusing ingestion: mock/demo/synthetic file {extra.name!r} "
                        f"offered in {source_dir}. Only manifest-listed licensed "
                        "documents may be ingested."
                    )
                warnings.append(f"{extra.name}: not in manifest, not ingested")
    for doc in manifest.documents:
        if doc.status == "missing":
            warnings.append(f"{doc.document_id} {doc.title}: marked missing, skipped")
            continue
        if doc.status != "available":
            raise ProvenanceError(
                f"Manifest document {doc.document_id} has unknown status "
                f"{doc.status!r}; refusing to ingest."
            )
        assert_manifest_document_provenance(doc)
        path = source_dir / doc.source_file
        if not path.exists():
            raise ProvenanceError(
                f"{doc.document_id}: manifest marks {doc.source_file} available "
                f"but it is not in {source_dir}; refusing partial ingestion."
            )
        if strict_sha and not verify_sha256(path, doc.sha256):
            raise ProvenanceError(
                f"{doc.document_id}: SHA-256 mismatch for {doc.source_file}; "
                "the file is not the licensed source recorded in the manifest. "
                "Refusing to ingest."
            )
        doc_chunks = chunk_document(doc, extract_pdf_pages(path))
        if not doc_chunks:
            warnings.append(f"{doc.document_id}: no extractable text chunks")
        chunks.extend(doc_chunks)
    return chunks, warnings


def citation_label(payload: dict[str, Any]) -> str:
    """Human citation for a retrieved chunk payload, e.g. for prompt/UI."""
    title = payload.get("title") or payload.get("source") or "knowledge base"
    edition = payload.get("edition")
    page = payload.get("page")
    label = str(title)
    if edition:
        label += f" ({edition})"
    if page:
        label += f", p.{page}"
    return label
