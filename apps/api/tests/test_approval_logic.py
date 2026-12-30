# docextract-ai/apps/api/tests/test_approval_logic.py

"""Approval logic tests: the gate between review and export.

Approval is the last human decision before data leaves the platform, so
its blocking conditions get their own file: all-required-resolved, every
required role carried by at least one field, no-low-confidence-pending,
and the audit row the approval writes. Every test drives the real
endpoint through ``client_with_db`` after resolving the seeded fields
exactly as a reviewer would.
"""

import decimal

import pytest
from sqlalchemy import select

from app.db.models import AuditLog, Document, ExtractedField, ExtractionJob
from app.domain.enums import DocumentStatus, FieldReviewStatus
from app.services.approval import check_approval_eligibility

pytestmark = [pytest.mark.usefixtures("storage_override")]

REVIEWER_ROLES = ["reviewer"]


def _headers(token: str) -> dict[str, str]:
    """Authorization header carrying a minted JWT."""
    return {"Authorization": f"Bearer {token}"}


def _field_id(db_session, document_id: object, key: str) -> str:
    """Look one seeded field's id up by key."""
    field = db_session.execute(
        select(ExtractedField).where(
            ExtractedField.document_id == document_id,
            ExtractedField.field_key == key,
        )
    ).scalar_one()
    return str(field.id)


def _resolve_all_fields(
    client_with_db, create_test_token, db_session, document, email: str
) -> None:
    """Resolve every seeded field: correct, accept, and reject in turn.

    The low-confidence required field is corrected (resolving both its
    requiredness and its confidence flag), the high-confidence required
    field accepted, and the optional low-confidence field rejected —
    which clears it from the low-confidence-pending check by status.
    """
    total_id = _field_id(db_session, document.id, "invoice_total")
    number_id = _field_id(db_session, document.id, "invoice_number")
    note_id = _field_id(db_session, document.id, "vendor_note")

    resp = client_with_db.patch(
        f"/api/v1/review/fields/{total_id}",
        json={"value": "1299.00", "reason": "OCR misread"},
        headers=_headers(create_test_token(email)),
    )
    assert resp.status_code == 200
    resp = client_with_db.post(
        f"/api/v1/review/fields/{number_id}/accept",
        headers=_headers(create_test_token(email)),
    )
    assert resp.status_code == 200
    resp = client_with_db.post(
        f"/api/v1/review/fields/{note_id}/reject",
        json={"reason": "not applicable"},
        headers=_headers(create_test_token(email)),
    )
    assert resp.status_code == 200


class TestApproveDocument:
    """POST /documents/{id}/approve."""

    def test_approve_document_all_fields_resolved(
        self,
        client_with_db,
        create_test_token,
        seed_test_user,
        seed_document_with_fields,
        db_session,
    ) -> None:
        """Every field resolved: approval succeeds and status flips."""
        document = seed_document_with_fields()
        _resolve_all_fields(
            client_with_db, create_test_token, db_session, document, "reviewer@t.dev"
        )
        resp = client_with_db.post(
            f"/api/v1/review/documents/{document.id}/approve",
            headers=_headers(create_test_token("reviewer@t.dev")),
        )
        assert resp.status_code == 200
        db_session.expire_all()
        refreshed = db_session.get(Document, document.id)
        assert refreshed.status == DocumentStatus.APPROVED

    def test_approve_blocks_on_unresolved_required(
        self,
        client_with_db,
        create_test_token,
        seed_test_user,
        seed_document_with_fields,
        db_session,
    ) -> None:
        """One required field pending: approval is blocked with 409."""
        document = seed_document_with_fields()
        # invoice_number (high confidence, required) accepted; invoice_total
        # (required) deliberately left pending.
        number_id = _field_id(db_session, document.id, "invoice_number")
        resp = client_with_db.post(
            f"/api/v1/review/fields/{number_id}/accept",
            headers=_headers(create_test_token("reviewer@t.dev")),
        )
        assert resp.status_code == 200

        resp = client_with_db.post(
            f"/api/v1/review/documents/{document.id}/approve",
            headers=_headers(create_test_token("reviewer@t.dev")),
        )
        assert resp.status_code == 409
        assert resp.json()["error"]["code"] == "APPROVAL_BLOCKED"
        assert resp.json()["error"]["details"]["blockers"] == ["required_fields_unresolved"]
        db_session.expire_all()
        refreshed = db_session.get(Document, document.id)
        assert refreshed.status == DocumentStatus.NEEDS_REVIEW

    def test_approve_blocks_on_unresolved_low_confidence(
        self,
        client_with_db,
        create_test_token,
        seed_test_user,
        seed_document_with_fields,
        db_session,
    ) -> None:
        """All required fields resolved but a low-confidence field pending: blocked.

        The optional vendor_note field (confidence 0.41 < threshold) is
        still pending while both required fields are resolved, so the
        low-confidence blocker fires — this is exactly the case that
        separates it from the required-fields blocker.
        """
        document = seed_document_with_fields()
        total_id = _field_id(db_session, document.id, "invoice_total")
        number_id = _field_id(db_session, document.id, "invoice_number")
        resp = client_with_db.patch(
            f"/api/v1/review/fields/{total_id}",
            json={"value": "1299.00"},
            headers=_headers(create_test_token("reviewer@t.dev")),
        )
        assert resp.status_code == 200
        resp = client_with_db.post(
            f"/api/v1/review/fields/{number_id}/accept",
            headers=_headers(create_test_token("reviewer@t.dev")),
        )
        assert resp.status_code == 200

        resp = client_with_db.post(
            f"/api/v1/review/documents/{document.id}/approve",
            headers=_headers(create_test_token("reviewer@t.dev")),
        )
        assert resp.status_code == 409
        assert resp.json()["error"]["details"]["blockers"] == ["low_confidence_fields_unresolved"]

    def test_approve_writes_audit_log(
        self,
        client_with_db,
        create_test_token,
        seed_test_user,
        seed_document_with_fields,
        db_session,
    ) -> None:
        """Approval writes its document.approved audit row."""
        document = seed_document_with_fields()
        _resolve_all_fields(
            client_with_db, create_test_token, db_session, document, "reviewer@t.dev"
        )
        resp = client_with_db.post(
            f"/api/v1/review/documents/{document.id}/approve",
            headers=_headers(create_test_token("reviewer@t.dev")),
        )
        assert resp.status_code == 200

        audit_row = db_session.execute(
            select(AuditLog).where(
                AuditLog.entity_type == "document",
                AuditLog.entity_id == str(document.id),
                AuditLog.action == "document.approved",
            )
        ).scalar_one_or_none()
        assert audit_row is not None


class TestRejectDocument:
    """POST /documents/{id}/reject."""

    def test_reject_document_sets_rejected(
        self,
        client_with_db,
        create_test_token,
        seed_test_user,
        seed_document_with_fields,
        db_session,
    ) -> None:
        """Rejection flips document.status to rejected with unresolved fields."""
        document = seed_document_with_fields()
        resp = client_with_db.post(
            f"/api/v1/review/documents/{document.id}/reject",
            json={"reason": "wrong document type"},
            headers=_headers(create_test_token("reviewer@t.dev")),
        )
        assert resp.status_code == 200
        db_session.expire_all()
        refreshed = db_session.get(Document, document.id)
        assert refreshed.status == DocumentStatus.REJECTED
        audit_row = db_session.execute(
            select(AuditLog).where(
                AuditLog.entity_type == "document",
                AuditLog.entity_id == str(document.id),
                AuditLog.action == "document.rejected",
            )
        ).scalar_one_or_none()
        assert audit_row is not None
        assert audit_row.metadata_json["reason"] == "wrong document type"


class TestNotReadyDocument:
    """Approval of a document that never reached review."""

    def test_approve_uploaded_document_fails(
        self,
        client_with_db,
        create_test_token,
        seed_test_user,
        seed_document_with_fields,
        db_session,
    ) -> None:
        """A seeded document flipped to uploaded cannot be approved."""
        document = seed_document_with_fields()
        document.status = DocumentStatus.UPLOADED
        db_session.flush()
        resp = client_with_db.post(
            f"/api/v1/review/documents/{document.id}/approve",
            headers=_headers(create_test_token("reviewer@t.dev")),
        )
        assert resp.status_code == 400
        assert resp.json()["error"]["code"] == "VALIDATION_ERROR"
        assert resp.json()["error"]["details"]["reason"] == "document_not_ready"


class TestFieldResolution:
    """The review service's own state machine rules."""

    def test_accept_twice_rejected(
        self,
        client_with_db,
        create_test_token,
        seed_test_user,
        seed_document_with_fields,
        db_session,
    ) -> None:
        """Accepting an already-accepted field is a 400, not a no-op."""
        document = seed_document_with_fields()
        field_id = _field_id(db_session, document.id, "invoice_number")
        first = client_with_db.post(
            f"/api/v1/review/fields/{field_id}/accept",
            headers=_headers(create_test_token("reviewer@t.dev")),
        )
        assert first.status_code == 200
        second = client_with_db.post(
            f"/api/v1/review/fields/{field_id}/accept",
            headers=_headers(create_test_token("reviewer@t.dev")),
        )
        assert second.status_code == 400
        assert second.json()["error"]["code"] == "VALIDATION_ERROR"
        # Phase 11.7 renamed the rejection reason: a field that is already
        # accepted or corrected is refused with field_not_pending_or_corrected.
        assert second.json()["error"]["details"]["reason"] == "field_not_pending_or_corrected"


class TestMissingRequiredRole:
    """The blocker for required roles NO field carries at all.

    The row-level required_fields_unresolved check can only see rows
    that exist; a document can lack a required ROLE entirely and (before
    this blocker) pass approval silently. Per ADR-007 the required roles
    are identifier / total / date — the vendor role was removed from the
    contract (FR-016 never listed it; a restaurant bill's vendor is the
    letterhead), so these drills use the DATE role.
    """

    def _delete_date_role(self, db_session, document) -> None:
        """Remove every spelling of the date role from the document."""
        for row in db_session.execute(
            select(ExtractedField).where(
                ExtractedField.document_id == document.id,
                ExtractedField.field_key.in_(["date", "due_date", "invoice_date", "bill_date"]),
            )
        ).scalars():
            db_session.delete(row)
        db_session.flush()

    def test_required_field_missing_blocks_until_role_carried(
        self,
        client_with_db,
        create_test_token,
        seed_test_user,
        seed_document_with_fields,
        db_session,
    ) -> None:
        """Deleting the date row blocks approval even with the rest resolved."""
        email = "reviewer@t.dev"
        headers = _headers(create_test_token(email))
        document = seed_document_with_fields()

        _resolve_all_fields(client_with_db, create_test_token, db_session, document, email)

        self._delete_date_role(db_session, document)

        blocked = client_with_db.post(
            f"/api/v1/review/documents/{document.id}/approve", headers=headers
        )
        assert blocked.status_code == 409
        assert blocked.json()["error"]["code"] == "APPROVAL_BLOCKED"
        assert blocked.json()["error"]["details"]["blockers"] == ["required_field_missing"]
        assert blocked.json()["error"]["details"]["missing_required_roles"] == ["date"]

        # Carrying the role again (any alias would do) clears the gate.
        any_row = db_session.execute(
            select(ExtractedField).where(ExtractedField.document_id == document.id).limit(1)
        ).scalar_one()
        restored = ExtractedField(
            organization_id=any_row.organization_id,
            document_id=document.id,
            job_id=any_row.job_id,
            field_key="invoice_date",
            field_label="Invoice Date",
            value_text="2026-01-15",
            confidence=decimal.Decimal("0.9800"),
            source="mock",
            page_number=1,
            review_status=FieldReviewStatus.PENDING,
            is_required=False,
        )
        db_session.add(restored)
        db_session.flush()

        approved = client_with_db.post(
            f"/api/v1/review/documents/{document.id}/approve", headers=headers
        )
        assert approved.status_code == 200
        db_session.expire_all()
        assert db_session.get(Document, document.id).status == DocumentStatus.APPROVED

    def test_vendor_absence_never_blocks(
        self,
        client_with_db,
        create_test_token,
        seed_test_user,
        seed_document_with_fields,
        db_session,
    ) -> None:
        """ADR-007: a document with NO vendor key approves once roles clear.

        Pins the decision behind the live 409 on two restaurant bills
        (5c214930, eb6f11d5): the vendor is the letterhead there, and no
        extraction emits a vendor spelling — blocking approval on it made
        ordinary invoices permanently unapprovable.
        """
        email = "reviewer@t.dev"
        headers = _headers(create_test_token(email))
        document = seed_document_with_fields()

        _resolve_all_fields(client_with_db, create_test_token, db_session, document, email)

        for row in db_session.execute(
            select(ExtractedField).where(
                ExtractedField.document_id == document.id,
                ExtractedField.field_key.in_(
                    ["vendor_name", "vendor", "seller_name", "supplier_name"]
                ),
            )
        ).scalars():
            db_session.delete(row)
        db_session.flush()

        approved = client_with_db.post(
            f"/api/v1/review/documents/{document.id}/approve", headers=headers
        )
        assert approved.status_code == 200


class TestEligibilityParity:
    """PARITY FIXTURES — server verdicts for the table the client mirrors.

    The review UI computes the SAME blockers client-side
    (apps/web/components/review/document-actions.tsx :: computeBlockers)
    over the SAME fixture rows, asserted in
    apps/web/components/review/__tests__/document-actions.test.tsx.
    Keep the fixture tables in sync on both sides; a change here without
    its twin breaks the parity invariant the live 409 broke.
    """

    def _load(self, db_session, document, rows) -> None:
        """Replace the document's fields with exactly the fixture rows."""
        for row in db_session.execute(
            select(ExtractedField).where(ExtractedField.document_id == document.id)
        ).scalars():
            db_session.delete(row)
        db_session.flush()
        job = db_session.execute(
            select(ExtractionJob).where(ExtractionJob.document_id == document.id).limit(1)
        ).scalar_one()
        for key, status, required, conf, value in rows:
            db_session.add(
                ExtractedField(
                    organization_id=document.organization_id,
                    document_id=document.id,
                    job_id=job.id,
                    field_key=key,
                    field_label=key.replace("_", " "),
                    value_text=value,
                    confidence=decimal.Decimal(conf),
                    source="mock",
                    page_number=1,
                    review_status=FieldReviewStatus[status],
                    is_required=required,
                )
            )
        db_session.flush()

    FIXTURE_ALL_CLEAR = [
        ("invoice_number", "ACCEPTED", True, "0.9800", "INV-1"),
        ("grand_total", "ACCEPTED", True, "0.9800", "100.00"),
        ("due_date", "ACCEPTED", True, "0.9800", "2026-01-15"),
    ]
    FIXTURE_MISSING_TOTAL = [
        ("invoice_number", "ACCEPTED", True, "0.9800", "INV-1"),
        ("due_date", "ACCEPTED", True, "0.9800", "2026-01-15"),
    ]
    FIXTURE_UNRESOLVED = [
        ("invoice_number", "ACCEPTED", True, "0.9800", "INV-1"),
        ("invoice_total", "PENDING", True, "0.4200", "100.00"),
        ("due_date", "ACCEPTED", True, "0.9800", "2026-01-15"),
    ]
    FIXTURE_LOW_CONFIDENCE = FIXTURE_ALL_CLEAR + [
        ("vendor_note", "PENDING", False, "0.4000", "net 30"),
    ]

    def test_fixture_all_clear_is_eligible(
        self, seed_test_user, seed_document_with_fields, db_session
    ) -> None:
        document = seed_document_with_fields()
        self._load(db_session, document, self.FIXTURE_ALL_CLEAR)
        document.document_type = "invoice"
        db_session.flush()
        assert check_approval_eligibility(db_session, document) == (True, [])

    def test_fixture_missing_total_refuses_with_role_names(
        self, seed_test_user, seed_document_with_fields, db_session
    ) -> None:
        document = seed_document_with_fields()
        self._load(db_session, document, self.FIXTURE_MISSING_TOTAL)
        document.document_type = "invoice"
        db_session.flush()
        eligible, blockers = check_approval_eligibility(db_session, document)
        assert (eligible, blockers) == (False, ["required_field_missing"])

    def test_fixture_unresolved_refuses_before_low_confidence(
        self, seed_test_user, seed_document_with_fields, db_session
    ) -> None:
        document = seed_document_with_fields()
        self._load(db_session, document, self.FIXTURE_UNRESOLVED)
        document.document_type = "invoice"
        db_session.flush()
        assert check_approval_eligibility(db_session, document) == (
            False,
            ["required_fields_unresolved"],
        )

    def test_fixture_low_confidence_refuses(
        self, seed_test_user, seed_document_with_fields, db_session
    ) -> None:
        document = seed_document_with_fields()
        self._load(db_session, document, self.FIXTURE_LOW_CONFIDENCE)
        document.document_type = "invoice"
        db_session.flush()
        assert check_approval_eligibility(db_session, document) == (
            False,
            ["low_confidence_fields_unresolved"],
        )

    def test_unknown_document_type_still_demands_invoice_roles(
        self,
        client_with_db,
        create_test_token,
        seed_test_user,
        seed_document_with_fields,
        db_session,
    ) -> None:
        """Pins the strict fallback (H2): type unknown → invoice roles apply.

        A document classified unknown is NOT excused from the contract —
        it demands the same identifier/total/date roles as an invoice.
        """
        document = seed_document_with_fields()
        document.document_type = "unknown"
        db_session.flush()

        blocked = client_with_db.post(
            f"/api/v1/review/documents/{document.id}/approve",
            headers=_headers(create_test_token("reviewer@t.dev")),
        )
        assert blocked.status_code == 409
        assert "required_fields_unresolved" in blocked.json()["error"]["details"]["blockers"]
