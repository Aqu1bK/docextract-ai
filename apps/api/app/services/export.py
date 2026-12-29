# docextract-ai/apps/api/app/services/export.py

"""Export service: turn an approved document into a deliverable file.

Only approved data leaves the platform: a document must carry
``status=approved`` before an export row is even minted, and the payload
is the VERDICT'S CERTIFIED POPULATION — the latest extraction job's
fields and tables, every review status included. The document-level
approval is the gate (approval eligibility already holds required and
low-confidence fields to a stricter standard), and the export must be a
projection of the same population the reviewer saw: field selection runs
through the same ``load_latest_job_fields`` selector the review read
path uses, so the two cannot drift. A per-status count in the metadata
makes the population's composition visible without withholding rows —
an export that silently ships a subset of the certified record is worse
than one that ships it honestly labelled.

An empty certified population (no extraction job, or a job that
extracted nothing) is a typed refusal, never a 200 with ``fields:
[]``: the Export row is minted first, so the refusal is also an
accountable FAILED record with an audit trail.

Writing the file uses the storage provider's direct upload method: the
service passes the in-memory bytes to the provider, which writes them to
the bucket using its authenticated backend client. The API server therefore
never needs a presigned URL for its own writes, and exports follow the
identical path, permissions, and audit surface as every other byte written
to the bucket.
"""

import csv
import datetime
import io
import json
from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import Document, Export, ExtractedField, ExtractedTable, User
from app.domain.enums import DocumentStatus, ExportFormat, ExportStatus, FieldReviewStatus
from app.errors import NotFoundException, ValidationException
from app.services.audit import write_audit_log
from app.services.review import load_latest_job_fields
from app.storage.base import StorageProvider

logger = structlog.get_logger(__name__)


def _exportable_value(field: ExtractedField) -> str:
    """Render one field's value for the flat CSV ``value`` column.

    CSV has one value column, so the typed columns collapse in documented
    order: text first, then the number, then the date; a field whose value
    lives in ``value_json`` renders as its JSON encoding. A rejected field
    ships too (the verdict certified the population) and its cleared value
    renders as the empty string.
    """
    if field.value_text is not None:
        return field.value_text
    if field.value_number is not None:
        return str(field.value_number)
    if field.value_date is not None:
        return field.value_date.isoformat()
    if field.value_json is not None:
        return json.dumps(field.value_json)
    return ""


def _field_record(field: ExtractedField) -> dict[str, Any]:
    """Project one field row into the JSON export's field record.

    ``id`` travels so a consumer can reconcile the export against the
    review read path row-for-row — the parity the two populations are
    required to keep.
    """
    return {
        "id": str(field.id),
        "field_key": field.field_key,
        "field_label": field.field_label,
        "value_text": field.value_text,
        "value_number": float(field.value_number) if field.value_number is not None else None,
        "value_date": field.value_date.isoformat() if field.value_date is not None else None,
        "value_json": field.value_json,
        "confidence": float(field.confidence),
        "source": field.source,
        "page_number": field.page_number,
        "evidence_span": field.evidence_span,
        "review_status": field.review_status.value,
        "original_value_text": field.original_value_text,
        "is_required": field.is_required,
    }


def _build_json_payload(
    document: Document, fields: list[ExtractedField], tables: list[ExtractedTable]
) -> dict[str, Any]:
    """Build the JSON export structure with provenance metadata.

    ``extraction_mode`` travels with the export because a JSON file opened
    six months later must be interpretable: mock-mode output is demo data,
    vision-mode output is production data, and misreading one for the
    other changes downstream decisions about trusting the numbers.
    """
    settings = get_settings()
    return {
        "document_id": str(document.id),
        "file_name": document.file_name,
        "extraction_mode": settings.EXTRACTION_MODE,
        "exported_at": datetime.datetime.now(tz=datetime.UTC).isoformat(),
        "fields": [_field_record(f) for f in fields],
        "tables": [
            {
                "table_index": t.table_index,
                "title": t.title,
                "page_number": t.page_number,
                "headers": t.headers_json,
                "rows": t.rows_json,
                "confidence": float(t.confidence),
                "source": t.source,
                "review_status": t.review_status.value,
            }
            for t in tables
        ],
        "metadata": {
            "organization_id": str(document.organization_id),
            "extraction_mode": settings.EXTRACTION_MODE,
            "pipeline_version": settings.PIPELINE_VERSION,
            "schema_version": settings.SCHEMA_VERSION,
            "row_count": len(fields),
            "table_count": len(tables),
            "field_status_counts": {
                status.value: sum(1 for f in fields if f.review_status == status)
                for status in FieldReviewStatus
            },
        },
    }


def _build_csv_payload(fields: list[ExtractedField]) -> str:
    """Build the CSV export: one header row plus one row per field.

    The four columns are the minimum a spreadsheet consumer needs to use
    the export: what the field is, what it says, how confident the machine
    was, and what the human decided about it.
    """
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["field_key", "value", "confidence", "review_status"])
    for field in fields:
        writer.writerow(
            [
                field.field_key,
                _exportable_value(field),
                str(field.confidence),
                field.review_status.value,
            ]
        )
    return buffer.getvalue()


def _upload_export_bytes(
    storage: StorageProvider, storage_path: str, data: bytes, content_type: str
) -> None:
    """Write export bytes to the bucket through the storage provider.

    Replaced the old httpx + presigned URL approach. The backend does not
    need a presigned URL to upload data it already holds in memory; it
    uses the provider's direct upload method instead.
    """
    storage.upload_bytes(storage_path, data, content_type)


def generate_export(
    db: Session,
    user: User,
    document_id: str,
    format: ExportFormat,
    storage: StorageProvider,
) -> Export:
    """Generate one export for an approved document and store it.

    The Export row is created PENDING before any work, so even a failure
    leaves an accountable record (status=FAILED, error_message) rather than
    an export that silently never existed. On success the row carries the
    storage path, row count, completion time, and the retention expiry the
    future sweeper will enforce.

    The payload's population comes from ``load_latest_job_fields`` — the
    same selector the review read path uses — so the export is exactly
    what the reviewer saw and approved, per review status included.

    Args:
        db: The request-scoped session (caller owns commit/rollback).
        user: The user requesting the export.
        document_id: The document to export.
        format: ``json`` or ``csv``.
        storage: The storage provider (writes via direct upload method).

    Returns:
        The completed Export row.

    Raises:
        NotFoundException: Document absent or outside the caller's org.
        ValidationException: Document is not approved, or the certified
            population is empty (no extraction job, or one that
            extracted no fields) — never a silent ``fields: []``.
    """
    document = db.execute(
        select(Document).where(
            Document.id == document_id,
            Document.organization_id == user.organization_id,
        )
    ).scalar_one_or_none()
    if document is None:
        raise NotFoundException(details={"document_id": str(document_id)})
    if document.status != DocumentStatus.APPROVED:
        raise ValidationException(details={"reason": "document_not_approved"})

    settings = get_settings()
    export = Export(
        organization_id=user.organization_id,
        document_id=document.id,
        requested_by=user.id,
        format=format,
        status=ExportStatus.PENDING,
        # Stamped here, not left to the column's server_default: PostgreSQL's
        # now() is the TRANSACTION start time, so every row one transaction
        # inserts shares one clock tick — two exports from one request scope
        # (or any future batch writer) would tie on created_at and the
        # register's "newest first" ORDER BY would be nondeterministic. The
        # Python clock advances per call, exactly like completed_at below.
        created_at=datetime.datetime.now(tz=datetime.UTC),
    )
    db.add(export)
    db.flush()

    try:
        document, latest_job, fields = load_latest_job_fields(db, user, str(document.id))
        if latest_job is None or not fields:
            raise ValidationException(
                details={
                    "reason": "export_empty",
                    "document_id": str(document.id),
                    "has_job": latest_job is not None,
                }
            )
        tables = list(
            db.execute(
                select(ExtractedTable)
                .where(ExtractedTable.job_id == latest_job.id)
                .order_by(ExtractedTable.table_index)
            ).scalars()
        )

        if format == ExportFormat.JSON:
            payload = _build_json_payload(document, fields, tables)
            data = json.dumps(payload, indent=2).encode("utf-8")
            storage_path = f"{document.organization_id}/exports/{export.id}.json"
            content_type = "application/json"
        else:
            data = _build_csv_payload(fields).encode("utf-8")
            storage_path = f"{document.organization_id}/exports/{export.id}.csv"
            content_type = "text/csv"

        _upload_export_bytes(storage, storage_path, data, content_type)

        export.status = ExportStatus.COMPLETED
        export.storage_path = storage_path
        export.row_count = len(fields)
        export.completed_at = datetime.datetime.now(tz=datetime.UTC)
        export.expires_at = datetime.datetime.now(tz=datetime.UTC) + datetime.timedelta(
            days=settings.RETENTION_DAYS
        )
        db.flush()

        write_audit_log(
            db,
            user,
            action="document.exported",
            entity_type="export",
            entity_id=str(export.id),
            metadata={
                "document_id": str(document.id),
                "format": format.value,
                "row_count": len(fields),
                "storage_path": storage_path,
            },
        )
    except Exception as exc:
        export.status = ExportStatus.FAILED
        export.error_message = str(exc)
        db.flush()
        write_audit_log(
            db,
            user,
            action="export.failed",
            entity_type="export",
            entity_id=str(export.id),
            metadata={
                "document_id": str(document.id),
                "format": format.value,
                "error": str(exc),
            },
        )
        raise

    logger.info(
        "export_completed",
        export_id=str(export.id),
        document_id=str(document.id),
        format=format.value,
        row_count=len(fields),
    )
    return export


def list_document_exports(db: Session, user: User, document_id: str) -> list[Export]:
    """Return a document's exports, newest first.

    Args:
        db: The request-scoped session.
        user: The authenticated reader.
        document_id: Path parameter document id.

    Returns:
        The exports for the document ordered by created_at descending, so
        the most recent export a client re-downloads is first in the list.

    Raises:
        NotFoundException: Document absent or outside the caller's org.
    """
    document = db.execute(
        select(Document).where(
            Document.id == document_id,
            Document.organization_id == user.organization_id,
        )
    ).scalar_one_or_none()
    if document is None:
        raise NotFoundException(details={"document_id": str(document_id)})

    return list(
        db.execute(
            select(Export)
            .where(Export.document_id == document.id)
            .order_by(Export.created_at.desc())
        ).scalars()
    )
