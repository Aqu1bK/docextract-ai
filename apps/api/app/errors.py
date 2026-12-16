# docextract-ai/apps/api/app/errors.py

"""Standard error envelope and exception handlers.

Every error the API produces uses one response shape:

``{"error": {"code": ..., "message": ..., "details": {...}}}``

Clients therefore parse errors with a single code path: map ``code`` to
behavior (retry, show a message, log), display ``message`` to a person, and
inspect ``details`` when a code needs specifics. Without an envelope, each
endpoint would invent its own shape and every client would need per-endpoint
error handling.

The unhandled-exception handler never puts a stack trace in the response body:
trace details leak internals (file paths, library versions) to whoever can
reach the API. The traceback goes to the logs, where operators can see it.
"""

from typing import Any

import structlog
from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.middleware import get_request_id


class AppException(Exception):
    """Base class for expected, application-raised errors.

    Attributes:
        status_code: HTTP status code carried by the subclass.
        code: Stable machine-readable error code carried by the subclass.
        message: Human-readable default message carried by the subclass.
        details: Optional structured context (field names, limits, ids).
    """

    status_code: int = 500
    code: str = "INTERNAL_ERROR"
    message: str = "Internal server error."
    details: dict[str, Any]

    def __init__(
        self,
        details: dict[str, Any] | None = None,
        message: str | None = None,
    ) -> None:
        """Create the exception with optional structured details.

        Args:
            details: Structured context; defaults to an empty dict.
            message: Optional override for the class-level message.
        """
        self.details = details or {}
        if message is not None:
            self.message = message
        super().__init__(self.message)


class UnauthorizedException(AppException):
    """The request lacks valid authentication credentials."""

    status_code = 401
    code = "UNAUTHORIZED"
    message = "Authentication is required."


class ForbiddenException(AppException):
    """The authenticated caller lacks the required role."""

    status_code = 403
    code = "FORBIDDEN"
    message = "You do not have permission to perform this action."


class NotFoundException(AppException):
    """The requested resource does not exist."""

    status_code = 404
    code = "NOT_FOUND"
    message = "Resource not found."


class ValidationException(AppException):
    """The request data failed validation."""

    status_code = 400
    code = "VALIDATION_ERROR"
    message = "The submitted data is invalid."


class RateLimitException(AppException):
    """The caller exceeded the allowed request rate."""

    status_code = 429
    code = "RATE_LIMITED"
    message = "Too many requests."


class FileTooLargeException(AppException):
    """The uploaded file exceeds the configured size limit."""

    status_code = 413
    code = "FILE_TOO_LARGE"
    message = "The uploaded file exceeds the size limit."


class UnsupportedFileTypeException(AppException):
    """The file's content type or magic bytes are not accepted."""

    status_code = 415
    code = "UNSUPPORTED_FILE_TYPE"
    message = "The file type is not supported."


class EncryptedPdfException(AppException):
    """The uploaded PDF is password-protected and cannot be read."""

    status_code = 422
    code = "ENCRYPTED_PDF"
    message = "The PDF is encrypted."


class PageLimitExceededException(AppException):
    """The PDF exceeds the configured page-count limit."""

    status_code = 422
    code = "PAGE_LIMIT_EXCEEDED"
    message = "The PDF exceeds the page limit."


class StorageVerificationException(AppException):
    """The stored object does not match what the client claimed."""

    status_code = 409
    code = "STORAGE_VERIFICATION_FAILED"
    message = "The stored object failed verification."


class InternalErrorException(AppException):
    """An unexpected error occurred inside the application."""

    status_code = 500
    code = "INTERNAL_ERROR"
    message = "Internal server error."


class ErrorBody(BaseModel):
    """The ``error`` object inside every error response.

    ``details`` is a dict for application errors and a list for request
    validation errors, where FastAPI's ``exc.errors()`` is a list of
    per-field error objects.
    """

    code: str
    message: str
    details: dict[str, Any] | list[Any] = Field(default_factory=dict)


class ErrorResponse(BaseModel):
    """Envelope wrapping :class:`ErrorBody` under a single ``error`` key."""

    error: ErrorBody


class RateLimitedException(RateLimitException):
    """The Vision LLM provider rate-limited the request (Phase 10).

    An alias of :class:`RateLimitException` (same 429/RATE_LIMITED
    envelope) under the name the Vision provider reads: the LLM hitting
    OpenAI's rate limit and a client hammering our API are the same
    HTTP answer, so they share one error class rather than duplicating
    the status and code pair.
    """


class LLMTimeoutException(AppException):
    """The Vision LLM did not respond within the configured timeout."""

    status_code = 504
    code = "LLM_TIMEOUT"
    message = "The extraction model took too long to respond."


class ExtractionProviderException(AppException):
    """The extraction provider failed while processing a document."""

    status_code = 500
    code = "EXTRACTION_PROVIDER_FAILED"
    message = "The extraction provider encountered an error."


class ConfidenceScoringException(AppException):
    """Confidence scoring could not produce a score for a field."""

    status_code = 500
    code = "CONFIDENCE_SCORING_FAILED"
    message = "Confidence scoring failed."


class JobAlreadyExistsException(AppException):
    """An extraction job is already active for the document and key.

    Raised when job creation loses the duplicate race despite the
    active-job lookup (a concurrent request with the same idempotency key
    committed between the SELECT and the INSERT). The caller can treat
    409 as success: the job it wanted exists.
    """

    status_code = 409
    code = "JOB_ALREADY_EXISTS"
    message = "An extraction job already exists for this document."


class JobNotFoundException(AppException):
    """No extraction job exists for the requested document."""

    status_code = 404
    code = "JOB_NOT_FOUND"
    message = "No extraction job found for this document."


class ApprovalBlockedException(AppException):
    """A blocking condition prevents approving the document.

    Raised when approval was requested while required fields are
    unresolved or a low-confidence field is still pending; the details
    carry the machine-readable ``blockers`` list so the client can show
    exactly what must be resolved before approval can succeed.
    """

    status_code = 409
    code = "APPROVAL_BLOCKED"
    message = "Document cannot be approved."


class VerdictClosedException(AppException):
    """The document's verdict is closed, so its fields are immutable.

    Raised by every field-mutation endpoint when the document is not in a
    reviewable status (needs_review / ready_for_review): an approved or
    rejected document's fields are the certified record of the verdict,
    so editing them after the fact would rewrite history without a trace.
    The frontend derives its read-only state from the document status;
    this is the server-side backstop that makes hiding the buttons a UX
    decision rather than the enforcement (OWASP API1: the check that
    matters runs on the object being acted on, per request).
    """

    status_code = 409
    code = "VERDICT_CLOSED"
    message = "Cannot modify fields on an approved/rejected document."


class JobActiveException(AppException):
    """A re-extraction was requested while a job is still in flight.

    Raised by the re-extract endpoint when the latest job is pending,
    leased, running, or retry-scheduled: re-extracting a document whose
    pipeline is already active would enqueue a duplicate run against the
    same document, so the caller is told to wait instead. Distinct from
    ``JOB_ALREADY_EXISTS`` (the upload path's idempotency race) on
    purpose: this is the deliberate user-facing rejection, that one is the
    accidental-race outcome.
    """

    status_code = 409
    code = "JOB_ACTIVE"
    message = "Cannot re-extract while a job is already in progress."


def _envelope_response(
    status_code: int, code: str, message: str, details: dict[str, Any] | list[Any]
) -> JSONResponse:
    """Render the standard error envelope as a JSONResponse."""
    body = ErrorResponse(error=ErrorBody(code=code, message=message, details=details))
    return JSONResponse(status_code=status_code, content=body.model_dump())


def app_exception_handler(request: Request, exc: AppException) -> JSONResponse:
    """Render an application-raised AppException in the standard envelope."""
    return _envelope_response(exc.status_code, exc.code, exc.message, exc.details)


def request_validation_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Render request validation failures (HTTP 422) in the standard envelope.

    ``exc.errors()`` is placed in ``details`` so clients can see exactly which
    fields failed and why, in FastAPI/Pydantic's native error structure.
    """
    return _envelope_response(
        422, "VALIDATION_ERROR", "Request validation failed.", list(exc.errors())
    )


def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Render Starlette/FastAPI HTTPException in the standard envelope.

    A string ``detail`` is normalized to an UPPER_SNAKE ``code`` (Starlette's
    default 404 detail "Not Found" becomes "NOT_FOUND") and kept verbatim as
    the human-readable ``message``.
    """
    if isinstance(exc.detail, str):
        return _envelope_response(
            exc.status_code, exc.detail.upper().replace(" ", "_"), exc.detail, {}
        )
    return _envelope_response(exc.status_code, "HTTP_ERROR", "HTTP error.", {})


def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    """Render any unhandled exception as a generic 500 in the standard envelope.

    The exception is logged with the request id for correlation; the response
    body never contains a stack trace or internal details.
    """
    logger = structlog.get_logger(__name__)
    logger.error(
        "unhandled_exception",
        request_id=get_request_id(),
        path=request.url.path,
        error=repr(exc),
    )
    return _envelope_response(500, "INTERNAL_ERROR", "Unexpected server error.", {})
