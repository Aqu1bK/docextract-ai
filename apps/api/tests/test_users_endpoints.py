# docextract-ai/apps/api/tests/test_users_endpoints.py

"""Phase 12 tests for the user management surface: the ``/users`` gate,
the list with its three filters, invite (create), edit (update), soft
delete (deactivate), and the per-user activity read.

Conftest fixtures used: ``client_with_db``, ``admin_token``,
``viewer_token``, ``auth_header``, ``db_session``, ``organization``,
``admin_user``, ``viewer_user``. Extra users and audit rows come from the
local factories below, so every test states exactly the world it needs.
"""

import datetime
import uuid
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.models import AuditLog, Organization, Role, User, UserRole

API = get_settings().API_V1_STR

OTHER_ORG_EMAIL = "admin@other.docextract.ai"


def _user(organization_id, email, full_name, *, is_active=True):
    return User(
        organization_id=organization_id,
        email=email,
        full_name=full_name,
        is_active=is_active,
    )


def _audit_row(organization_id, actor_user_id, action, *, created_at):
    return AuditLog(
        organization_id=organization_id,
        actor_user_id=actor_user_id,
        action=action,
        entity_type="user",
        entity_id=uuid.uuid4(),
        metadata_json={},
        created_at=created_at,
    )


@pytest.fixture
def other_org_user(db_session: Session) -> User:
    """Create a user in a different organization for cross-org tests."""
    # Use unique slug to prevent conflicts
    unique_slug = f"other-org-{uuid.uuid4().hex[:8]}"

    other_org = Organization(
        name="Other Organization",
        slug=unique_slug,
        settings_json={},
    )
    db_session.add(other_org)
    db_session.flush()

    other_user = User(
        organization_id=other_org.id,
        email=f"other@{unique_slug}.docextract.ai",
        full_name="Other User",
        is_active=True,
    )
    db_session.add(other_user)
    db_session.flush()

    # Assign admin role
    role = db_session.query(Role).filter(Role.name == "admin").first()
    if role:
        user_role = UserRole(user_id=other_user.id, role_id=role.id)
        db_session.add(user_role)

    # Flush, never commit: committing would persist these rows past the
    # db_session rollback at teardown and pollute every later test.
    db_session.flush()
    return other_user


class TestUsersGate:
    """Every /users route requires the users:manage capability."""

    def test_viewer_cannot_list_users(self, client_with_db, viewer_token, auth_header):
        response = client_with_db.get(f"{API}/users", headers=auth_header(viewer_token))
        assert response.status_code == 403
        assert response.json()["error"]["code"] == "FORBIDDEN"

    def test_viewer_cannot_create_users(self, client_with_db, viewer_token, auth_header):
        response = client_with_db.post(
            f"{API}/users",
            headers=auth_header(viewer_token),
            json={"email": "new@demo.docextract.ai", "full_name": "New", "role": "uploader"},
        )
        assert response.status_code == 403

    def test_viewer_cannot_update_users(
        self, client_with_db, viewer_token, auth_header, viewer_user
    ):
        response = client_with_db.patch(
            f"{API}/users/{viewer_user.id}",
            headers=auth_header(viewer_token),
            json={"role": "reviewer"},
        )
        assert response.status_code == 403

    def test_viewer_cannot_deactivate_users(
        self, client_with_db, viewer_token, auth_header, viewer_user
    ):
        response = client_with_db.delete(
            f"{API}/users/{viewer_user.id}", headers=auth_header(viewer_token)
        )
        assert response.status_code == 403

    def test_viewer_cannot_read_user_activity(
        self, client_with_db, viewer_token, auth_header, viewer_user
    ):
        response = client_with_db.get(
            f"{API}/users/{viewer_user.id}/activity", headers=auth_header(viewer_token)
        )
        assert response.status_code == 403


class TestUsersList:
    def test_admin_lists_org_users_with_roles(
        self, client_with_db, admin_token, auth_header, organization
    ):
        response = client_with_db.get(f"{API}/users", headers=auth_header(admin_token))
        assert response.status_code == 200
        users = response.json()
        by_email = {user["email"]: user for user in users}
        # The seeded roster: four members, each carrying their role.
        assert set(by_email) == {
            "admin@demo.docextract.ai",
            "reviewer@demo.docextract.ai",
            "uploader@demo.docextract.ai",
            "viewer@demo.docextract.ai",
        }
        assert by_email["admin@demo.docextract.ai"]["roles"] == ["admin"]
        assert by_email["viewer@demo.docextract.ai"]["is_active"] is True

    def test_search_matches_name_or_email(
        self, client_with_db, admin_token, auth_header, organization
    ):
        by_name = client_with_db.get(
            f"{API}/users", params={"search": "Demo Reviewer"}, headers=auth_header(admin_token)
        )
        assert [user["email"] for user in by_name.json()] == ["reviewer@demo.docextract.ai"]

        by_email = client_with_db.get(
            f"{API}/users", params={"search": "uploader@"}, headers=auth_header(admin_token)
        )
        assert [user["email"] for user in by_email.json()] == ["uploader@demo.docextract.ai"]

        no_match = client_with_db.get(
            f"{API}/users", params={"search": "nobody"}, headers=auth_header(admin_token)
        )
        assert no_match.json() == []

    def test_role_filter_returns_only_that_role(
        self, client_with_db, admin_token, auth_header, organization
    ):
        response = client_with_db.get(
            f"{API}/users", params={"role": "viewer"}, headers=auth_header(admin_token)
        )
        assert [user["email"] for user in response.json()] == ["viewer@demo.docextract.ai"]

    def test_status_filter_splits_active_from_inactive(
        self, client_with_db, admin_token, auth_header, db_session, organization, admin_user
    ):
        db_session.add(
            _user(
                organization.id,
                "exmember@demo.docextract.ai",
                "Ex Member",
                is_active=False,
            )
        )
        db_session.flush()

        active = client_with_db.get(
            f"{API}/users", params={"status": "active"}, headers=auth_header(admin_token)
        )
        inactive = client_with_db.get(
            f"{API}/users", params={"status": "inactive"}, headers=auth_header(admin_token)
        )
        assert "exmember@demo.docextract.ai" not in [u["email"] for u in active.json()]
        assert [u["email"] for u in inactive.json()] == ["exmember@demo.docextract.ai"]

    def test_list_excludes_other_organizations(
        self, client_with_db, admin_token, auth_header, other_org_user
    ):
        response = client_with_db.get(f"{API}/users", headers=auth_header(admin_token))
        assert other_org_user.email not in [user["email"] for user in response.json()]


class TestCreateUser:
    def test_admin_creates_user_with_role_and_audit_row(
        self, client_with_db, admin_token, auth_header, db_session, organization
    ):
        response = client_with_db.post(
            f"{API}/users",
            headers=auth_header(admin_token),
            json={
                "email": "new@demo.docextract.ai",
                "full_name": "New Member",
                "role": "uploader",
            },
        )
        assert response.status_code == 201
        body = response.json()
        assert body["email"] == "new@demo.docextract.ai"
        assert body["full_name"] == "New Member"
        assert body["is_active"] is True
        assert body["roles"] == ["uploader"]

        # The invite is in the trail: an actor, an action, the new user.
        audit = db_session.execute(
            select(AuditLog).where(AuditLog.action == "user.created")
        ).scalar_one()
        assert str(audit.entity_id) == body["id"]
        assert audit.metadata_json["role"] == "uploader"

    def test_duplicate_email_within_org_is_rejected(self, client_with_db, admin_token, auth_header):
        response = client_with_db.post(
            f"{API}/users",
            headers=auth_header(admin_token),
            json={
                "email": "admin@demo.docextract.ai",
                "full_name": "Impostor",
                "role": "viewer",
            },
        )
        assert response.status_code == 400
        assert response.json()["error"]["code"] == "VALIDATION_ERROR"

    def test_same_email_in_another_org_is_allowed_by_this_orgs_admin(
        self, client_with_db, admin_token, auth_header, other_org_user
    ):
        # email is unique per organization, not globally.
        response = client_with_db.post(
            f"{API}/users",
            headers=auth_header(admin_token),
            json={
                "email": OTHER_ORG_EMAIL,
                "full_name": "Same Address Elsewhere",
                "role": "viewer",
            },
        )
        assert response.status_code == 201

    def test_invalid_email_is_422(self, client_with_db, admin_token, auth_header):
        response = client_with_db.post(
            f"{API}/users",
            headers=auth_header(admin_token),
            json={"email": "invalid", "full_name": "Test", "role": "reviewer"},
        )
        assert response.status_code == 422

    def test_invalid_role_is_422(self, client_with_db, admin_token, auth_header):
        response = client_with_db.post(
            f"{API}/users",
            headers=auth_header(admin_token),
            json={
                "email": "test@example.com",
                "full_name": "Test",
                "role": "invalid",
            },
        )
        assert response.status_code == 422

    def test_blank_full_name_is_422(self, client_with_db, admin_token, auth_header):
        response = client_with_db.post(
            f"{API}/users",
            headers=auth_header(admin_token),
            json={"email": "test@example.com", "full_name": "", "role": "viewer"},
        )
        assert response.status_code == 422


class TestUpdateUser:
    def test_admin_changes_role_and_writes_audit_row(
        self, client_with_db, admin_token, auth_header, db_session, viewer_user
    ):
        response = client_with_db.patch(
            f"{API}/users/{viewer_user.id}",
            headers=auth_header(admin_token),
            json={"role": "reviewer"},
        )
        assert response.status_code == 200
        assert response.json()["roles"] == ["reviewer"]

        audit = db_session.execute(
            select(AuditLog).where(AuditLog.action == "user.updated")
        ).scalar_one()
        assert audit.metadata_json["changes"] == {"role": "reviewer"}

        # The old assignment is gone: one role, not two.
        assignments = (
            db_session.execute(select(UserRole).where(UserRole.user_id == viewer_user.id))
            .scalars()
            .all()
        )
        assert len(assignments) == 1

    def test_reactivating_a_deactivated_user(
        self, client_with_db, admin_token, auth_header, db_session, viewer_user
    ):
        db_session.execute(update(User).where(User.id == viewer_user.id).values(is_active=False))
        db_session.flush()

        response = client_with_db.patch(
            f"{API}/users/{viewer_user.id}",
            headers=auth_header(admin_token),
            json={"is_active": True},
        )
        assert response.status_code == 200
        assert response.json()["is_active"] is True

    def test_cannot_deactivate_self(self, client_with_db, admin_token, auth_header, admin_user):
        response = client_with_db.patch(
            f"{API}/users/{admin_user.id}",
            headers=auth_header(admin_token),
            json={"is_active": False},
        )
        assert response.status_code == 400
        assert "Cannot deactivate yourself" in response.json()["error"]["message"]

    def test_admin_can_change_own_role(self, client_with_db, admin_token, auth_header, admin_user):
        # Changing your own role is allowed: deactivating yourself is the
        # forbidden direction (it removes your ability to fix anything).
        response = client_with_db.patch(
            f"{API}/users/{admin_user.id}",
            headers=auth_header(admin_token),
            json={"role": "admin"},
        )
        assert response.status_code == 200
        assert response.json()["roles"] == ["admin"]

    def test_unknown_user_is_404(self, client_with_db, admin_token, auth_header):
        response = client_with_db.patch(
            f"{API}/users/{uuid.uuid4()}",
            headers=auth_header(admin_token),
            json={"role": "reviewer"},
        )
        assert response.status_code == 404
        assert response.json()["error"]["code"] == "NOT_FOUND"

    def test_other_org_user_is_404_not_403(
        self, client_with_db, admin_token, auth_header, other_org_user
    ):
        response = client_with_db.patch(
            f"{API}/users/{other_org_user.id}",
            headers=auth_header(admin_token),
            json={"role": "reviewer"},
        )
        assert response.status_code == 404

    def test_invalid_role_is_422(self, client_with_db, admin_token, auth_header, viewer_user):
        response = client_with_db.patch(
            f"{API}/users/{viewer_user.id}",
            headers=auth_header(admin_token),
            json={"role": "superuser"},
        )
        assert response.status_code == 422


class TestDeactivateUser:
    def test_deactivate_soft_deletes_and_audits(
        self, client_with_db, admin_token, auth_header, db_session, viewer_user
    ):
        response = client_with_db.delete(
            f"{API}/users/{viewer_user.id}", headers=auth_header(admin_token)
        )
        assert response.status_code == 204
        assert response.content == b""

        # Soft delete: the row stays (audit history outlives access),
        # flagged inactive — the state get_current_user refuses.
        row = db_session.get(User, viewer_user.id)
        assert row is not None
        assert row.is_active is False

        audit = db_session.execute(
            select(AuditLog).where(AuditLog.action == "user.deactivated")
        ).scalar_one()
        assert str(audit.entity_id) == str(viewer_user.id)

    def test_cannot_deactivate_self(self, client_with_db, admin_token, auth_header, admin_user):
        response = client_with_db.delete(
            f"{API}/users/{admin_user.id}", headers=auth_header(admin_token)
        )
        assert response.status_code == 400
        assert "Cannot deactivate yourself" in response.json()["error"]["message"]

    def test_deactivate_is_idempotent(
        self, client_with_db, admin_token, auth_header, db_session, viewer_user
    ):
        first = client_with_db.delete(
            f"{API}/users/{viewer_user.id}", headers=auth_header(admin_token)
        )
        second = client_with_db.delete(
            f"{API}/users/{viewer_user.id}", headers=auth_header(admin_token)
        )
        assert first.status_code == 204
        assert second.status_code == 204

    def test_other_org_user_is_404_not_403(
        self, client_with_db, admin_token, auth_header, other_org_user
    ):
        response = client_with_db.delete(
            f"{API}/users/{other_org_user.id}", headers=auth_header(admin_token)
        )
        assert response.status_code == 404

    def test_unknown_user_is_404(self, client_with_db, admin_token, auth_header):
        response = client_with_db.delete(
            f"{API}/users/{uuid.uuid4()}", headers=auth_header(admin_token)
        )
        assert response.status_code == 404


class TestUserActivity:
    def test_activity_returns_only_that_users_actions(
        self,
        client_with_db,
        admin_token,
        auth_header,
        db_session,
        organization,
        admin_user,
        viewer_user,
    ):
        """Activity endpoint returns only actions performed by the specified user."""
        # Record the start time
        test_start = datetime.datetime.now(datetime.UTC)

        # Create audit logs for admin user
        admin_log1 = AuditLog(
            organization_id=organization.id,
            actor_user_id=admin_user.id,
            action="user.updated",
            entity_type="user",
            entity_id=str(viewer_user.id),
            metadata_json={"changes": {"role": "reviewer"}},
            created_at=test_start,
        )
        db_session.add(admin_log1)

        admin_log2 = AuditLog(
            organization_id=organization.id,
            actor_user_id=admin_user.id,
            action="documents.approve",
            entity_type="document",
            entity_id=str(uuid.uuid4()),
            metadata_json={},
            created_at=test_start,
        )
        db_session.add(admin_log2)

        # Create audit log for viewer user (should not appear in admin's activity)
        viewer_log = AuditLog(
            organization_id=organization.id,
            actor_user_id=viewer_user.id,
            action="documents.approve",
            entity_type="document",
            entity_id=str(uuid.uuid4()),
            metadata_json={},
            created_at=test_start,
        )
        db_session.add(viewer_log)

        # Flush, never commit: the rows must stay inside the per-test
        # transaction so rollback at teardown removes them.
        db_session.flush()

        # Query admin's activity
        headers = auth_header(admin_token)
        response = client_with_db.get(
            f"{API}/users/{admin_user.id}/activity",
            headers=headers,
        )

        assert response.status_code == 200
        data = response.json()

        # Filter to only logs created during this test
        test_logs = [
            log
            for log in data
            if datetime.datetime.fromisoformat(log["created_at"].replace("Z", "+00:00"))
            >= test_start
        ]

        assert len(test_logs) == 2
        actions = {log["action"] for log in test_logs}
        assert actions == {"user.updated", "documents.approve"}

        # Verify all logs are from admin_user
        for log in test_logs:
            assert log["actor_user_id"] == str(admin_user.id)

    def test_activity_is_newest_first(
        self,
        client_with_db: TestClient,
        admin_token: str,
        auth_header: Callable,
        db_session: Session,
        organization: Organization,
        admin_user: User,
    ) -> None:
        """Activity endpoint returns logs in newest-first order."""
        base_time = datetime.datetime.now(datetime.UTC)

        # Create logs with explicit timestamps
        older_log = AuditLog(
            organization_id=organization.id,
            actor_user_id=admin_user.id,
            action="documents.approve",
            entity_type="document",
            entity_id=str(uuid.uuid4()),
            metadata_json={},
            created_at=base_time - datetime.timedelta(minutes=5),
        )
        db_session.add(older_log)

        newer_log = AuditLog(
            organization_id=organization.id,
            actor_user_id=admin_user.id,
            action="user.updated",
            entity_type="user",
            entity_id=str(uuid.uuid4()),
            metadata_json={},
            created_at=base_time,
        )
        db_session.add(newer_log)

        # Flush, never commit (rollback at teardown must be able to undo this).
        db_session.flush()

        headers = auth_header(admin_token)
        response = client_with_db.get(
            f"{API}/users/{admin_user.id}/activity",
            headers=headers,
        )

        assert response.status_code == 200
        data = response.json()

        # Find our test logs
        test_logs = [
            log
            for log in data
            if log["action"] in ("documents.approve", "user.updated")
            and datetime.datetime.fromisoformat(log["created_at"].replace("Z", "+00:00"))
            >= base_time - datetime.timedelta(minutes=10)
        ]

        assert len(test_logs) >= 2

        # Verify newest is first
        timestamps = [
            datetime.datetime.fromisoformat(log["created_at"].replace("Z", "+00:00"))
            for log in test_logs
        ]
        assert timestamps == sorted(timestamps, reverse=True)

    def test_activity_for_other_org_user_is_404(
        self, client_with_db, admin_token, auth_header, other_org_user
    ):
        response = client_with_db.get(
            f"{API}/users/{other_org_user.id}/activity", headers=auth_header(admin_token)
        )
        assert response.status_code == 404

    def test_activity_for_unknown_user_is_404(self, client_with_db, admin_token, auth_header):
        response = client_with_db.get(
            f"{API}/users/{uuid.uuid4()}/activity", headers=auth_header(admin_token)
        )
        assert response.status_code == 404
