# docextract-ai/apps/api/app/services/review.py

"""Review service: human decisions on individually extracted fields.

The review state machine per field is
``pending <-> accepted | corrected | rejected`` while the document is
reviewable: an accepted or corrected field carries a human-endorsed value,
a rejected field carries no value at all, and only ``reverted`` reopens a
rejected one (back to ``pending`` with the machine value restored). Two
invariants make the trail worth reading later:

1. The machine's original value is never overwritten: the first human edit
   copies it into ``original_value_text`` BEFORE ``value_text`` changes, so
   the row simultaneously holds what the pipeline said and what the human
   said. Auditors and error analyses need the machine value after the fact.
2. Every decision writes a ``ReviewAction`` (the before/after pair, with a
   reason) and an audit row (the who/when/from-where) in the SAME
   transaction as the edit itself: commit together or not at all.

Above the field machine sits the document verdict: once a document is
approved or rejected, its fields are the certified record of that verdict
and become immutable — every mutation below checks the document's status
first and answers ``VERDICT_CLOSED`` otherwise, because the frontend's
read-only rendering is a UX affordance, never the enforcement.

Edits run under ``SELECT ... FOR UPDATE`` so two reviewers opening the same
field at the same time serialize: the second request re-reads the state the
first committed and sees ``field_not_pending`` instead of silently
double-editing.
"""

import datetime
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Document, ExtractedField, ExtractionJob, ReviewAction, User
from app.domain.enums import DocumentStatus, FieldReviewStatus
from app.errors import NotFoundException, ValidationException, VerdictClosedException
from app.services.audit import write_audit_log

# A field that already carries a terminal human verdict (accepted or
# rejected) cannot be edited again in this phase: corrections to a
# resolved field require a new review cycle, which is a deliberate
# workflow boundary, not an oversight. CORRECTED is deliberately absent:
# a correction may be superseded by a better correction, and each keeps
# only the machine value in original_value_text.
RESOLVED_STATUSES: tuple[FieldReviewStatus, ...] = (
    FieldReviewStatus.ACCEPTED,
    FieldReviewStatus.REJECTED,
)

# The document statuses under which a field may still be decided. This is
# the same pair approval.py gates its verdicts on, imported here as the
# review surface's own statement of it: the two services must agree, and
# each says so at its own boundary.
REVIEWABLE_STATUSES: tuple[DocumentStatus, ...] = (
    DocumentStatus.NEEDS_REVIEW,
    DocumentStatus.READY_FOR_REVIEW,
)


def _as_uuid(value: str) -> uuid.UUID:
    """Coerce a path-parameter id to UUID (the DB column binds UUID objects)."""
    return value if isinstance(value, uuid.UUID) else uuid.UUID(str(value))


def load_latest_job_fields(
    db: Session, user: User, document_id: str
) -> tuple[Document, ExtractionJob | None, list[ExtractedField]]:
    """Resolve the org-scoped document, its latest job, and that job's fields.

    THE shared selector for "what did extraction produce for this
    document": the review read path (``list_document_fields``) and the
    export builder (``generate_export``) both call this one function, so
    the two populations cannot drift — the export is by construction a
    projection of what the reviewer saw. Scoping rule: fields belong to
    the LATEST job (re-extraction appends a new job's rows rather than
    overwriting the old ones; an unscoped query would interleave the old
    verdicts with the new machine values), resolved as newest
    ``created_at`` with ``id`` as the tie-breaker so two jobs stamped in
    one transaction still order deterministically.

    Args:
        db: The request-scoped session.
        user: The authenticated reader.
        document_id: Path parameter document id.

    Returns:
        ``(document, latest_job, fields)`` — ``latest_job`` is None when
        nothing has been extracted yet, and ``fields`` is alphabetical by
        field_key so the review UI renders a stable order across polls.

    Raises:
        NotFoundException: Document absent or outside the caller's org
            (a 403 would confirm the document exists in another tenant).
    """
    document = db.execute(
        select(Document).where(
            Document.id == _as_uuid(document_id),
            Document.organization_id == user.organization_id,
        )
    ).scalar_one_or_none()
    if document is None:
        raise NotFoundException(details={"document_id": str(document_id)})

    latest_job = db.execute(
        select(ExtractionJob)
        .where(ExtractionJob.document_id == document.id)
        .order_by(ExtractionJob.created_at.desc(), ExtractionJob.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    if latest_job is None:
        return document, None, []

    fields = list(
        db.execute(
            select(ExtractedField)
            .where(ExtractedField.job_id == latest_job.id)
            .order_by(ExtractedField.field_key)
        ).scalars()
    )
    return document, latest_job, fields


def list_document_fields(db: Session, user: User, document_id: str) -> list[ExtractedField]:
    """Return the latest job's extracted fields, ordered by field_key.

    Ownership is the organization match, and a foreign document is a 404
    (same convention as every org-scoped read here): a 403 would confirm
    the document exists in another tenant.

    Fields are scoped to the LATEST job (newest created_at): re-extraction
    appends a new job's rows rather than overwriting the old ones, so an
    unscoped query would show a re-extracted document twice — the old
    verdicts and the new machine values interleaved. The latest job owns
    what the reviewer sees; earlier runs stay in the table for the audit
    history they already are.

    Args:
        db: The request-scoped session.
        user: The authenticated reader.
        document_id: Path parameter document id.

    Returns:
        The latest job's fields for the document, alphabetical by
        field_key so the review UI renders a stable order across polls.

    Raises:
        NotFoundException: Document absent or outside the caller's org.
    """
    _, _, fields = load_latest_job_fields(db, user, document_id)
    return fields


def _load_field_for_update_or_404(db: Session, user: User, field_id: str) -> ExtractedField:
    """Load one field row locked (FOR UPDATE) and verify ownership.

    Shared by correct/accept/reject/revert because the sequence is
    identical: lock the row, verify the org through the field's own
    organization_id (the column exists on the row; no join needed), 404
    when absent. The lock is taken on the SELECT so the state check below
    it reads a row no concurrent transaction can be simultaneously
    editing.
    """
    field = db.execute(
        select(ExtractedField)
        .where(
            ExtractedField.id == _as_uuid(field_id),
            ExtractedField.organization_id == user.organization_id,
        )
        .with_for_update()
    ).scalar_one_or_none()
    if field is None:
        raise NotFoundException(details={"field_id": str(field_id)})
    return field


def _ensure_document_reviewable(db: Session, field: ExtractedField) -> None:
    """Raise VERDICT_CLOSED unless the field's document is reviewable.

    The document row is read inside the caller's FOR UPDATE scope on the
    field, so the verdict check and the field edit serialize against any
    concurrent approval: an approve racing a field edit either sees the
    edit's committed state or makes the edit see VERDICT_CLOSED — never
    both landing silently.
    """
    document = db.get(Document, field.document_id)
    if document is None or document.status not in REVIEWABLE_STATUSES:
        raise VerdictClosedException(
            details={
                "document_id": str(field.document_id),
                "document_status": document.status if document is not None else None,
            }
        )


def _record_review(
    db: Session,
    user: User,
    field: ExtractedField,
    action: str,
    previous_value: dict[str, str | None] | None,
    new_value: dict[str, str | None] | None,
    reason: str | None,
) -> None:
    """Write the ReviewAction and audit rows for one field decision.

    Both rows are flushed in the caller's transaction: the decision, its
    before/after record, and its audit entry commit atomically.
    """
    db.add(
        ReviewAction(
            organization_id=field.organization_id,
            document_id=field.document_id,
            field_id=field.id,
            user_id=user.id,
            action=action,
            previous_value=previous_value,
            new_value=new_value,
            reason=reason,
        )
    )
    db.flush()
    write_audit_log(
        db,
        user,
        action=f"field.{action}",
        entity_type="extracted_field",
        entity_id=str(field.id),
        metadata={
            "field_key": field.field_key,
            "document_id": str(field.document_id),
            "old_value": previous_value,
            "new_value": new_value,
            "reason": reason,
        },
    )


def correct_field(
    db: Session, user: User, field_id: str, new_value: str, reason: str | None = None
) -> ExtractedField:
    """Correct a reviewable field's value, preserving the machine original.

    The first edit copies the pipeline's value into ``original_value_text``
    before overwriting ``value_text``; a later correction (Phase 11.7)
    only updates the human value, so the preserved original is always the
    machine value, never a human intermediate.

    Args:
        db: The request-scoped session (caller owns commit/rollback).
        user: The reviewer performing the correction.
        field_id: Path parameter field id.
        new_value: The reviewer's replacement text value.
        reason: Optional explanation recorded with the action.

    Returns:
        The updated field row.

    Raises:
        NotFoundException: Field absent or outside the caller's org.
        VerdictClosedException: Document's verdict is closed.
        ValidationException: Field already accepted or rejected.
    """
    field = _load_field_for_update_or_404(db, user, field_id)
    _ensure_document_reviewable(db, field)
    if field.review_status in RESOLVED_STATUSES:
        raise ValidationException(details={"reason": "field_already_resolved"})

    old_value = field.value_text
    # Only the FIRST correction preserves the machine value; a later
    # correction updates the human value while the original stays the
    # machine's, so the row always holds what the pipeline said.
    if field.review_status != FieldReviewStatus.CORRECTED:
        field.original_value_text = old_value
    field.value_text = new_value
    field.review_status = FieldReviewStatus.CORRECTED
    field.reviewed_by = user.id
    field.reviewed_at = datetime.datetime.now(tz=datetime.UTC)

    _record_review(
        db,
        user,
        field,
        action="corrected",
        previous_value={"value_text": old_value},
        new_value={"value_text": new_value},
        reason=reason,
    )
    return field


def accept_field(db: Session, user: User, field_id: str) -> ExtractedField:
    """Accept a field's current value: the machine's, or the corrected one.

    Acceptance is the reviewer saying "this value is right": on a pending
    field that endorses the machine value; on a corrected field (Phase
    11.7) it endorses the human replacement and closes the correction.
    An accepted field is read-only until a new correction reopens it.

    Args:
        db: The request-scoped session (caller owns commit/rollback).
        user: The reviewer performing the acceptance.
        field_id: Path parameter field id.

    Returns:
        The updated field row.

    Raises:
        NotFoundException: Field absent or outside the caller's org.
        VerdictClosedException: Document's verdict is closed.
        ValidationException: Field is already accepted or rejected.
    """
    field = _load_field_for_update_or_404(db, user, field_id)
    _ensure_document_reviewable(db, field)
    if field.review_status in RESOLVED_STATUSES:
        raise ValidationException(details={"reason": "field_not_pending_or_corrected"})

    field.review_status = FieldReviewStatus.ACCEPTED
    field.reviewed_by = user.id
    field.reviewed_at = datetime.datetime.now(tz=datetime.UTC)

    _record_review(
        db,
        user,
        field,
        action="accepted",
        previous_value=None,
        new_value=None,
        reason=None,
    )
    return field


def reject_field(
    db: Session, user: User, field_id: str, reason: str | None = None
) -> ExtractedField:
    """Reject a reviewable field: clear its value, preserve the machine original.

    A rejected field exports no value, but the machine's attempt is kept
    in ``original_value_text`` — the reviewer saw something, decided it was
    wrong, and the record of what it was stays queryable for extraction
    quality analysis. All typed value columns are cleared so a rejected
    field cannot leak a stale number/date/json into an export. The only
    way out of ``rejected`` is revert_field (Phase 11.7), which restores
    the machine value and returns the field to ``pending``.

    Args:
        db: The request-scoped session (caller owns commit/rollback).
        user: The reviewer performing the rejection.
        field_id: Path parameter field id.
        reason: Optional explanation recorded with the action.

    Returns:
        The updated field row.

    Raises:
        NotFoundException: Field absent or outside the caller's org.
        VerdictClosedException: Document's verdict is closed.
        ValidationException: Field is already accepted or rejected.
    """
    field = _load_field_for_update_or_404(db, user, field_id)
    _ensure_document_reviewable(db, field)
    if field.review_status in RESOLVED_STATUSES:
        raise ValidationException(details={"reason": "field_already_resolved"})

    old_value = field.value_text
    field.original_value_text = old_value
    field.value_text = None
    field.value_number = None
    field.value_json = None
    field.review_status = FieldReviewStatus.REJECTED
    field.reviewed_by = user.id
    field.reviewed_at = datetime.datetime.now(tz=datetime.UTC)

    _record_review(
        db,
        user,
        field,
        action="rejected",
        previous_value={"value_text": old_value},
        new_value={"value_text": None},
        reason=reason,
    )
    return field


def revert_field(db: Session, user: User, field_id: str) -> ExtractedField:
    """Revert a rejected field to its machine value and pending status.

    Rejection cleared the value and kept the machine's attempt in
    ``original_value_text``; revert is the reverse half of that pair —
    the restored value IS the preserved original, so nothing is invented
    and nothing is lost. ``original_value_text`` is cleared alongside:
    after the revert the machine value sits in ``value_text`` again, and
    a second preserved copy would be a lie about provenance (the field is
    pending, no human edit has happened yet).

    Allowed only from ``rejected``: an accepted or corrected field has a
    human-endorsed value, and un-doing THAT decision is a new correction
    (which itself preserves the machine original), not a revert. The
    document must still be reviewable — the same verdict gate as every
    other mutation.

    Args:
        db: The request-scoped session (caller owns commit/rollback).
        user: The reviewer performing the revert.
        field_id: Path parameter field id.

    Returns:
        The updated field row (status=pending, machine value restored).

    Raises:
        NotFoundException: Field absent or outside the caller's org.
        VerdictClosedException: Document's verdict is closed.
        ValidationException: Field is not rejected.
    """
    field = _load_field_for_update_or_404(db, user, field_id)
    _ensure_document_reviewable(db, field)
    if field.review_status != FieldReviewStatus.REJECTED:
        raise ValidationException(details={"reason": "field_not_rejected"})

    old_value = field.value_text
    restored_value = field.original_value_text
    field.value_text = restored_value
    field.original_value_text = None
    field.review_status = FieldReviewStatus.PENDING
    field.reviewed_by = None
    field.reviewed_at = None

    _record_review(
        db,
        user,
        field,
        action="reverted",
        previous_value={"value_text": old_value},
        new_value={"value_text": restored_value},
        reason=None,
    )
    return field
