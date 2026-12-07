# docextract-ai/apps/api/tests/test_field_display_value.py

"""FieldOut.display_value: one coalesced string for the review UI.

Phase 3 split one value across the typed columns
(``value_text``/``value_number``/``value_date``/``value_json``), and
typed routing (ADR-006) sends dates and amounts to their typed columns
— which left the review UI reading only ``value_text`` and rendering
"(no value)" for a field whose value lives in a typed column. These
tests pin the coalescence the UI now depends on: text first (what the
reviewer sees and edits), then number, then date, then JSON, and None
only for a field with no value at all.
"""

import datetime
import decimal
import uuid
from typing import Any

from app.domain.enums import FieldReviewStatus
from app.schemas.review import FieldOut


def make_field(**overrides: Any) -> FieldOut:
    """Return one minimal FieldOut, with any column overridden."""
    defaults: dict[str, Any] = {
        "id": uuid.uuid4(),
        "field_key": "bill_date",
        "field_label": "Date",
        "value_text": None,
        "value_number": None,
        "value_date": None,
        "value_json": None,
        "confidence": decimal.Decimal("0.90"),
        "source": "vision_llm",
        "page_number": 1,
        "evidence_span": "01/06/2026",
        "review_status": FieldReviewStatus.PENDING,
        "original_value_text": None,
        "is_required": False,
    }
    defaults.update(overrides)
    return FieldOut(**defaults)


def test_date_only_field_displays_iso_date() -> None:
    """The real-invoice case: bill_date routed to value_date, text null."""
    field = make_field(value_date=datetime.date(2026, 6, 1))
    assert field.display_value == "2026-06-01"


def test_number_only_field_displays_number() -> None:
    """The real-invoice case: a contact number routed to value_number."""
    field = make_field(
        field_key="billing_contact_number",
        field_label="Contact",
        value_number=decimal.Decimal(9999999998),
    )
    assert field.display_value == "9999999998"
    # str(Decimal) keeps the stored scale: the reviewer sees 17.40, not 17.4.
    assert make_field(value_number=decimal.Decimal("17.40")).display_value == "17.40"


def test_text_wins_when_present() -> None:
    """A corrected field shows the human's text over the stale typed column.

    Correcting sets value_text while the typed column keeps the
    machine's value; the reviewer must see what they typed, not the
    old machine number — text goes first on purpose.
    """
    field = make_field(
        value_text="one thousand and eighty six",
        value_number=decimal.Decimal(1086),
    )
    assert field.display_value == "one thousand and eighty six"


def test_json_only_field_displays_serialized_json() -> None:
    """A dict value serializes for display instead of vanishing."""
    field = make_field(
        field_key="line_items", field_label="Items", value_json={"qty": 2, "sku": "SKU-1"}
    )
    assert field.display_value == '{"qty": 2, "sku": "SKU-1"}'


def test_rejected_field_displays_none() -> None:
    """All columns null (a rejected field) → None → the UI's "(no value)"."""
    field = make_field(review_status=FieldReviewStatus.REJECTED)
    assert field.display_value is None


def test_display_value_serializes_with_the_model() -> None:
    """The computed field rides the API response, not just the instance."""
    field = make_field(value_date=datetime.date(2026, 6, 1))
    assert field.model_dump()["display_value"] == "2026-06-01"
