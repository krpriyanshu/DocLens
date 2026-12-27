"""Document upload, listing, status and file download."""

from __future__ import annotations

import hashlib
import secrets
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlmodel import Session, func, select

from app.config import Settings, get_settings
from app.db import DocStatus, Document, EvidenceBlock, Visual, VisualStatus, get_session
from app.ingest.parse import PdfValidationError, check_signature, validate_pdf
from app.ingest.pipeline import ingest_document
from app.public import ExampleQuestion, example_questions

router = APIRouter(prefix="/api/documents", tags=["documents"])
READ_CHUNK = 1024 * 1024


class DocumentCreated(BaseModel):
    id: str
    status: str


class DocumentSummary(BaseModel):
    id: str
    title: str
    num_pages: int
    status: str
    is_demo: bool


class EvidenceCounts(BaseModel):
    text: int = 0
    table: int = 0
    chart: int = 0
    charts_pending: int = 0
    charts_skipped: int = 0
    charts_failed: int = 0


class DocumentStatus(BaseModel):
    id: str
    status: str
    progress: float
    error: str | None
    evidence: EvidenceCounts = EvidenceCounts()


def _title_from(filename: str) -> str:
    stem = Path(filename).stem.replace("_", " ").replace("-", " ").strip()
    return stem[:120] or "Untitled report"


async def _save_upload(file: UploadFile, dest: Path, max_bytes: int) -> str:
    """Stream to disk with a size cap; returns the SHA-256."""
    digest = hashlib.sha256()
    size = 0
    first = True
    with dest.open("wb") as out:
        while chunk := await file.read(READ_CHUNK):
            if first:
                check_signature(chunk[:8])
                first = False
            size += len(chunk)
            if size > max_bytes:
                raise PdfValidationError(f"The PDF is larger than {max_bytes // 1_000_000} MB.")
            digest.update(chunk)
            out.write(chunk)
    if first:
        raise PdfValidationError("The file is empty.")
    return digest.hexdigest()


@router.post("", response_model=DocumentCreated, status_code=201)
async def upload_document(
    file: UploadFile,
    background: BackgroundTasks,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> DocumentCreated:
    if settings.public_mode and not settings.public_uploads:
        raise HTTPException(403, "Uploads are disabled on the public demo.")
    settings.ensure_dirs()
    doc_id = "d" + secrets.token_hex(4)
    dest = settings.pdf_dir / f"{doc_id}.pdf"
    max_bytes = settings.max_upload_mb * 1_000_000
    try:
        sha = await _save_upload(file, dest, max_bytes)
        existing = session.exec(
            select(Document).where(Document.sha256 == sha, Document.status != DocStatus.FAILED)
        ).first()
        if existing:
            dest.unlink(missing_ok=True)
            return DocumentCreated(id=existing.id, status=existing.status)
        pages = validate_pdf(
            dest,
            max_bytes=max_bytes,
            max_pages=settings.max_pages,
            min_chars_per_page=settings.min_text_chars_per_page,
            min_text_page_ratio=settings.min_text_page_ratio,
        )
    except PdfValidationError as exc:
        dest.unlink(missing_ok=True)
        raise HTTPException(400, str(exc)) from exc

    doc = Document(
        id=doc_id,
        title=_title_from(file.filename or ""),
        filename=Path(file.filename or "upload.pdf").name,
        sha256=sha,
        num_pages=pages,
    )
    session.add(doc)
    session.commit()
    background.add_task(ingest_document, doc_id)
    return DocumentCreated(id=doc_id, status=doc.status)


@router.get("", response_model=list[DocumentSummary])
def list_documents(session: Session = Depends(get_session)) -> list[DocumentSummary]:
    docs = session.exec(select(Document).order_by(Document.created_at.desc())).all()  # type: ignore[attr-defined]
    return [
        DocumentSummary(id=d.id, title=d.title, num_pages=d.num_pages, status=d.status, is_demo=d.is_demo)
        for d in docs
    ]


def _get(session: Session, document_id: str) -> Document:
    doc = session.get(Document, document_id)
    if doc is None:
        raise HTTPException(404, "Document not found.")
    return doc


@router.get("/{document_id}", response_model=DocumentStatus)
def document_status(document_id: str, session: Session = Depends(get_session)) -> DocumentStatus:
    doc = _get(session, document_id)
    counts = EvidenceCounts()
    if doc.status == DocStatus.READY:
        by_type = session.exec(
            select(EvidenceBlock.type, func.count())
            .where(EvidenceBlock.document_id == doc.id)
            .group_by(EvidenceBlock.type)
        ).all()
        by_status = session.exec(
            select(Visual.status, func.count()).where(Visual.document_id == doc.id).group_by(Visual.status)
        ).all()
        for kind, n in by_type:
            setattr(counts, kind, n)
        status_counts = dict(by_status)
        counts.charts_pending = status_counts.get(VisualStatus.PENDING, 0)
        counts.charts_skipped = status_counts.get(VisualStatus.SKIPPED, 0)
        counts.charts_failed = status_counts.get(VisualStatus.FAILED, 0)
    return DocumentStatus(
        id=doc.id, status=doc.status, progress=doc.progress, error=doc.error, evidence=counts
    )


@router.get("/{document_id}/examples", response_model=list[ExampleQuestion])
def document_examples(
    document_id: str,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> list[ExampleQuestion]:
    """Example questions with saved answers (demo reports only)."""
    return example_questions(settings, _get(session, document_id).id)


@router.post("/{document_id}/reingest", response_model=DocumentCreated, status_code=202)
def reingest_document(
    document_id: str,
    background: BackgroundTasks,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> DocumentCreated:
    """Re-run ingestion (e.g. after a pipeline change). Cached vision calls replay for free."""
    if settings.public_mode:
        raise HTTPException(403, "Re-ingestion is disabled on the public demo.")
    doc = _get(session, document_id)
    if doc.status not in (DocStatus.READY, DocStatus.FAILED):
        raise HTTPException(409, f"The document is busy (status: {doc.status}).")
    doc.status, doc.progress, doc.error = DocStatus.QUEUED, 0.0, None
    session.add(doc)
    session.commit()
    background.add_task(ingest_document, doc.id)
    return DocumentCreated(id=doc.id, status=doc.status)


@router.get("/{document_id}/file")
def document_file(
    document_id: str,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    doc = _get(session, document_id)
    path = settings.pdf_dir / f"{doc.id}.pdf"
    if not path.exists():
        raise HTTPException(404, "PDF file is missing.")
    return FileResponse(path, media_type="application/pdf", filename=doc.filename)
