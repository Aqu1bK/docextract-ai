# docextract-ai/apps/api/app/services/admin.py

"""Admin read/ops services: failed-job triage and usage stats (Phase 11.5).

The admin dashboard's server side. Everything here is org-scoped by the
caller's organization (the house rule: a foreign org's rows are simply
absent) and computed in the database — counts, distinct actors, summed
bytes — because the dashboard must never aggregate client-side over a
broader feed.

"Active" is defined as *performed a recorded action* (an audit row exists
with the user as actor inside the window), not "has a session": sessions
can idle, but an audit row is proof the user did something in the product.
"""

import datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import AuditLog, Document, ExtractionJob, User
from app.domain.enums import DocumentStatus, JobStatus
from app.errors import NotFoundException, ValidationException
from app.schemas.admin import ActiveUsersOut, FailedJobsOut, RetryJobOut, StorageUsedOut

# Trailing window for the active-users stat. A week matches the sprint
# cadence an admin actually reasons about ("is the team using it this
# week?"), and it is short enough that a departed teammate falls out of
# the number honestly.
ACTIVE_USERS_WINDOW = datetime.timedelta(days=7)

# Trailing window for the dashboard hero's failed-jobs count: "today's
# failures", not "all failures since launch" — a forever-growing number
# would tell an operator nothing about the system's current health.
FAILED_JOBS_WINDOW = datetime.timedelta(hours=24)

# Page cap for the failed-jobs list: the panel is a triage list, not an
# archive browser — an org with more failed jobs than this has a bigger
# problem than pagination.
DEFAULT_FAILED_JOBS_LIMIT = 20
MAX_FAILED_JOBS_LIMIT = 100


def list_failed_jobs(
    db: Session, user: User, limit: int = DEFAULT_FAILED_JOBS_LIMIT
) -> FailedJobsOut:
    """Return the org's failed extraction jobs newest first, plus both counts.

    ``total`` and ``failed_last_24h`` come from two COUNT queries against
    the same WHERE clause the list uses, so the hero metric, the panel,
    and the pager provably describe the same set of rows. A job's
    failure time is ``failed_at`` when the worker set it, falling back
    to ``updated_at`` for rows that predate that column being written —
    the count must not silently skip the org's oldest stuck jobs.
    """
    org_failed = (
        ExtractionJob.organization_id == user.organization_id,
        ExtractionJob.status == JobStatus.FAILED,
    )
    window_start = datetime.datetime.now(datetime.UTC) - FAILED_JOBS_WINDOW
    failed_at = func.coalesce(ExtractionJob.failed_at, ExtractionJob.updated_at)

    total = db.execute(
        select(func.count()).select_from(ExtractionJob).where(*org_failed)
    ).scalar_one()
    failed_last_24h = db.execute(
        select(func.count())
        .select_from(ExtractionJob)
        .where(*org_failed, failed_at >= window_start)
    ).scalar_one()
    jobs = (
        db.execute(
            select(ExtractionJob)
            .where(*org_failed)
            .order_by(failed_at.desc(), ExtractionJob.created_at.desc())
            .limit(limit)
        )
        .scalars()
        .all()
    )

    return FailedJobsOut(total=total, failed_last_24h=failed_last_24h, jobs=jobs)


def retry_failed_job(db: Session, user: User, job_id: str) -> RetryJobOut:
    """Reset one failed job to a claimable pending row, and the document with it.

    A bare ``status = 'pending'`` is not enough: the worker claims by
    status + ``scheduled_at``, so a job left with a future backoff time
    or a stale lease would sit "pending" forever, unclaimed. The reset
    therefore clears the whole attempt — lease fields, run timestamps,
    error details, and the attempt counter — and mirrors the document
    back to ``queued`` (the status the original enqueue wrote), so every
    reader that never looks at jobs sees the retry too.

    Raises:
        NotFoundException: No such job in the caller's org.
        ValidationException: The job is not in the failed state.
    """
    job = db.execute(
        select(ExtractionJob).where(
            ExtractionJob.id == job_id,
            ExtractionJob.organization_id == user.organization_id,
        )
    ).scalar_one_or_none()
    if job is None:
        raise NotFoundException(details={"job_id": job_id})
    if job.status != JobStatus.FAILED:
        raise ValidationException(details={"job_id": job_id, "status": job.status.value})

    attempts_before_retry = job.attempts
    job.status = JobStatus.PENDING
    job.attempts = 0
    job.scheduled_at = datetime.datetime.now(datetime.UTC)
    job.leased_at = None
    job.leased_by = None
    job.started_at = None
    job.completed_at = None
    job.failed_at = None
    job.error_code = None
    job.error_message = None

    document = db.execute(
        select(Document).where(
            Document.id == job.document_id,
            Document.organization_id == user.organization_id,
        )
    ).scalar_one_or_none()
    if document is not None:
        document.status = DocumentStatus.QUEUED
        document.error_code = None
        document.error_message = None

    # The retry is an operator action against the org's data; it belongs
    # in the trail next to the verdicts it can affect.
    db.add(
        AuditLog(
            organization_id=user.organization_id,
            actor_user_id=user.id,
            action="extraction_job.retry",
            entity_type="extraction_job",
            entity_id=job.id,
            metadata_json={"attempts_reset_from": attempts_before_retry},
        )
    )

    return RetryJobOut(job=job)


def count_active_users(db: Session, user: User) -> ActiveUsersOut:
    """Count distinct users with an audit row inside the trailing window.

    Distinct actors over ``audit_logs``, not distinct logins: a login can
    idle without touching the product, while an audit row is a recorded
    action (upload, verdict, export, correction). The count includes the
    admin reading it, because reading the trail is itself activity.
    """
    window_start = datetime.datetime.now(datetime.UTC) - ACTIVE_USERS_WINDOW
    active = db.execute(
        select(func.count(func.distinct(AuditLog.actor_user_id))).where(
            AuditLog.organization_id == user.organization_id,
            AuditLog.created_at >= window_start,
        )
    ).scalar_one()
    return ActiveUsersOut(active_users=active, window_days=ACTIVE_USERS_WINDOW.days)


def total_storage_used(db: Session, user: User) -> StorageUsedOut:
    """Sum the org's stored document bytes (soft-deleted rows excluded).

    The org's usage, not the caller's: the stat answers the operator's
    question ("what is this tenant storing?"), and the org is the unit
    every quota and bill in the product is metered by.
    """
    total_bytes, document_count = db.execute(
        select(
            func.coalesce(func.sum(Document.size_bytes), 0),
            func.count(),
        ).where(
            Document.organization_id == user.organization_id,
            Document.deleted_at.is_(None),
        )
    ).one()
    return StorageUsedOut(total_bytes=total_bytes, document_count=document_count)
