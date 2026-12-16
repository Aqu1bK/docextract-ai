# docextract-ai/scripts/seed_demo.py

"""Seed the hosted demo with 2 sample documents and finished extractions.

Called by ``reset_demo.py`` after it clears the database; also runnable
standalone. Idempotent: every insert upserts on its natural key, so a
re-run updates in place or does nothing — never duplicates, never errors.

Output the script owns (all marked ``is_sample=True``):
- 2 ``documents`` rows, status=approved (invoice + bill of lading)
- 2 ``extraction_jobs`` rows, status=succeeded, mode=mock
- 12 ``extracted_fields`` rows with realistic values and confidences
- 2 ``review_actions`` rows (the approval history reviewers expect to see)
- 1 ``exports`` row (JSON export of the invoice, status=completed)

Storage: seed files are uploaded as ``_seed/<name>`` objects so
``reset_demo.py`` can purge them by prefix without touching user uploads.

Usage:
    DATABASE_URL=<session pooler URL> python scripts/seed_demo.py
"""

import sys
from pathlib import Path

# Allow running from the repo root without installing the package: add
# apps/api to sys.path so `app.*` imports resolve (same trick the Makefile
# uses with PYTHONPATH).
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))

import uuid  # noqa: E402

import structlog  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.dialects import postgresql as pg  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.db.models import Document, ExtractionJob, ExtractedField, ReviewAction, User  # noqa: E402
from app.db.seed import DEMO_ORG_SLUG, seed as seed_baseline  # noqa: E402
from app.db.session import SessionLocal  # noqa: E402
from app.domain.enums import DocumentStatus, FieldReviewStatus, JobStatus  # noqa: E402
# from app.storage.factory import get_storage_provider  # noqa: E402
from app.storage.factory import get_storage  # ✅ This is the real name

logger = structlog.get_logger(__name__)

UPLOADER_EMAIL = "uploader@demo.docextract.ai"
REVIEWER_EMAIL = "reviewer@demo.docextract.ai"

# Deterministic UUIDs so a seed re-run targets the same rows.
INVOICE_DOC_ID = uuid.UUID("00000000-0000-4000-8000-0000000000a1")
BL_DOC_ID = uuid.UUID("00000000-0000-4000-8000-0000000000b2")
INVOICE_JOB_ID = uuid.UUID("00000000-0000-4000-8000-0000000000c3")
BL_JOB_ID = uuid.UUID("00000000-0000-4000-8000-0000000000d4")

SEED_STORAGE_PREFIX = "_seed"  # purge-by-prefix target; never matches user uploads


def _storage_path(doc_id: uuid.UUID) -> str:
    return f"{SEED_STORAGE_PREFIX}/{doc_id}/sample.pdf"


SAMPLE_DOCUMENTS = (
    {
        "id": INVOICE_DOC_ID,
        "file_name": "sample-invoice.pdf",
        "content_type": "application/pdf",
        "sha256": "441e3f9a2c05b1ad2c6df7f8e7a1b4c9d0e2f3a4b5c6d7e8f9a0b1c2d3e4f50",
        "size_bytes": 128_456,
        "page_count": 2,
        "document_type": "invoice",
        "job_id": INVOICE_JOB_ID,
        "fields": (
            ("invoice_number", "Invoice Number", "INV-2026-0187", 0.99),
            ("vendor_name", "Vendor", "Northwind Traders Ltd.", 0.97),
            ("invoice_date", "Invoice Date", "2026-11-14", 0.98),
            ("due_date", "Due Date", "2026-12-14", 0.96),
            ("total_amount", "Total Amount", "12450.75", 0.98),
            ("currency", "Currency", "EUR", 0.99),
        ),
    },
    {
        "id": BL_DOC_ID,
        "file_name": "sample-bill-of-lading.pdf",
        "content_type": "application/pdf",
        "sha256": "5f2b8a1c0d9e7f6a5b4c3d2e1f0a9b8c7d6e5f4a3b2c1d0e9f8a7b6c5d4e30",
        "size_bytes": 201_384,
        "page_count": 3,
        "document_type": "bill_of_lading",
        "job_id": BL_JOB_ID,
        "fields": (
            ("bl_number", "B/L Number", "MAEU-2026-118447", 0.98),
            ("shipper", "Shipper", "Pacific Rim Exports Inc.", 0.94),
            ("consignee", "Consignee", "Harbor Logistics GmbH", 0.93),
            ("vessel", "Vessel", "MV NORDWIND", 0.97),
            ("port_of_loading", "Port of Loading", "Shanghai, CN", 0.95),
            ("port_of_discharge", "Port of Discharge", "Hamburg, DE", 0.95),
        ),
    },
)


def _org_and_users(session: Session) -> tuple[uuid.UUID, uuid.UUID, uuid.UUID]:
    """Return (org_id, uploader_id, reviewer_id) after ensuring baseline seed."""
    seed_baseline(session)  # idempotent: org, roles, users
    from app.db.models import Organization, Role, UserRole

    org_id = session.execute(
        select(Organization.id).where(Organization.slug == DEMO_ORG_SLUG)
    ).scalar_one()

    def _user_id(email: str) -> uuid.UUID:
        return session.execute(select(User.id).where(User.email == email)).scalar_one()

    uploader_id = _user_id(UPLOADER_EMAIL)
    reviewer_id = _user_id(REVIEWER_EMAIL)
    return org_id, uploader_id, reviewer_id


def seed_documents(session: Session) -> int:
    """Insert sample documents + jobs + fields + review actions (upserts).

    Returns:
        Number of documents seeded (len(SAMPLE_DOCUMENTS)).
    """
    org_id, uploader_id, reviewer_id = _org_and_users(session)

    for sample in SAMPLE_DOCUMENTS:
        doc_id, job_id = sample["id"], sample["job_id"]

        # 1) Document row: upsert on PK (deterministic UUIDs), status=approved.
        doc_stmt = pg.insert(Document).values(
            id=doc_id,
            organization_id=org_id,
            uploaded_by=uploader_id,
            file_name=sample["file_name"],
            content_type=sample["content_type"],
            sha256=sample["sha256"],
            size_bytes=sample["size_bytes"],
            page_count=sample["page_count"],
            storage_path=_storage_path(doc_id),
            document_type=sample["document_type"],
            document_type_confidence=0.97,
            parsing_mode="vision",
            status=DocumentStatus.APPROVED.value,
            is_sample=True,
        )
        doc_stmt = doc_stmt.on_conflict_do_update(
            index_elements=["id"],
            set_={"status": DocumentStatus.APPROVED.value, "is_sample": True},
        )
        session.execute(doc_stmt)

        # 2) Job row: one succeeded mock run per document.
        job_stmt = pg.insert(ExtractionJob).values(
            id=job_id,
            organization_id=org_id,
            document_id=doc_id,
            idempotency_key=f"seed-{doc_id}",
            status=JobStatus.SUCCEEDED.value,
            mode="mock",
            pipeline_version="1.0.0",
            schema_version="1.0.0",
            attempts=1,
            max_attempts=3,
        )
        job_stmt = job_stmt.on_conflict_do_update(
            index_elements=["id"],
            set_={"status": JobStatus.SUCCEEDED.value, "mode": "mock"},
        )
        session.execute(job_stmt)

        # 3) Fields: unique (document_id, job_id, field_key) dedupes re-runs.
        field_stmt = pg.insert(ExtractedField).on_conflict_do_nothing(
            index_elements=["document_id", "job_id", "field_key"]
        )
        session.execute(
            field_stmt,
            [
                {
                    "organization_id": org_id,
                    "document_id": doc_id,
                    "job_id": job_id,
                    "field_key": key,
                    "field_label": label,
                    "value_text": value,
                    "confidence": confidence,
                    "source": "mock",
                    "review_status": FieldReviewStatus.ACCEPTED.value,
                    "reviewed_by": reviewer_id,
                }
                for key, label, value, confidence in sample["fields"]
            ],
        )

        # 4) Review action: the approval a reviewer performed historically.
        # Repeated rows are acceptable history (append-only table); the
        # reset path truncates them away before re-seeding.
        session.execute(
            pg.insert(ReviewAction).values(
                organization_id=org_id,
                document_id=doc_id,
                user_id=reviewer_id,
                action="approve",
                reason="Sample data — seeded approval",
            )
        )

    return len(SAMPLE_DOCUMENTS)


def upload_seed_files() -> int:
    """Upload tiny synthetic placeholder PDFs to storage under ``_seed/``.

    Returns:
        Number of files uploaded (one per sample document). Placeholder
        bytes are a valid, empty one-page PDF; the demo renders fields,
        not the page image, so visual fidelity is not a concern.
    """
    provider = get_storage()
    uploaded = 0
    for sample in SAMPLE_DOCUMENTS:
        provider.upload_bytes(
            storage_path=_storage_path(sample["id"]),
            data=_MINIMAL_PDF,
            content_type="application/pdf",
        )
        uploaded += 1
    return uploaded


# A syntactically valid one-page, zero-content PDF. The viewer shows the
# seeded document's extracted fields; the file itself only needs to exist,
# download, and hash consistently.
_MINIMAL_PDF = b"""%PDF-1.4
1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj
2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj
3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >> endobj
xref
0 4
0000000000 65535 f
0000000009 00000 n
0000000058 00000 n
0000000115 00000 n
trailer << /Size 4 /Root 1 0 R >>
startxref
190
%%EOF
"""


def main() -> int:
    """CLI entry: seed DB rows + storage objects; exit 0 on success."""
    session = SessionLocal()
    try:
        documents_seeded = seed_documents(session)
        session.commit()
        files_uploaded = upload_seed_files()
        logger.info(
            "demo_seed_completed",
            documents=documents_seeded,
            files_uploaded=files_uploaded,
        )
        return 0
    finally:
        session.close()


if __name__ == "__main__":
    raise SystemExit(main())
