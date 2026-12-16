# docextract-ai/apps/api/tests/test_admin_endpoints.py

"""Phase 11.5 tests for the admin operations surface: failed-job triage
(``GET /admin/jobs/failed``, ``POST /admin/jobs/{id}/retry``) and the
usage stats (active users, storage).

Conftest fixtures used: ``client_with_db``, ``admin_token``,
``viewer_token``, ``auth_header``, ``db_session``, ``organization``,
``admin_user``, ``viewer_user``. The failed-job and audit-row seeds are
local factories below.
"""

import pytest

from app.config import get_settings
from app.db.models import AuditLog, Document, ExtractionJob
from app.domain.enums import DocumentStatus, JobStatus

API = get_settings().API_V1_STR


def _document(organization_id, name, status=DocumentStatus.FAILED, size_bytes=1024):
    return Document(
        organization_id=organization_id,
        uploaded_by=None,
        file_name=f"{name}.pdf",
        content_type="application/pdf",
        sha256=f"{name:0<64}"[:64],
        size_bytes=size_bytes,
        storage_path=f"org/{name}.pdf",
        status=status,
    )


def _failed_job(organization_id, document_id, name, *, status=JobStatus.FAILED, attempts=3):
    return ExtractionJob(
        organization_id=organization_id,
        document_id=document_id,
        idempotency_key=f"retry-{name}",
        status=status,
        mode="hybrid",
        pipeline_version="v1",
        schema_version="v1",
        attempts=attempts,
        max_attempts=3,
        error_code="EXTRACTION_PROVIDER_FAILED",
        error_message="provider boom",
    )


@pytest.fixture
def failed_job(db_session, organization):
    document = _document(organization.id, "failed-doc")
    db_session.add(document)
    db_session.flush()
    job = _failed_job(organization.id, document.id, "job-1")
    db_session.add(job)
    db_session.flush()
    return job


class TestFailedJobsGate:
    def test_viewer_cannot_list_failed_jobs(self, client_with_db, viewer_token, auth_header):
        response = client_with_db.get(f"{API}/admin/jobs/failed", headers=auth_header(viewer_token))
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "FORBIDDEN"

    def test_viewer_cannot_retry_jobs(self, client_with_db, viewer_token, auth_header):
        response = client_with_db.post(
            f"{API}/admin/jobs/00000000-0000-0000-0000-000000000000/retry",
            headers=auth_header(viewer_token),
        )
        assert response.status_code == 403

    @pytest.mark.parametrize("path", ["/admin/stats/active-users", "/admin/stats/storage"])
    def test_viewer_cannot_read_admin_stats(self, client_with_db, viewer_token, auth_header, path):
        response = client_with_db.get(f"{API}{path}", headers=auth_header(viewer_token))
        assert response.status_code == 403


class TestFailedJobsList:
    def test_admin_lists_failed_jobs_with_counts(
        self, client_with_db, admin_token, auth_header, failed_job
    ):
        response = client_with_db.get(f"{API}/admin/jobs/failed", headers=auth_header(admin_token))
        assert response.status_code == 200
        body = response.json()
        assert body["total"] == 1
        assert body["failed_last_24h"] == 1
        assert [job["id"] for job in body["jobs"]] == [str(failed_job.id)]
        assert body["jobs"][0]["error_code"] == "EXTRACTION_PROVIDER_FAILED"

    def test_retry_resets_the_job_to_pending(
        self, client_with_db, admin_token, auth_header, failed_job, db_session
    ):
        response = client_with_db.post(
            f"{API}/admin/jobs/{failed_job.id}/retry", headers=auth_header(admin_token)
        )
        assert response.status_code == 200
        body = response.json()["job"]
        assert body["status"] == "pending"
        assert body["attempts"] == 0
        assert body["error_code"] is None

        # The document mirrors the retry for every reader that never looks at jobs.
        document = db_session.get(Document, failed_job.document_id)
        assert document is not None
        assert document.status == DocumentStatus.QUEUED

    def test_retry_rejects_a_non_failed_job(
        self, client_with_db, admin_token, auth_header, db_session, organization
    ):
        document = _document(organization.id, "running-doc", status=DocumentStatus.PROCESSING)
        db_session.add(document)
        db_session.flush()
        job = _failed_job(organization.id, document.id, "job-running", status=JobStatus.RUNNING)
        db_session.add(job)
        db_session.flush()

        response = client_with_db.post(
            f"{API}/admin/jobs/{job.id}/retry", headers=auth_header(admin_token)
        )
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"

    def test_retry_unknown_job_is_404(self, client_with_db, admin_token, auth_header):
        response = client_with_db.post(
            f"{API}/admin/jobs/00000000-0000-0000-0000-000000000000/retry",
            headers=auth_header(admin_token),
        )
        assert response.status_code == 404


class TestAdminStats:
    def test_active_users_counts_distinct_actors(
        self,
        client_with_db,
        admin_token,
        auth_header,
        db_session,
        organization,
        admin_user,
        viewer_user,
    ):
        # Two actions by the admin, one by the viewer: three rows, two people.
        for actor in (admin_user, admin_user, viewer_user):
            db_session.add(
                AuditLog(
                    organization_id=organization.id,
                    actor_user_id=actor.id,
                    action="documents.approve",
                    entity_type="document",
                    entity_id=admin_user.id,
                    metadata_json={},
                )
            )
        db_session.flush()

        response = client_with_db.get(
            f"{API}/admin/stats/active-users", headers=auth_header(admin_token)
        )
        assert response.status_code == 200
        body = response.json()
        assert body["active_users"] == 2
        assert body["window_days"] == 7

    def test_storage_sums_document_bytes(
        self, client_with_db, admin_token, auth_header, db_session, organization
    ):
        # Polluted rows from earlier tests (or a committed prior run) would
        # inflate the sums: clear this org's documents first so the test
        # states exactly the world it needs.
        db_session.query(Document).filter(Document.organization_id == organization.id).delete()
        db_session.flush()

        db_session.add(_document(organization.id, "store-1", size_bytes=1024))
        db_session.add(_document(organization.id, "store-2", size_bytes=2048))
        db_session.flush()

        response = client_with_db.get(
            f"{API}/admin/stats/storage", headers=auth_header(admin_token)
        )
        assert response.status_code == 200
        body = response.json()
        assert body["total_bytes"] == 3072
        assert body["document_count"] == 2
