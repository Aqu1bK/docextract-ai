# docextract-ai/apps/api/tests/test_persistence.py

"""Unit tests for the persistence seam's typed value routing (Phase 10.5).

``_column_value`` is the boundary where an LLM's values become typed DB
columns: dates to ``value_date``, numeric and monetary strings to
``value_number``, boolean words and everything else stay ``value_text``.
The tests pin each ADR-006 routing rule — including the failure paths
("NaN", "Infinity", non-numeric text) that must fall through to text —
and the pre-existing runtime-type branches they extend.

The file also carries the required-field schema contract (the
document-type schema and its persistence stamping) — see the section
below the routing tests.
"""

import datetime
import decimal
import uuid

from sqlalchemy import select

from app.config import get_settings
from app.db.models import Document, ExtractedField, ExtractionJob
from app.domain.enums import DocumentStatus
from app.domain.field_schema import required_field_keys
from app.schemas.extraction import DocumentTypePrediction, ExtractionResult
from app.schemas.extraction import ExtractedField as FieldDTO
from app.workers.persistence import _column_value, persist_extraction_results


class TestColumnValueRuntimeTypes:
    """The pre-existing runtime-type branches stay intact."""

    def test_bool_stays_text(self) -> None:
        """bool is never 1/0: the typed columns keep it honest as text."""
        assert _column_value(True) == {"value_text": "True"}

    def test_int_routes_to_number(self) -> None:
        assert _column_value(1086) == {"value_number": decimal.Decimal("1086")}

    def test_float_routes_to_number(self) -> None:
        assert _column_value(17.4) == {"value_number": decimal.Decimal("17.4")}

    def test_dict_routes_to_json(self) -> None:
        assert _column_value({"k": "v"}) == {"value_json": {"k": "v"}}

    def test_none_stays_all_none(self) -> None:
        """A valueless field is a field a reviewer fills, not a zero."""
        assert _column_value(None) == {}


class TestColumnValueStringParsing:
    """ADR-006: date/monetary/numeric strings route to typed columns."""

    def test_plain_numeric_string_routes_to_number(self) -> None:
        assert _column_value("1086") == {"value_number": decimal.Decimal("1086")}

    def test_decimal_numeric_string_routes_to_number(self) -> None:
        assert _column_value("17.4") == {"value_number": decimal.Decimal("17.4")}

    def test_negative_numeric_string_routes_to_number(self) -> None:
        assert _column_value("-42") == {"value_number": decimal.Decimal("-42")}

    def test_thousands_separated_number_routes_to_number(self) -> None:
        assert _column_value("1,250.50") == {"value_number": decimal.Decimal("1250.50")}

    def test_monetary_symbols_are_stripped_to_number(self) -> None:
        """₹1086, $1,250.50, € 99.99, ₹ 17.4 all carry numeric values."""
        assert _column_value("₹1086") == {"value_number": decimal.Decimal("1086")}
        assert _column_value("$1,250.50") == {"value_number": decimal.Decimal("1250.50")}
        assert _column_value("€ 99.99") == {"value_number": decimal.Decimal("99.99")}
        assert _column_value("₹ 17.4") == {"value_number": decimal.Decimal("17.4")}

    def test_iso_date_routes_to_value_date(self) -> None:
        assert _column_value("2026-06-01") == {"value_date": datetime.date(2026, 6, 1)}

    def test_dayfirst_slash_date_routes_to_value_date(self) -> None:
        assert _column_value("01/06/2026") == {"value_date": datetime.date(2026, 6, 1)}

    def test_dayfirst_dash_date_routes_to_value_date(self) -> None:
        assert _column_value("06-01-2026") == {"value_date": datetime.date(2026, 1, 6)}

    def test_written_date_routes_to_value_date(self) -> None:
        assert _column_value("1 Jun 2026") == {"value_date": datetime.date(2026, 6, 1)}

    def test_boolean_words_stay_text(self) -> None:
        """PAID/UNPAID/true/false are the document's vocabulary, not 1/0."""
        for word in ("PAID", "UNPAID", "true", "false"):
            assert _column_value(word) == {"value_text": word}

    def test_plain_text_stays_text(self) -> None:
        assert _column_value("INV-2026-001") == {"value_text": "INV-2026-001"}

    def test_nan_and_infinity_stay_text(self) -> None:
        """Decimal would happily construct them; they are not amounts."""
        assert _column_value("NaN") == {"value_text": "NaN"}
        assert _column_value("Infinity") == {"value_text": "Infinity"}


# ---------------------------------------------------------------------------
# The required-field schema (document-type contract), applied at persistence.
#
# Required-ness is a property of the document type, not the provider: the
# schema lives in app/domain/field_schema.py and persist_extraction_results
# stamps it onto every row. These tests pin the contract three ways: the
# alias sets themselves, the stamping (vision rows included — the gap that
# let an all-pending vision invoice approve), and the approval gate a
# reviewer actually hits (the all-high-confidence pending invoice cannot
# be approved until its required fields are resolved).
# ---------------------------------------------------------------------------

VISION_EMAIL = "vision-reviewer@t.dev"


def _vision_field(key: str, value: object, confidence: float = 0.95) -> FieldDTO:
    """A vision-extracted field DTO: high confidence, the model's own key."""
    return FieldDTO(
        key=key,
        label=key.replace("_", " ").title(),
        value=value,
        confidence=confidence,
        page_number=1,
        evidence_span=None,
        source="vision_llm",
    )


def _vision_invoice_result(document_id: uuid.UUID) -> ExtractionResult:
    """An all-high-confidence pending vision invoice, the live gap's shape.

    Required-schema keys (bill_number / grand_total / due_date /
    vendor_name — one alias per required role) sit beside an optional one
    (company_email) — every field 0.95, none resolved, so only the
    required-field blockers may hold approval back.
    """
    return ExtractionResult(
        document_id=str(document_id),
        fields=[
            _vision_field("bill_number", "INV/2026/0091"),
            _vision_field("grand_total", "4120.50"),
            _vision_field("due_date", "2026-01-15"),
            _vision_field("vendor_name", "Nordwind GmbH"),
            _vision_field("company_email", "accounts@nordwind.example"),
        ],
        tables=[],
        document_type_prediction=DocumentTypePrediction(type="invoice", confidence=0.95),
        processing_time_seconds=0.1,
        metadata={"mode": "vision_llm"},
    )


class TestRequiredFieldSchema:
    """The document-type contract's alias sets."""

    def test_invoice_required_keys_cover_every_role_alias(self) -> None:
        """Identifier, total, date, and vendor aliases are all required."""
        keys = required_field_keys("invoice")
        assert {"invoice_number", "bill_number", "bill_no"} <= keys
        assert {"invoice_total", "total_amount", "grand_total"} <= keys
        assert {"due_date", "invoice_date", "bill_date"} <= keys

    def test_optional_keys_are_not_required(self) -> None:
        """Keys outside the alias sets stay optional (company_email, cgst)."""
        keys = required_field_keys("invoice")
        assert "company_email" not in keys
        assert "cgst" not in keys
        assert "amount_in_words" not in keys
        assert "vendor_name" not in keys  # ADR-007: optional, not contract-required

    def test_unknown_and_none_types_fall_back_to_invoice(self) -> None:
        """An unrecognized type keeps the gate strict — never disables it."""
        assert required_field_keys(None) == required_field_keys("invoice")
        assert required_field_keys("unknown") == required_field_keys("invoice")
        assert required_field_keys("mysterious_form") == required_field_keys("invoice")


class TestPersistenceStampsRequiredFields:
    """persist_extraction_results stamps the schema onto every provider's rows."""

    def test_vision_rows_carry_required_schema(
        self, client_with_db, seed_document_with_fields, db_session
    ) -> None:
        """The vision gap, closed: schema keys required, others not.

        Before this contract the persistence path stamped
        ``is_required=False`` unconditionally, so no vision row could ever
        block approval on a missing required value.
        """
        document = seed_document_with_fields(email=VISION_EMAIL)
        job = db_session.execute(
            select(ExtractionJob).where(ExtractionJob.document_id == document.id)
        ).scalar_one()

        persist_extraction_results(
            db_session, job, document, _vision_invoice_result(document.id), get_settings()
        )
        db_session.flush()

        rows = {
            row.field_key: row
            for row in db_session.execute(
                select(ExtractedField).where(ExtractedField.job_id == job.id)
            ).scalars()
        }
        assert rows["bill_number"].is_required is True
        assert rows["grand_total"].is_required is True
        assert rows["due_date"].is_required is True
        assert rows["company_email"].is_required is False
        assert rows["vendor_name"].is_required is False  # ADR-007: optional

    def test_without_prediction_the_document_type_is_the_fallback(
        self, client_with_db, seed_document_with_fields, db_session
    ) -> None:
        """A re-extract without a prediction inherits the document's type."""
        document = seed_document_with_fields(email=VISION_EMAIL)
        document.document_type = "invoice"
        db_session.flush()
        job = db_session.execute(
            select(ExtractionJob).where(ExtractionJob.document_id == document.id)
        ).scalar_one()

        result = _vision_invoice_result(document.id)
        result.document_type_prediction = None
        persist_extraction_results(db_session, job, document, result, get_settings())
        db_session.flush()

        rows = {
            row.field_key: row
            for row in db_session.execute(
                select(ExtractedField).where(ExtractedField.job_id == job.id)
            ).scalars()
        }
        assert rows["bill_number"].is_required is True


class TestVisionApprovalGate:
    """The reviewer-facing contract: required vision fields block approval."""

    def test_high_confidence_pending_invoice_cannot_approve_until_required_resolved(
        self, client_with_db, create_test_token, seed_document_with_fields, db_session
    ) -> None:
        """All-0.95 pending vision invoice: blocked, then approvable.

        Every field is pending at 0.95 — above CONFIDENCE_THRESHOLD, so
        the low-confidence blocker is silent — yet the document must not
        approve while its required fields (bill_number, grand_total,
        due_date) are unresolved. Resolving exactly those (the optional
        company_email stays pending) clears the gate.
        """
        headers = {"Authorization": f"Bearer {create_test_token(VISION_EMAIL)}"}
        document = seed_document_with_fields(email=VISION_EMAIL)
        job = db_session.execute(
            select(ExtractionJob).where(ExtractionJob.document_id == document.id)
        ).scalar_one()
        persist_extraction_results(
            db_session, job, document, _vision_invoice_result(document.id), get_settings()
        )
        db_session.flush()
        db_session.expire_all()

        blocked = client_with_db.post(
            f"/api/v1/review/documents/{document.id}/approve", headers=headers
        )
        assert blocked.status_code == 409
        assert blocked.json()["error"]["code"] == "APPROVAL_BLOCKED"
        assert "required_fields_unresolved" in blocked.json()["error"]["details"]["blockers"]

        required_ids = (
            db_session.execute(
                select(ExtractedField.id).where(
                    ExtractedField.document_id == document.id,
                    ExtractedField.is_required.is_(True),
                )
            )
            .scalars()
            .all()
        )
        assert len(required_ids) == 3  # bill_number, grand_total, due_date
        for field_id in required_ids:
            resp = client_with_db.post(f"/api/v1/review/fields/{field_id}/accept", headers=headers)
            assert resp.status_code == 200

        approved = client_with_db.post(
            f"/api/v1/review/documents/{document.id}/approve", headers=headers
        )
        assert approved.status_code == 200

        db_session.expire_all()
        final = db_session.get(Document, document.id)
        assert final.status == DocumentStatus.APPROVED
        # The optional field stays pending inside an approved document:
        # the verdict certified the population, not each row.
        pending = (
            db_session.execute(
                select(ExtractedField).where(
                    ExtractedField.document_id == document.id,
                    ExtractedField.review_status == "PENDING",
                )
            )
            .scalars()
            .all()
        )
        assert sorted(f.field_key for f in pending) == ["company_email", "vendor_name"]


# ---------------------------------------------------------------------------
# The schema audited against the VISION PROVIDER'S OWN vocabulary.
#
# The contract tests above use mock/light-shaped names (due_date,
# invoice_total). The live vision export that proved the date-key gap
# (document a63894ff-faf0-43d8-9533-6fd64012d968, field_key "date" with
# is_required false while bill_number/grand_total stamped true) emitted
# an entirely different vocabulary. New vision aliases enter the schema
# from THIS list — the provider's actual output — never from imagination.
# ---------------------------------------------------------------------------

#: (field_key, value) pairs exactly as the live vision export emitted them.
LIVE_VISION_EXPORT_KEYS: tuple[tuple[str, object], ...] = (
    ("bill_number", "INV-1042"),
    ("grand_total", 870.0),
    ("date", "2026-12-29"),
    ("item_total", 790.0),
    ("subtotal", 790.0),
    ("paid_amount", 870.0),
    ("customer_name", "Walk-in"),
    ("customer_contact", "9876543210"),
    ("staff_name", "Ravi"),
    ("time", "18:42"),
    ("payment_method", "UPI"),
    ("bill_status", "PAID"),
    ("created_by", "Ravi"),
    ("customer_type", "regular"),
    ("cgst", 39.5),
    ("sgst", 39.5),
    ("full_charge", 790.0),
    ("full_charge_tax", 40.5),
    ("amount_in_words", "Eight Hundred Seventy Rupees Only"),
)


class TestLiveVisionExportVocabulary:
    """Required stamping against the vision provider's real key names."""

    def test_live_vision_keys_stamp_required_and_block_approval(
        self, client_with_db, create_test_token, seed_document_with_fields, db_session
    ) -> None:
        """bill_number/grand_total/date stamp required; the rest stay optional.

        The approval-gate half replays the live export's shape: every
        field pending at 0.95, so only the required-field blocker can
        hold the document back — and it must hold until bill_number,
        grand_total, AND the bare ``date`` key are resolved.
        """
        headers = {"Authorization": f"Bearer {create_test_token(VISION_EMAIL)}"}
        document = seed_document_with_fields(email=VISION_EMAIL)
        job = db_session.execute(
            select(ExtractionJob).where(ExtractionJob.document_id == document.id)
        ).scalar_one()
        result = ExtractionResult(
            document_id=str(document.id),
            fields=[_vision_field(key, value) for key, value in LIVE_VISION_EXPORT_KEYS],
            tables=[],
            document_type_prediction=DocumentTypePrediction(type="invoice", confidence=0.95),
            processing_time_seconds=0.1,
            metadata={"mode": "vision_llm", "source": "live export a63894ff"},
        )
        persist_extraction_results(db_session, job, document, result, get_settings())
        db_session.flush()
        db_session.expire_all()

        rows = {
            row.field_key: row
            for row in db_session.execute(
                select(ExtractedField).where(ExtractedField.job_id == job.id)
            ).scalars()
        }
        # The roles the invoice contract cannot lose — stamped from the
        # vision provider's own names.
        assert rows["bill_number"].is_required is True
        assert rows["grand_total"].is_required is True
        assert rows["date"].is_required is True
        # The audited-optional majority: partial totals, party/tax/detail
        # keys that legitimate invoices may simply not carry.
        for key in (
            "item_total",
            "subtotal",
            "paid_amount",
            "customer_name",
            "customer_contact",
            "staff_name",
            "time",
            "payment_method",
            "bill_status",
            "created_by",
            "customer_type",
            "cgst",
            "sgst",
            "full_charge",
            "full_charge_tax",
            "amount_in_words",
        ):
            assert rows[key].is_required is False, key

        blocked = client_with_db.post(
            f"/api/v1/review/documents/{document.id}/approve", headers=headers
        )
        assert blocked.status_code == 409
        assert blocked.json()["error"]["code"] == "APPROVAL_BLOCKED"
        # The three required rows are all pending: the unresolved blocker
        # fires (ADR-007 removed the vendor role, so no missing-role
        # blocker applies to this vocabulary).
        assert blocked.json()["error"]["details"]["blockers"] == ["required_fields_unresolved"]

        required_rows = (
            db_session.execute(
                select(ExtractedField.field_key).where(
                    ExtractedField.document_id == document.id,
                    ExtractedField.is_required.is_(True),
                )
            )
            .scalars()
            .all()
        )
        assert set(required_rows) == {"bill_number", "grand_total", "date"}

        for key in ("bill_number", "grand_total", "date"):
            field_id = db_session.execute(
                select(ExtractedField.id).where(
                    ExtractedField.document_id == document.id,
                    ExtractedField.field_key == key,
                )
            ).scalar_one()
            resp = client_with_db.post(f"/api/v1/review/fields/{field_id}/accept", headers=headers)
            assert resp.status_code == 200

        # Every contracted role is carried and resolved: the document
        # approves. The optional keys stay pending inside the approved
        # population — the verdict certified the population, not each row.
        approved = client_with_db.post(
            f"/api/v1/review/documents/{document.id}/approve", headers=headers
        )
        assert approved.status_code == 200
        db_session.expire_all()
        final = db_session.get(Document, document.id)
        assert final.status == DocumentStatus.APPROVED
        optional_pending = (
            db_session.execute(
                select(ExtractedField.field_key).where(
                    ExtractedField.document_id == document.id,
                    ExtractedField.review_status == "PENDING",
                )
            )
            .scalars()
            .all()
        )
        assert sorted(optional_pending) == sorted(
            [
                "item_total",
                "subtotal",
                "paid_amount",
                "customer_name",
                "customer_contact",
                "staff_name",
                "time",
                "payment_method",
                "bill_status",
                "created_by",
                "customer_type",
                "cgst",
                "sgst",
                "full_charge",
                "full_charge_tax",
                "amount_in_words",
            ]
        )
