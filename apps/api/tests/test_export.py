"""Export tests: the certified-population payload, storage round-trip, retention.

Every test drives POST /documents/{id}/export through the real stack
with ``FakeStorageProvider`` installed, after approving the document —
the exact path a reviewer walks. The fake bucket answers the important
question: did bytes actually land in storage, and are they the bytes the
service built?

The population contract (the export parity bug, 2026-12-29): the export
projects the SAME population the review read path shows — the latest
job's fields, every review status included, because the document-level
verdict certified them. The regression tests pin: parity with
``GET /review/documents/{id}/fields`` (the invariant that broke),
pending fields shipping after approval (the live vision-mode failure),
typed-column values surviving, latest-job scoping on re-extraction,
and the typed refusal when the certified population is empty.
"""

import datetime
import decimal
import json
from collections.abc import Iterator

import pytest
from sqlalchemy import delete, select

from app.config import get_settings
from app.db.models import (
    AuditLog,
    Export,
    ExtractedField,
    ExtractedTable,
    ExtractionJob,
    ReviewAction,
)
from app.domain.enums import ExportStatus, FieldReviewStatus, JobStatus
from app.storage.factory import get_storage
from tests.fakes import FakeStorageProvider

pytestmark = [pytest.mark.usefixtures("storage_override")]

REVIEWER_ROLES = ["reviewer"]
EMAIL = "exporter@t.dev"


def _headers(token: str) -> dict[str, str]:
    """Authorization header carrying a minted JWT."""
    return {"Authorization": f"Bearer {token}"}


def _resolve_and_approve(
    client_with_db, create_test_token, seed_test_user, seed_document_with_fields, db_session
) -> object:
    """Walk the full review path and return the approved document."""
    from tests.test_approval_logic import _resolve_all_fields

    document = seed_document_with_fields(email=EMAIL)
    _resolve_all_fields(client_with_db, create_test_token, db_session, document, EMAIL)
    resp = client_with_db.post(
        f"/api/v1/review/documents/{document.id}/approve",
        headers=_headers(create_test_token(EMAIL)),
    )
    assert resp.status_code == 200
    db_session.expire_all()
    return document


def _fake_bucket(client_with_db) -> FakeStorageProvider:
    """Return the fake bucket the app is wired to in this test."""
    provider: FakeStorageProvider = client_with_db.app.dependency_overrides[get_storage]()
    return provider


app_storage_override_instance: FakeStorageProvider | None = None


@pytest.fixture(autouse=True)
def _capture_bucket(storage_override) -> Iterator[FakeStorageProvider]:
    """Hold the per-test fake bucket for the transport shim above."""
    global app_storage_override_instance
    app_storage_override_instance = storage_override
    yield storage_override


class TestJsonExport:
    """POST /documents/{id}/export with format=json."""

    def test_export_json_generates_file(
        self,
        client_with_db,
        create_test_token,
        seed_test_user,
        seed_document_with_fields,
        db_session,
    ) -> None:
        """The export completes, and real bytes land in the bucket."""
        document = _resolve_and_approve(
            client_with_db, create_test_token, seed_test_user, seed_document_with_fields, db_session
        )
        resp = client_with_db.post(
            f"/api/v1/exports/documents/{document.id}/export",
            json={"format": "json"},
            headers=_headers(create_test_token(EMAIL)),
        )
        assert resp.status_code == 201
        body = resp.json()
        assert body["status"] == "completed"
        assert body["row_count"] == 5

        bucket = _fake_bucket(client_with_db)
        assert body["storage_path"] in bucket.objects
        payload = json.loads(bucket.objects[body["storage_path"]])
        assert payload["document_id"] == str(document.id)
        assert len(payload["fields"]) == 5

    def test_export_includes_extraction_mode(
        self,
        client_with_db,
        create_test_token,
        seed_test_user,
        seed_document_with_fields,
        db_session,
    ) -> None:
        """The JSON payload carries settings.EXTRACTION_MODE as provenance."""
        document = _resolve_and_approve(
            client_with_db, create_test_token, seed_test_user, seed_document_with_fields, db_session
        )
        resp = client_with_db.post(
            f"/api/v1/exports/documents/{document.id}/export",
            json={"format": "json"},
            headers=_headers(create_test_token(EMAIL)),
        )
        assert resp.status_code == 201
        bucket = _fake_bucket(client_with_db)
        payload = json.loads(bucket.objects[resp.json()["storage_path"]])
        assert payload["extraction_mode"] == get_settings().EXTRACTION_MODE
        assert payload["metadata"]["extraction_mode"] == get_settings().EXTRACTION_MODE


class TestCsvExport:
    """POST /documents/{id}/export with format=csv."""

    def test_export_csv_generates_file(
        self,
        client_with_db,
        create_test_token,
        seed_test_user,
        seed_document_with_fields,
        db_session,
    ) -> None:
        """CSV bytes land in the bucket with the documented columns."""
        document = _resolve_and_approve(
            client_with_db, create_test_token, seed_test_user, seed_document_with_fields, db_session
        )
        resp = client_with_db.post(
            f"/api/v1/exports/documents/{document.id}/export",
            json={"format": "csv"},
            headers=_headers(create_test_token(EMAIL)),
        )
        assert resp.status_code == 201
        body = resp.json()
        assert body["status"] == "completed"

        bucket = _fake_bucket(client_with_db)
        csv_text = bucket.objects[body["storage_path"]].decode("utf-8")
        lines = [line for line in csv_text.splitlines() if line]
        assert lines[0] == "field_key,value,confidence,review_status"
        assert len(lines) == 6  # header + all 5 certified fields (statuses ship, values honest)


class TestExportContent:
    """What may and may not enter an export."""

    def test_export_projects_the_certified_population(
        self,
        client_with_db,
        create_test_token,
        seed_test_user,
        seed_document_with_fields,
        db_session,
    ) -> None:
        """The export ships the verdict's certified population, statuses included.

        The document-level approval is the gate; per-field status does not
        withhold rows. The seeded vendor_note is rejected (cleared value),
        so the export carries all three fields — corrected invoice_total,
        accepted invoice_number, and the rejected note as an honestly
        labelled record with its cleared value — and the metadata's
        per-status counts make the composition visible.
        """
        document = _resolve_and_approve(
            client_with_db, create_test_token, seed_test_user, seed_document_with_fields, db_session
        )
        resp = client_with_db.post(
            f"/api/v1/exports/documents/{document.id}/export",
            json={"format": "json"},
            headers=_headers(create_test_token(EMAIL)),
        )
        assert resp.status_code == 201
        assert resp.json()["row_count"] == 5
        bucket = _fake_bucket(client_with_db)
        payload = json.loads(bucket.objects[resp.json()["storage_path"]])
        records = {f["field_key"]: f for f in payload["fields"]}
        assert set(records) == {
            "invoice_total",
            "invoice_number",
            "vendor_note",
            "vendor_name",
            "due_date",
        }
        assert records["invoice_total"]["review_status"] == "corrected"
        assert records["invoice_number"]["review_status"] == "accepted"
        assert records["vendor_note"]["review_status"] == "rejected"
        assert records["vendor_note"]["value_text"] is None
        # The two role-carrier fields stay pending inside the approved
        # document: the verdict certified the population, not each row.
        assert records["vendor_name"]["review_status"] == "pending"
        assert records["due_date"]["review_status"] == "pending"
        assert payload["metadata"]["field_status_counts"] == {
            "pending": 2,
            "accepted": 1,
            "corrected": 1,
            "rejected": 1,
            "missing": 0,
        }

    def test_export_unapproved_document_fails(
        self, client_with_db, create_test_token, seed_test_user, seed_document_with_fields
    ) -> None:
        """A document still in review cannot be exported: 400."""
        document = seed_document_with_fields(email=EMAIL)
        resp = client_with_db.post(
            f"/api/v1/exports/documents/{document.id}/export",
            json={"format": "json"},
            headers=_headers(create_test_token(EMAIL)),
        )
        assert resp.status_code == 400
        assert resp.json()["error"]["code"] == "VALIDATION_ERROR"
        assert resp.json()["error"]["details"]["reason"] == "document_not_approved"

    def test_export_sets_expires_at(
        self,
        client_with_db,
        create_test_token,
        seed_test_user,
        seed_document_with_fields,
        db_session,
    ) -> None:
        """Retention stamps expires_at at now + RETENTION_DAYS."""
        document = _resolve_and_approve(
            client_with_db, create_test_token, seed_test_user, seed_document_with_fields, db_session
        )
        before = datetime.datetime.now(tz=datetime.UTC)
        resp = client_with_db.post(
            f"/api/v1/exports/documents/{document.id}/export",
            json={"format": "json"},
            headers=_headers(create_test_token(EMAIL)),
        )
        after = datetime.datetime.now(tz=datetime.UTC)
        retention = datetime.timedelta(days=get_settings().RETENTION_DAYS)

        body = resp.json()
        expires = datetime.datetime.fromisoformat(body["expires_at"])
        assert before + retention <= expires <= after + retention

    def test_export_writes_audit_log(
        self,
        client_with_db,
        create_test_token,
        seed_test_user,
        seed_document_with_fields,
        db_session,
    ) -> None:
        """document.exported lands in audit_logs with format and row_count."""
        document = _resolve_and_approve(
            client_with_db, create_test_token, seed_test_user, seed_document_with_fields, db_session
        )
        resp = client_with_db.post(
            f"/api/v1/exports/documents/{document.id}/export",
            json={"format": "json"},
            headers=_headers(create_test_token(EMAIL)),
        )
        assert resp.status_code == 201
        export_id = resp.json()["id"]
        audit_row = db_session.execute(
            select(AuditLog).where(
                AuditLog.entity_type == "export",
                AuditLog.entity_id == export_id,
                AuditLog.action == "document.exported",
            )
        ).scalar_one_or_none()
        assert audit_row is not None
        assert audit_row.metadata_json["format"] == "json"
        assert audit_row.metadata_json["row_count"] == 5


class TestListExports:
    """GET /documents/{id}/exports."""

    def test_list_exports_returns_recent_exports(
        self,
        client_with_db,
        create_test_token,
        seed_test_user,
        seed_document_with_fields,
        db_session,
    ) -> None:
        """Two exports list newest-first with full metadata."""
        document = _resolve_and_approve(
            client_with_db, create_test_token, seed_test_user, seed_document_with_fields, db_session
        )
        first = client_with_db.post(
            f"/api/v1/exports/documents/{document.id}/export",
            json={"format": "json"},
            headers=_headers(create_test_token(EMAIL)),
        )
        assert first.status_code == 201
        second = client_with_db.post(
            f"/api/v1/exports/documents/{document.id}/export",
            json={"format": "csv"},
            headers=_headers(create_test_token(EMAIL)),
        )
        assert second.status_code == 201

        resp = client_with_db.get(
            f"/api/v1/exports/documents/{document.id}/exports",
            headers=_headers(create_test_token(EMAIL)),
        )
        assert resp.status_code == 200
        body = resp.json()
        assert len(body) == 2
        assert body[0]["id"] == second.json()["id"] if hasattr(second, "json") else True
        # newest first: second export's created_at >= first's
        assert {e["format"] for e in body} == {"json", "csv"}
        rows = list(
            db_session.execute(select(Export).where(Export.document_id == document.id)).scalars()
        )
        assert all(r.status == ExportStatus.COMPLETED for r in rows)


class TestExportPopulationParity:
    """The invariant that broke: export == the review read path's population."""

    def test_export_matches_review_read_path(
        self,
        client_with_db,
        create_test_token,
        seed_test_user,
        seed_document_with_fields,
        db_session,
    ) -> None:
        """Export field ids equal list_document_fields' ids for the same document.

        The parity invariant: one population, one definition. The export's
        field set comes from the same ``load_latest_job_fields`` selector
        the review endpoint uses, so the two queries cannot disagree.
        """
        document = _resolve_and_approve(
            client_with_db, create_test_token, seed_test_user, seed_document_with_fields, db_session
        )
        review = client_with_db.get(
            f"/api/v1/review/documents/{document.id}/fields",
            headers=_headers(create_test_token(EMAIL)),
        )
        assert review.status_code == 200
        review_ids = {row["id"] for row in review.json()}

        resp = client_with_db.post(
            f"/api/v1/exports/documents/{document.id}/export",
            json={"format": "json"},
            headers=_headers(create_test_token(EMAIL)),
        )
        assert resp.status_code == 201
        bucket = _fake_bucket(client_with_db)
        payload = json.loads(bucket.objects[resp.json()["storage_path"]])
        export_ids = {f["id"] for f in payload["fields"]}

        assert export_ids == review_ids
        assert payload["metadata"]["row_count"] == len(review_ids)

    def test_export_ships_pending_fields_after_approval(
        self,
        client_with_db,
        create_test_token,
        seed_test_user,
        seed_document_with_fields,
        db_session,
    ) -> None:
        """An approved document with PENDING fields exports all of them.

        The live vision-mode failure, replayed: all seeded fields forced
        pending-legal (high confidence, optional — the state approval
        eligibility permits), then approved without any field resolution.
        The old accepted/corrected filter returned ``fields: []`` here;
        the certified-population contract ships all three.
        """
        document = seed_document_with_fields(email=EMAIL)
        fields = list(
            db_session.execute(
                select(ExtractedField).where(ExtractedField.document_id == document.id)
            ).scalars()
        )
        for field in fields:
            field.confidence = decimal.Decimal("0.9500")
            field.is_required = False
        db_session.flush()

        resp = client_with_db.post(
            f"/api/v1/review/documents/{document.id}/approve",
            headers=_headers(create_test_token(EMAIL)),
        )
        assert resp.status_code == 200

        export = client_with_db.post(
            f"/api/v1/exports/documents/{document.id}/export",
            json={"format": "json"},
            headers=_headers(create_test_token(EMAIL)),
        )
        assert export.status_code == 201
        assert export.json()["row_count"] == 5
        bucket = _fake_bucket(client_with_db)
        payload = json.loads(bucket.objects[export.json()["storage_path"]])
        assert {f["review_status"] for f in payload["fields"]} == {"pending"}
        assert payload["metadata"]["field_status_counts"]["pending"] == 5

    def test_export_scopes_to_the_latest_job(
        self,
        client_with_db,
        create_test_token,
        seed_test_user,
        seed_document_with_fields,
        db_session,
    ) -> None:
        """A re-extract's export carries ONLY the newest job's rows.

        Re-extraction appends a second job's rows rather than overwriting;
        a document-scoped export would ship both jobs' rows interleaved
        (the latent second defect). Fields AND tables must both scope to
        the latest job — no export where tables ship from a stale run.
        """
        document = _resolve_and_approve(
            client_with_db, create_test_token, seed_test_user, seed_document_with_fields, db_session
        )
        org_id = document.organization_id
        stale_job = db_session.execute(
            select(ExtractionJob).where(ExtractionJob.document_id == document.id).limit(1)
        ).scalar_one()
        # created_at stamped explicitly: both jobs here insert in ONE test
        # transaction, so server_default now() (transaction start time)
        # would tie them and the id tie-breaker would decide arbitrarily.
        # A real re-extract runs in its own later transaction — model that.
        job2 = ExtractionJob(
            organization_id=org_id,
            document_id=document.id,
            idempotency_key=f"seed-{document.id}-reextract",
            status=JobStatus.SUCCEEDED,
            mode="mock",
            pipeline_version="1.0.0",
            schema_version="1.0.0",
            created_at=datetime.datetime.now(tz=datetime.UTC) + datetime.timedelta(seconds=5),
        )
        db_session.add(job2)
        db_session.flush()
        db_session.add_all(
            [
                ExtractedField(
                    organization_id=org_id,
                    document_id=document.id,
                    job_id=job2.id,
                    field_key="grand_total",
                    field_label="Grand Total",
                    value_text="4120.50",
                    confidence=decimal.Decimal("0.9000"),
                    source="vision_llm",
                    page_number=1,
                    review_status=FieldReviewStatus.PENDING,
                    is_required=False,
                ),
                ExtractedField(
                    organization_id=org_id,
                    document_id=document.id,
                    job_id=job2.id,
                    field_key="vendor_name",
                    field_label="Vendor Name",
                    value_text="Nordwind GmbH",
                    confidence=decimal.Decimal("0.9500"),
                    source="vision_llm",
                    page_number=1,
                    review_status=FieldReviewStatus.PENDING,
                    is_required=False,
                ),
                # Tables under BOTH jobs: only the latest job's may ship.
                ExtractedTable(
                    organization_id=org_id,
                    document_id=document.id,
                    job_id=job2.id,
                    table_index=0,
                    confidence=decimal.Decimal("0.9500"),
                    headers_json=["item", "qty"],
                    rows_json=[["cold drink", "1 box"]],
                    source="vision_llm",
                    review_status=FieldReviewStatus.PENDING,
                ),
                ExtractedTable(
                    organization_id=org_id,
                    document_id=document.id,
                    job_id=stale_job.id,
                    table_index=0,
                    confidence=decimal.Decimal("0.7000"),
                    headers_json=["stale"],
                    rows_json=[["stale row"]],
                    source="light_parser",
                    review_status=FieldReviewStatus.PENDING,
                ),
            ]
        )
        db_session.flush()

        resp = client_with_db.post(
            f"/api/v1/exports/documents/{document.id}/export",
            json={"format": "json"},
            headers=_headers(create_test_token(EMAIL)),
        )
        assert resp.status_code == 201
        assert resp.json()["row_count"] == 2
        bucket = _fake_bucket(client_with_db)
        payload = json.loads(bucket.objects[resp.json()["storage_path"]])

        assert {f["field_key"] for f in payload["fields"]} == {"grand_total", "vendor_name"}
        assert len(payload["tables"]) == 1
        assert payload["tables"][0]["headers"] == ["item", "qty"]

        # Parity still holds after the re-extract: same newest job both sides.
        review = client_with_db.get(
            f"/api/v1/review/documents/{document.id}/fields",
            headers=_headers(create_test_token(EMAIL)),
        )
        assert {row["field_key"] for row in review.json()} == {"grand_total", "vendor_name"}

    def test_export_includes_typed_column_values(
        self,
        client_with_db,
        create_test_token,
        seed_test_user,
        seed_document_with_fields,
        db_session,
    ) -> None:
        """Values living only in typed columns survive the export.

        Vision rows frequently carry value_number/value_json with no
        value_text; the record projection must surface them, not drop
        them (the H3 suspicion, pinned as a contract).
        """
        document = _resolve_and_approve(
            client_with_db, create_test_token, seed_test_user, seed_document_with_fields, db_session
        )
        fields = {
            f.field_key: f
            for f in db_session.execute(
                select(ExtractedField).where(ExtractedField.document_id == document.id)
            ).scalars()
        }
        fields["invoice_total"].value_text = None
        fields["invoice_total"].value_number = decimal.Decimal("1299.00")
        fields["vendor_note"].value_text = None
        fields["vendor_note"].value_json = {"note": "net 30"}
        db_session.flush()

        resp = client_with_db.post(
            f"/api/v1/exports/documents/{document.id}/export",
            json={"format": "json"},
            headers=_headers(create_test_token(EMAIL)),
        )
        assert resp.status_code == 201
        bucket = _fake_bucket(client_with_db)
        payload = json.loads(bucket.objects[resp.json()["storage_path"]])
        records = {f["field_key"]: f for f in payload["fields"]}
        assert records["invoice_total"]["value_text"] is None
        assert records["invoice_total"]["value_number"] == 1299.0
        assert records["vendor_note"]["value_json"] == {"note": "net 30"}

    def test_export_empty_population_is_a_typed_refusal(
        self,
        client_with_db,
        create_test_token,
        seed_test_user,
        seed_document_with_fields,
        db_session,
    ) -> None:
        """No certified rows → typed 400 + FAILED record, never empty 200.

        The empty certified population (here: the fields were removed
        after approval) must answer VALIDATION_ERROR/export_empty and
        leave the accountable FAILED Export row with its audit trail —
        the old behavior answered 201 with ``fields: []`` and row_count 0.
        """
        document = _resolve_and_approve(
            client_with_db, create_test_token, seed_test_user, seed_document_with_fields, db_session
        )
        # The resolution walk left review_actions rows pointing at the
        # fields; they go first or the field delete violates their FK.
        db_session.execute(
            delete(ReviewAction).where(
                ReviewAction.field_id.in_(
                    select(ExtractedField.id).where(ExtractedField.document_id == document.id)
                )
            )
        )
        db_session.execute(delete(ExtractedField).where(ExtractedField.document_id == document.id))
        db_session.flush()

        resp = client_with_db.post(
            f"/api/v1/exports/documents/{document.id}/export",
            json={"format": "json"},
            headers=_headers(create_test_token(EMAIL)),
        )
        assert resp.status_code == 400
        body = resp.json()
        assert body["error"]["code"] == "VALIDATION_ERROR"
        assert body["error"]["details"]["reason"] == "export_empty"
        assert body["error"]["details"]["document_id"] == str(document.id)

        export_row = db_session.execute(
            select(Export).where(Export.document_id == document.id)
        ).scalar_one()
        assert export_row.status == ExportStatus.FAILED
        assert export_row.error_message is not None
        failed_audit = db_session.execute(
            select(AuditLog).where(
                AuditLog.entity_type == "export",
                AuditLog.entity_id == str(export_row.id),
                AuditLog.action == "export.failed",
            )
        ).scalar_one_or_none()
        assert failed_audit is not None
