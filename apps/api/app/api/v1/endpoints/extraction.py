# docextract-ai/apps/api/app/api/v1/endpoints/extraction.py

"""Extraction status + re-extraction endpoints: the client's queue window.

GET /documents/{document_id}/extraction-status joins the two rows a
polling client needs — the document's own status and its latest job row —
so the same response renders "queued, waiting" , "processing" ,
"needs_review, done" , and "failed with code X". Ownership is the
organization match: a document outside the caller's org is a 404 (just
like every other org-scoped read here), never a 403 that confirms
existence.

Phase 11.7 adds POST /documents/{document_id}/reextract — the
per-document retry/re-extract button. Gated on ``extractions:edit``
(reviewer + admin): the people who can act on extraction results are
the people who may order another run. An uploader sees nothing (the
admin dashboard's bulk retry stays their escalation path), and a
vered document is out of bounds — a closed verdict's data is the
certified record, not re-runnable input.
"""

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import require_capabilities, require_roles
from app.config import get_settings
from app.db.models import Document, ExtractionJob, User
from app.db.session import get_db
from app.domain.enums import RoleName
from app.errors import NotFoundException
from app.schemas.jobs import ExtractionJobOut, ExtractionStatusResponse
from app.services.jobs import reextract_document

router = APIRouter()


@router.get(
    "/documents/{document_id}/extraction-status",
    response_model=ExtractionStatusResponse,
)
def get_extraction_status(
    document_id: uuid.UUID,
    user: User = Depends(  # noqa: B008
        require_roles([RoleName.ADMIN, RoleName.REVIEWER, RoleName.UPLOADER])  # noqa: B008
    ),
    db: Session = Depends(get_db),  # noqa: B008
) -> ExtractionStatusResponse:
    """Return the document's status and its latest extraction job.

    The latest job is the newest by created_at (not the active one):
    a document with a FAILED history followed by a fresh PENDING job
    must report the retry in flight, and a document that was re-extracted
    reports the run that produced its current data.
    """
    document = db.execute(
        select(Document).where(
            Document.id == document_id,
            Document.organization_id == user.organization_id,
        )
    ).scalar_one_or_none()
    if document is None:
        raise NotFoundException(details={"document_id": str(document_id)})

    latest_job = db.execute(
        select(ExtractionJob)
        .where(ExtractionJob.document_id == document.id)
        .order_by(ExtractionJob.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()

    return ExtractionStatusResponse(
        document_status=document.status,
        latest_job=latest_job,
    )


@router.post("/documents/{document_id}/reextract", response_model=ExtractionJobOut)
def post_reextract_document(
    document_id: uuid.UUID,
    user: User = Depends(require_capabilities(["extractions:edit"])),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> ExtractionJobOut:
    """Retry or re-run one document's extraction (the per-document button).

    The service branches on the latest job: FAILED resets the job in
    place (idempotent — the same retry twice lands the same state);
    SUCCEEDED mints a fresh job with a fresh idempotency key, so the new
    run's fields are persisted beside the old ones and the review list
    scopes to the latest job. An in-flight job answers JOB_ACTIVE 409:
    the queue already owns the document, and a second button press must
    not double-book it.

    The endpoint is the transaction boundary, like every mutation here:
    the job's new state, the document's return to ``queued``, and the
    audit row commit together or not at all.
    """
    job = reextract_document(db, user, str(document_id), get_settings())
    db.commit()
    return ExtractionJobOut.model_validate(job)
