# docextract-ai/apps/api/app/api/v1/endpoints/admin.py

"""Admin operations endpoints: system health and intervention (Phase 11.5).

Four surfaces, two capability gates: failed-job triage (list + retry) is
gated on ``jobs:retry`` and usage stats on ``audit:read`` — both held
only by ADMIN today, but the gate is the capability (the job function),
not the role title, so a future ops role inherits any of these with one
line in ``ROLE_CAPABILITIES`` instead of an edit to this file.

The retry is the one mutating endpoint: it commits here, at the route, the
same transaction boundary every mutating endpoint in this API uses — the
service flushes inside the caller's transaction, so the job reset, the
document re-queue, and the audit row become durable together or not at
all.
"""

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.auth.dependencies import require_capabilities
from app.db.models import User
from app.db.session import get_db
from app.schemas.admin import ActiveUsersOut, FailedJobsOut, RetryJobOut, StorageUsedOut
from app.services.admin import (
    DEFAULT_FAILED_JOBS_LIMIT,
    MAX_FAILED_JOBS_LIMIT,
    count_active_users,
    list_failed_jobs,
    retry_failed_job,
    total_storage_used,
)

router = APIRouter()


@router.get("/jobs/failed", response_model=FailedJobsOut)
def get_failed_jobs(
    limit: int = Query(default=DEFAULT_FAILED_JOBS_LIMIT, ge=1, le=MAX_FAILED_JOBS_LIMIT),
    user: User = Depends(require_capabilities(["jobs:retry"])),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> FailedJobsOut:
    """List the org's failed extraction jobs with retry counts, newest first.

    The admin dashboard's triage panel: every job currently in the
    failed state, its error code and message, and attempts against the
    max — plus the two counts (total, failed in the last 24 hours) the
    KPI band renders from the same WHERE clause.
    """
    return list_failed_jobs(db, user, limit)


@router.post("/jobs/{job_id}/retry", response_model=RetryJobOut)
def post_retry_job(
    job_id: str,
    user: User = Depends(require_capabilities(["jobs:retry"])),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> RetryJobOut:
    """Reset one failed job to pending so the worker claims it again.

    Returns the reset job so the panel re-renders from truth. A job in
    any state other than failed is a 400 (retrying a running job would
    race the worker); a job outside the caller's org is a 404, never a
    403 that would confirm its existence.
    """
    result = retry_failed_job(db, user, job_id)
    db.commit()
    return result


@router.get("/stats/active-users", response_model=ActiveUsersOut)
def get_active_users(
    user: User = Depends(require_capabilities(["audit:read"])),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> ActiveUsersOut:
    """Count unique users with recorded activity in the last 7 days.

    "Activity" is an audit row naming the user as actor inside the
    window — a performed action, not an idle session.
    """
    return count_active_users(db, user)


@router.get("/stats/storage", response_model=StorageUsedOut)
def get_storage_used(
    user: User = Depends(require_capabilities(["audit:read"])),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> StorageUsedOut:
    """Total storage the org's (non-deleted) documents occupy.

    The operator's tenant-level number: summed server-side in one query,
    soft-deleted rows excluded — deleted documents do not bill.
    """
    return total_storage_used(db, user)
