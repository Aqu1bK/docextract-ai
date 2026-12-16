# docextract-ai/apps/api/app/schemas/admin.py

"""Read models for the admin operations endpoints (Phase 11.5).

These are read models in the same CQRS-lite sense as the workspace
surfaces: the dashboard's admin KPI band needs counts computed server-side
(one round-trip, never a client-side aggregation over a broader feed), and
the retry needs to hand back the job row it reset so the panel re-renders
from truth.
"""

import datetime
import uuid

from pydantic import BaseModel, ConfigDict

from app.domain.enums import JobStatus


class FailedJobOut(BaseModel):
    """One failed extraction job, as the admin dashboard's panel renders it.

    Carries the triage facts — error code and message, attempts against
    the max — without the pipeline plumbing (provider, prompt version,
    result metadata) an operator acting on a failure does not need.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    document_id: uuid.UUID
    status: JobStatus
    attempts: int
    max_attempts: int
    error_code: str | None
    error_message: str | None
    failed_at: datetime.datetime | None
    created_at: datetime.datetime
    updated_at: datetime.datetime


class FailedJobsOut(BaseModel):
    """The failed-jobs answer: the list plus both counts the KPI band shows.

    ``total`` is every failed job the org currently holds (the panel's
    workload); ``failed_last_24h`` is the subset that failed inside the
    last day (the hero metric's honest window — "failed jobs" without a
    window would grow forever and say nothing about today).
    """

    total: int
    failed_last_24h: int
    jobs: list[FailedJobOut]


class RetryJobOut(BaseModel):
    """The job as it stands after a retry: pending, attempts reset."""

    job: FailedJobOut


class ActiveUsersOut(BaseModel):
    """Unique users with recorded activity in the trailing window."""

    active_users: int
    window_days: int


class StorageUsedOut(BaseModel):
    """The org's total stored bytes across its documents."""

    total_bytes: int
    document_count: int
