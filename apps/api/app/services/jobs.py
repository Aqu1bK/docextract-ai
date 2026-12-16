# docextract-ai/apps/api/app/services/jobs.py

"""Extraction job creation: enqueue a document's extraction run.

The queue's intake gate. One function decides whether a document gets a
new job row: an active job with the same idempotency key means the work
is already queued, leased, running, or scheduled for retry — returning
that row (instead of erroring or inserting a duplicate) makes the
operation idempotent, so a client that retries its request after a
network blip never double-charges the pipeline.

The idempotency key is caller-supplied (an upload's document_id is the
natural choice). The unique constraint on (document_id, idempotency_key)
is the database's last line of defense against the race the SELECT
cannot close: two concurrent creations with the same key, where the
loser surfaces as IntegrityError and is translated into the same
"return the existing row" outcome.

Phase 11.7 adds ``reextract_document`` — the per-document retry /
re-extract the review screen's Job tab calls. Failed jobs reset in
place (idempotent), succeeded jobs mint a fresh run, and anything
still in flight answers JOB_ACTIVE: the same intake gate this module
always enforced, now reachable one document at a time.
"""

import datetime
import time
import uuid

import structlog
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import Settings
from app.db.models import AuditLog, Document, ExtractionJob, User
from app.domain.enums import DocumentStatus, JobStatus
from app.errors import JobActiveException, JobAlreadyExistsException, NotFoundException
from app.services.audit import write_audit_log

logger = structlog.get_logger(__name__)

# The statuses a job may hold while its work is still in flight. A job
# in any of them means "the queue already owns this extraction"; the
# terminal states (succeeded, failed, cancelled) do not — a completed
# extraction may legitimately be requested again.
ACTIVE_JOB_STATUSES: tuple[JobStatus, ...] = (
    JobStatus.PENDING,
    JobStatus.LEASED,
    JobStatus.RUNNING,
    JobStatus.RETRY_SCHEDULED,
)


def create_extraction_job(
    db: Session,
    user: User,
    document_id: str,
    idempotency_key: str,
    settings: Settings,
) -> ExtractionJob:
    """Create (or return the existing active) extraction job for a document.

    Ownership is checked first — the document must belong to the caller's
    organization — because it is the cheapest query and the one whose
    violation is most dangerous to proceed past. The active-job lookup
    then runs inside the same flush scope, so the common case (no
    duplicate) costs one indexed SELECT.

    Args:
        db: The request-scoped session (caller owns commit/rollback).
        user: The authenticated user creating the job (owns the audit row).
        document_id: The document whose extraction is being requested.
        idempotency_key: Caller-supplied dedupe key; the same key on an
            active job returns that job instead of creating a new one.
        settings: Application settings for mode, versions, attempt ceiling.

    Returns:
        The newly created PENDING job, or the existing active job when
        the (document_id, idempotency_key) pair is already in flight.

    Raises:
        NotFoundException: Document absent or outside the caller's org.
        JobAlreadyExistsException: A concurrent creator won the unique
            constraint race; the caller should treat it as success.
    """
    document = db.execute(
        select(Document).where(
            Document.id == uuid.UUID(str(document_id)),
            Document.organization_id == user.organization_id,
        )
    ).scalar_one_or_none()
    if document is None:
        raise NotFoundException(details={"document_id": str(document_id)})

    existing = db.execute(
        select(ExtractionJob).where(
            ExtractionJob.document_id == document.id,
            ExtractionJob.idempotency_key == idempotency_key,
            ExtractionJob.status.in_(ACTIVE_JOB_STATUSES),
        )
    ).scalar_one_or_none()
    if existing is not None:
        logger.info(
            "job_creation_deduplicated",
            job_id=str(existing.id),
            document_id=str(document.id),
            idempotency_key=idempotency_key,
        )
        return existing

    job = ExtractionJob(
        organization_id=user.organization_id,
        document_id=document.id,
        idempotency_key=idempotency_key,
        status=JobStatus.PENDING,
        mode=settings.EXTRACTION_MODE,
        pipeline_version=settings.PIPELINE_VERSION,
        schema_version=settings.SCHEMA_VERSION,
        max_attempts=settings.MAX_JOB_ATTEMPTS,
        scheduled_at=datetime.datetime.now(tz=datetime.UTC),
    )
    db.add(job)
    try:
        db.flush()
    except IntegrityError:
        # A concurrent request with the same key committed between the
        # SELECT above and this INSERT. Roll the statement back (not the
        # transaction) and hand the winner's row to the caller.
        db.rollback()
        raise JobAlreadyExistsException(
            details={
                "document_id": str(document_id),
                "idempotency_key": idempotency_key,
            }
        ) from None

    document.status = DocumentStatus.QUEUED
    db.flush()

    db.add(
        AuditLog(
            organization_id=user.organization_id,
            actor_user_id=user.id,
            action="created",
            entity_type="extraction_job",
            entity_id=job.id,
            metadata_json={
                "document_id": str(document.id),
                "idempotency_key": idempotency_key,
                "mode": settings.EXTRACTION_MODE,
                "pipeline_version": settings.PIPELINE_VERSION,
                "schema_version": settings.SCHEMA_VERSION,
            },
        )
    )
    db.flush()

    logger.info(
        "extraction_job_created",
        job_id=str(job.id),
        document_id=str(document.id),
        organization_id=str(user.organization_id),
        mode=settings.EXTRACTION_MODE,
    )
    return job


def reextract_document(
    db: Session,
    user: User,
    document_id: str,
    settings: Settings,
) -> ExtractionJob:
    """Retry a failed job in place, or mint a new run for a settled one.

    The per-document button's backend. The latest job decides the shape
    of the request:

    - FAILED — reset in place: status back to PENDING, attempts and both
      error columns cleared, the document re-queued. Resetting the SAME
      row (instead of inserting a new one) makes a double-clicked retry
      land in the same state twice — the idempotency the upload path buys
      with an idempotency key, bought here by reusing the row.
    - SUCCEEDED — mint a fresh job with a fresh idempotency key
      (``{document_id}:reextract:{timestamp}``): the new run's fields are
      persisted beside the old ones (persist_extraction_results deletes
      by job_id, so each job owns its rows), and the review list scopes
      to the latest job — the re-extracted document shows one set of
      fields, the newest.
    - anything still ACTIVE (pending, leased, running, retry_scheduled) —
      JOB_ACTIVE 409: the queue already owns the document, and this
      function is not the place to double-book it.

    No job at all (a document confirmed but never enqueued) mints the
    first one through the normal creation path.

    A document whose verdict is closed (approved/rejected) is rejected
    with VERDICT_CLOSED by the caller-facing endpoint contract: the
    certified record is not re-runnable input. The check lives in the
    endpoint so the service stays pure about jobs; the audit row below
    records which of retry / re-extract happened either way.

    Args:
        db: The request-scoped session (caller owns commit/rollback).
        user: The reviewer or admin ordering the re-extraction.
        document_id: Path parameter document id.
        settings: Application settings for mode, versions, attempt ceiling.

    Returns:
        The reset PENDING job (retry), or the newly created PENDING job
        (re-extract / first run).

    Raises:
        NotFoundException: Document absent or outside the caller's org.
        JobActiveException: The latest job is still in flight.
    """
    document = db.execute(
        select(Document).where(
            Document.id == uuid.UUID(str(document_id)),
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

    if latest_job is not None and latest_job.status in ACTIVE_JOB_STATUSES:
        raise JobActiveException(
            details={
                "document_id": str(document.id),
                "job_id": str(latest_job.id),
                "job_status": latest_job.status,
            }
        )

    if latest_job is not None and latest_job.status == JobStatus.FAILED:
        latest_job.status = JobStatus.PENDING
        latest_job.attempts = 0
        latest_job.error_code = None
        latest_job.error_message = None
        latest_job.scheduled_at = datetime.datetime.now(tz=datetime.UTC)
        latest_job.failed_at = None
        document.status = DocumentStatus.QUEUED
        db.flush()

        write_audit_log(
            db,
            user,
            action="extraction_job.retried",
            entity_type="extraction_job",
            entity_id=str(latest_job.id),
            metadata={
                "document_id": str(document.id),
                "job_id": str(latest_job.id),
                "reset_attempts": True,
            },
        )
        logger.info(
            "extraction_job_retried",
            job_id=str(latest_job.id),
            document_id=str(document.id),
            organization_id=str(user.organization_id),
        )
        return latest_job

    # SUCCEEDED (or no job at all): a fresh run through the normal
    # creation path, which re-queues the document, writes its own audit
    # row, and deduplicates on the idempotency key like any other intake.
    idempotency_key = f"{document.id}:reextract:{int(time.time())}"

    write_audit_log(
        db,
        user,
        action="extraction_job.reextract_requested",
        entity_type="document",
        entity_id=str(document.id),
        metadata={
            "document_id": str(document.id),
            "previous_job_id": str(latest_job.id) if latest_job is not None else None,
            "previous_job_status": latest_job.status if latest_job is not None else None,
        },
    )
    return create_extraction_job(db, user, str(document.id), idempotency_key, settings)
