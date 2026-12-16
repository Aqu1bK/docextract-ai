# docextract-ai/apps/api/tests/test_retry_error_envelope.py

"""Unit tests for the dead-letter error envelope (Phase 10.5).

``handle_failure`` persists the Phase 10.5 structured envelope — the
ExtractionProviderException ``details`` dict — as a JSON string in
``error_message`` (a Text column, not JSONB), so the dashboard can
pretty-print exactly why a vision job died. Plain exceptions keep their
classified message. ``classify_error`` is pinned too: the envelope's
reason must stay permanent (an exhausted schema retry will not succeed
by trying again).
"""

import json
from types import SimpleNamespace
from typing import Any

from app.domain.enums import DocumentStatus, JobStatus
from app.errors import EncryptedPdfException, ExtractionProviderException
from app.workers.retry import classify_error, handle_failure


class FakeSession:
    """The session surface handle_failure touches: execute/add/flush."""

    def __init__(self, document: SimpleNamespace) -> None:
        self._document = document

    def execute(self, *args: Any, **kwargs: Any) -> SimpleNamespace:
        return SimpleNamespace(scalar_one=lambda: self._document)

    def add(self, obj: Any) -> None:
        return None

    def flush(self) -> None:
        return None


def _make_job() -> SimpleNamespace:
    return SimpleNamespace(
        id="job-123",
        organization_id="org-456",
        document_id="doc-789",
        attempts=0,
        max_attempts=3,
        status=JobStatus.RUNNING,
        error_code=None,
        error_message=None,
        result_metadata={},  # ADD THIS LINE
        failed_at=None,
        scheduled_at=None,
    )


class TestHandleFailureErrorEnvelope:
    """ADR-006 Task 6: structured details serialize into the job row."""

    def test_structured_details_serialize_to_json(self) -> None:
        """Provider details land in error_message as JSON the UI renders."""
        document = SimpleNamespace(status=None, error_code=None, error_message=None)
        session = FakeSession(document)
        job = _make_job()
        details = {
            "reason": "vision_schema_invalid",
            "attempts": 2,
            "validation_error_count": 1,
            "sample_error_loc": "fields.2.confidence",
            "sample_error_type": "float_parsing",
            "sample_error_msg": "Input should be a valid number",
        }
        exc = ExtractionProviderException(details=details)

        handle_failure(session, job, exc)

        assert job.status == JobStatus.FAILED
        assert job.error_code == "EXTRACTION_PROVIDER_FAILED"
        assert json.loads(job.error_message) == details
        # The document row tells the same story as the job row.
        assert document.status == DocumentStatus.FAILED
        assert document.error_message == job.error_message

    def test_provider_failure_without_details_keeps_message(self) -> None:
        """No details → the classified message, unserialized."""
        document = SimpleNamespace(status=None, error_code=None, error_message=None)
        session = FakeSession(document)
        job = _make_job()

        handle_failure(session, job, ExtractionProviderException())

        assert job.error_message == "The extraction provider encountered an error."

    def test_non_provider_exception_keeps_classified_message(self) -> None:
        """Other permanent failures are unaffected by the envelope."""
        document = SimpleNamespace(status=None, error_code=None, error_message=None)
        session = FakeSession(document)
        job = _make_job()

        handle_failure(session, job, EncryptedPdfException())

        assert job.error_code == "ENCRYPTED_PDF"
        assert job.error_message == "The PDF is encrypted."


class TestVisionSchemaInvalidClassification:
    """The envelope's reason stays permanent — retries cannot fix it."""

    def test_exhausted_schema_failure_is_permanent(self) -> None:
        exc = ExtractionProviderException(
            details={
                "reason": "vision_schema_invalid",
                "attempts": 2,
                "validation_error_count": 1,
                "sample_error_loc": "fields",
                "sample_error_type": "list_type",
                "sample_error_msg": "Input should be a valid list",
            }
        )
        classification, error_code, _ = classify_error(exc)
        assert classification == "permanent"
        assert error_code == "EXTRACTION_PROVIDER_FAILED"
