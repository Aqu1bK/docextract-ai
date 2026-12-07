# docextract-ai/apps/api/tests/test_jobs_schema.py

"""Unit tests for the job status schema's timeline aliases (Phase 10.5).

``ExtractionJobOut`` exposes ``last_attempt_at``/``scheduled_for`` as
aliases of the job row's ``started_at``/``scheduled_at`` (ADR-006): the
dashboard speaks in attempt semantics while existing consumers keep the
row-name fields. These tests pin the alias mapping and that nothing the
endpoint already returned changed.
"""

import datetime
import uuid
from types import SimpleNamespace

from app.schemas.jobs import ExtractionJobOut


def _job_row() -> SimpleNamespace:
    """A job row shaped like the ORM model the endpoint serializes."""
    started = datetime.datetime(2026, 12, 5, 10, 0, 0, tzinfo=datetime.UTC)
    scheduled = datetime.datetime(2026, 12, 5, 10, 1, 0, tzinfo=datetime.UTC)
    return SimpleNamespace(
        id=uuid.uuid4(),
        document_id=uuid.uuid4(),
        status="retry_scheduled",
        attempts=1,
        max_attempts=3,
        scheduled_at=scheduled,
        started_at=started,
        completed_at=None,
        failed_at=None,
        error_code="EXTRACTION_PROVIDER_FAILED",
        error_message=None,
        created_at=started,
    )


class TestTimelineAliases:
    """ADR-006 Task 7: the aliases mirror the row's timing columns."""

    def test_last_attempt_at_aliases_started_at(self) -> None:
        job = ExtractionJobOut.model_validate(_job_row())
        assert job.last_attempt_at == job.started_at

    def test_scheduled_for_aliases_scheduled_at(self) -> None:
        job = ExtractionJobOut.model_validate(_job_row())
        assert job.scheduled_for == job.scheduled_at

    def test_row_name_fields_still_populate(self) -> None:
        """Existing consumers keep the row-name fields unchanged."""
        job = ExtractionJobOut.model_validate(_job_row())
        assert job.started_at is not None
        assert job.scheduled_at is not None
        assert job.attempts == 1
        assert job.max_attempts == 3

    def test_all_five_timing_fields_serialize(self) -> None:
        """The wire payload carries both vocabularies."""
        payload = ExtractionJobOut.model_validate(_job_row()).model_dump(mode="json")
        for key in (
            "started_at",
            "scheduled_at",
            "last_attempt_at",
            "scheduled_for",
            "completed_at",
        ):
            assert key in payload
