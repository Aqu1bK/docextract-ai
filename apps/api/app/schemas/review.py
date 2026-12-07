# docextract-ai/apps/api/app/schemas/review.py

"""Request/response models for the field review endpoints.

The review wire contract: one response shape for a field (everything a
reviewer needs to decide — value, confidence, evidence, and both review
statuses), and small request bodies carrying only the human's input. The
response serializes straight from the ORM row via ``from_attributes``.
"""

import datetime
import decimal
import json
import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, computed_field

from app.domain.enums import FieldReviewStatus


class FieldOut(BaseModel):
    """The public view of one extracted field row.

    ``original_value_text`` and ``review_status`` together answer the
    reviewer's two questions: what did the machine say, and where does
    this value stand in the review lifecycle? ``display_value`` answers
    the UI's one question — what string do I render? — by coalescing the
    typed columns, so a value that only exists in ``value_number`` or
    ``value_date`` is still shown instead of "(no value)".
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    field_key: str
    field_label: str
    value_text: str | None
    value_number: decimal.Decimal | None
    value_date: datetime.date | None
    value_json: dict[str, Any] | None
    confidence: decimal.Decimal
    source: str
    page_number: int | None
    evidence_span: str | None
    review_status: FieldReviewStatus
    original_value_text: str | None
    is_required: bool

    @computed_field  # type: ignore[prop-decorator]
    @property
    def display_value(self) -> str | None:
        """Coalesce typed columns into a single display string.

        The review UI needs one value to show. This property picks the
        first non-null typed column and formats it for display: text
        first (what the reviewer sees/edits), then number (formatted
        without locale), then date (ISO format), then JSON (serialized).
        A rejected field (all nulls) returns None, which the UI renders
        as "(no value)".
        """
        if self.value_text is not None:
            return self.value_text
        if self.value_number is not None:
            return str(self.value_number)
        if self.value_date is not None:
            return self.value_date.isoformat()
        if self.value_json is not None:
            return json.dumps(self.value_json)
        return None


class CorrectFieldRequest(BaseModel):
    """What a reviewer sends to correct one field's value.

    ``reason`` is optional but recorded when present: six months later,
    an auditor reads corrections by reason, not by row id.
    """

    value: str = Field(max_length=10_000)
    reason: str | None = Field(default=None, max_length=2_000)


class RejectFieldRequest(BaseModel):
    """What a reviewer sends to reject one field.

    The value is not sent and cannot be: rejection clears it, so the only
    human input that matters is why.
    """

    reason: str | None = Field(default=None, max_length=2_000)


class RejectDocumentRequest(BaseModel):
    """What a reviewer sends to reject a whole document.

    Same shape as a field rejection: the verdict needs no value, only a
    reason for the audit trail.
    """

    reason: str | None = Field(default=None, max_length=2_000)
