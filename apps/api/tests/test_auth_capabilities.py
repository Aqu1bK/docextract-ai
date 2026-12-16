# docextract-ai/apps/api/tests/test_auth_capabilities.py

"""Phase 11.5 endpoint tests: /auth/me carries capabilities, and the gates
that decision set promised hold — viewers hard-scoped to approved output,
audit and the review queue closed to everyone but the roles whose job
those surfaces are.

Conftest fixtures used (names from the project's existing suite):
``client_with_db``, ``admin_token``, ``reviewer_token``,
``uploader_token``, ``viewer_token``, ``auth_header``, ``approved_doc``,
``pending_doc``, plus ``db_session`` / ``organization`` for the tests
that seed extra rows directly. Paths are built from ``API_V1_STR`` so
they follow the mounted prefix wherever the TestClient points it.
"""

import pytest

from app.config import get_settings
from app.db.models import Document
from app.domain.enums import DocumentStatus

API = get_settings().API_V1_STR


def _ids(response_body: dict) -> set[str]:
    return {document["id"] for document in response_body["documents"]}


class TestAuthMeCapabilities:
    def test_auth_me_includes_capabilities(self, client_with_db, admin_token, auth_header):
        """GET /auth/me returns the union of capabilities for the user's roles."""
        response = client_with_db.get(f"{API}/auth/me", headers=auth_header(admin_token))
        assert response.status_code == 200
        body = response.json()
        assert body["roles"] == ["admin"]
        assert "capabilities" in body
        assert "documents:view_all" in body["capabilities"]
        assert "audit:read" in body["capabilities"]
        assert "jobs:retry" in body["capabilities"]
        assert "users:manage" in body["capabilities"]

    def test_viewer_capabilities_are_view_approved_only(
        self, client_with_db, viewer_token, auth_header
    ):
        """A viewer's capability list is exactly the approved read — nothing else."""
        response = client_with_db.get(f"{API}/auth/me", headers=auth_header(viewer_token))
        assert response.status_code == 200
        assert response.json()["capabilities"] == ["documents:view_approved"]

    def test_uploader_capabilities_exclude_review_surface(
        self, client_with_db, uploader_token, auth_header
    ):
        """An uploader can upload and read own — the queue and verdicts are not theirs."""
        response = client_with_db.get(f"{API}/auth/me", headers=auth_header(uploader_token))
        assert response.status_code == 200
        capabilities = set(response.json()["capabilities"])
        assert capabilities == {"documents:upload", "documents:view_own"}

    def test_capabilities_are_computed_not_accepted(self, client_with_db, admin_token, auth_header):
        """Capabilities derive from roles; the endpoint is a read with no body."""
        response = client_with_db.get(f"{API}/auth/me", headers=auth_header(admin_token))
        assert response.status_code == 200
        assert set(response.json()) == {"user_id", "email", "full_name", "roles", "capabilities"}


class TestViewerHardScoping:
    def test_viewer_sees_only_approved_documents(
        self, client_with_db, viewer_token, auth_header, approved_doc, pending_doc
    ):
        """Viewer role can only see approved documents."""
        response = client_with_db.get(f"{API}/documents", headers=auth_header(viewer_token))
        assert response.status_code == 200
        docs = response.json()["documents"]
        assert len(docs) == 1
        assert docs[0]["id"] == str(approved_doc.id)

    def test_viewer_summary_counts_only_approved(
        self, client_with_db, viewer_token, auth_header, approved_doc, pending_doc
    ):
        """The viewer's summary is the approved output's summary — zeros are honest."""
        response = client_with_db.get(f"{API}/documents/summary", headers=auth_header(viewer_token))
        assert response.status_code == 200
        body = response.json()
        assert body["total"] == 1
        assert body["approved"] == 1
        assert body["awaiting_review"] == 0
        assert body["in_pipeline"] == 0

    def test_viewer_cannot_fetch_pending_document_detail(
        self, client_with_db, viewer_token, auth_header, pending_doc
    ):
        """A pending document is as absent as a foreign org's: a 404, not a 403."""
        response = client_with_db.get(
            f"{API}/documents/{pending_doc.id}", headers=auth_header(viewer_token)
        )
        assert response.status_code == 404

    def test_admin_still_reads_the_same_document_detail(
        self, client_with_db, admin_token, auth_header, pending_doc
    ):
        """The approved-only filter is the viewer's scope, not a global change."""
        response = client_with_db.get(
            f"{API}/documents/{pending_doc.id}", headers=auth_header(admin_token)
        )
        assert response.status_code == 200
        assert response.json()["id"] == str(pending_doc.id)


class TestCapabilityGates:
    def test_viewer_cannot_access_audit_endpoint(self, client_with_db, viewer_token, auth_header):
        """Viewer role cannot access audit endpoints (admin only since 11.5)."""
        response = client_with_db.get(f"{API}/audit/logs", headers=auth_header(viewer_token))
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "FORBIDDEN"

    @pytest.mark.parametrize("token_name", ["uploader_token", "viewer_token"])
    def test_review_queue_is_reviewer_and_admin_only(
        self, client_with_db, auth_header, token_name, request
    ):
        """Only the roles that can work a queue may read it (decision: queue narrowed)."""
        token = request.getfixturevalue(token_name)
        response = client_with_db.get(f"{API}/review/queue", headers=auth_header(token))
        assert response.status_code == 403

    def test_reviewer_can_access_review_queue(
        self, client_with_db, reviewer_token, auth_header, pending_doc, db_session
    ):
        """The reviewer's worklist is readable by the reviewer."""
        pending_doc.status = DocumentStatus.NEEDS_REVIEW
        db_session.flush()
        response = client_with_db.get(f"{API}/review/queue", headers=auth_header(reviewer_token))
        assert response.status_code == 200
        assert str(pending_doc.id) in _ids(response.json())

    def test_admin_can_access_review_queue(
        self, client_with_db, admin_token, auth_header, pending_doc, db_session
    ):
        """The admin retains the reviewer surface (queue is their oversight too)."""
        pending_doc.status = DocumentStatus.NEEDS_REVIEW
        db_session.flush()
        response = client_with_db.get(f"{API}/review/queue", headers=auth_header(admin_token))
        assert response.status_code == 200


class TestScopedRegisters:
    def test_admin_documents_list_shows_every_org_document(
        self, client_with_db, admin_token, auth_header, approved_doc, pending_doc
    ):
        """Admin scope is 'all': both the approved and the pending document appear."""
        response = client_with_db.get(f"{API}/documents", headers=auth_header(admin_token))
        assert response.status_code == 200
        assert {str(approved_doc.id), str(pending_doc.id)} <= _ids(response.json())

    def test_uploader_documents_list_is_scoped_to_own(
        self, client_with_db, uploader_token, auth_header, db_session, organization
    ):
        """An uploader's register contains only rows they uploaded — at the SQL level."""
        other_doc = Document(
            organization_id=organization.id,
            uploaded_by=None,  # uploaded by nobody: never "own" for any uploader
            file_name="someone-else.pdf",
            content_type="application/pdf",
            sha256="a" * 64,
            size_bytes=1024,
            storage_path="org/someone-else.pdf",
            status=DocumentStatus.APPROVED,
        )
        db_session.add(other_doc)
        db_session.flush()

        response = client_with_db.get(f"{API}/documents", headers=auth_header(uploader_token))
        assert response.status_code == 200
        assert str(other_doc.id) not in _ids(response.json())

    def test_viewer_cannot_download_pending_document(
        self, client_with_db, viewer_token, auth_header, pending_doc
    ):
        """The PDF bytes follow the metadata's scope: approved-only for viewers."""
        response = client_with_db.get(
            f"{API}/documents/{pending_doc.id}/download", headers=auth_header(viewer_token)
        )
        assert response.status_code == 404
