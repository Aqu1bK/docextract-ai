# docextract-ai/apps/api/tests/test_workspace_surfaces.py

"""Workspace surface tests (Phase 9D): the four org-scoped read models.

Every test mints a valid HS256 token and seeds rows inside the test
transaction (the same session ``client_with_db`` wires the app to, so
seeded rows are visible to requests), and a green suite means the real
read paths accept what the seeds claim — and reject what they must:
foreign-org rows are absent from every list and every count, the queue
holds only reviewable statuses, and unauthenticated requests never see
a number.
"""

import uuid as uuid_module
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditLog, Document, Export, Organization, Role, User, UserRole
from app.domain.enums import DocumentStatus, ExportFormat, ExportStatus


def auth_header(token: str) -> dict[str, str]:
    """Build the Authorization header dict for a token."""
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def seed_workspace(db_session: Session):
    """Seed an organization, user, and documents for workspace tests.

    Kept local (shadowing the conftest fixture) because these tests need
    the ADMIN role on the seeded user — the read surfaces demand it — but
    the trailing ``commit()`` of the earlier version is gone: committing
    persisted the seeded orgs/users/documents past the ``db_session``
    rollback at teardown, which is exactly the cross-test pollution that
    broke every count-based assertion downstream.
    """

    def _seed(
        email: str,
        org_slug: str,
        statuses: list[DocumentStatus],
        roles: list[str] | None = None,
    ) -> tuple[Organization, User]:
        # Create organization
        org = Organization(name=f"{org_slug} Org", slug=org_slug, settings_json={})
        db_session.add(org)
        db_session.flush()

        # Create user
        user = User(
            organization_id=org.id,
            email=email,
            full_name=f"{org_slug.title()} User",
            is_active=True,
        )
        db_session.add(user)
        db_session.flush()

        # Assign roles, admin by default: the workspace reads are exercised
        # from the widest-privileged seat, while the audit-register tests
        # pass roles=["admin"] explicitly to say "this surface is admin-only
        # since 11.5" instead of silently inheriting whatever the default is.
        for role_name in roles or ["admin"]:
            role = db_session.query(Role).filter(Role.name == role_name).first()
            if not role:
                role = Role(name=role_name, description="Created by workspace tests")
                db_session.add(role)
                db_session.flush()
            db_session.add(UserRole(user_id=user.id, role_id=role.id))

        # Create documents
        for i, status in enumerate(statuses):
            doc = Document(
                organization_id=org.id,
                uploaded_by=user.id,
                file_name=f"doc-{i}.pdf",
                content_type="application/pdf",
                sha256=f"sha256-{i}-{org_slug}",
                size_bytes=1024,
                page_count=1,
                storage_path=f"{org.id}/doc-{i}.pdf",
                status=status,
                parsing_mode="mock",
            )
            db_session.add(doc)

        # Flush, never commit: rows stay inside the per-test transaction so
        # the rollback at teardown removes them for the next test.
        db_session.flush()
        return org, user

    return _seed


# ----------------------------------------------------------------------
# GET /documents/summary
# ----------------------------------------------------------------------


# Update tests to use admin tokens
def test_summary_counts_match_seeded_rows(
    client_with_db: TestClient,
    seed_workspace: Callable,
    create_test_token: Callable,
) -> None:
    """Summary endpoint returns correct counts for seeded documents."""
    org, user = seed_workspace(
        "admin@workspace-test.docextract.ai",
        "workspace-test",
        [
            DocumentStatus.UPLOADED,
            DocumentStatus.QUEUED,
            DocumentStatus.PROCESSING,
            DocumentStatus.NEEDS_REVIEW,
            DocumentStatus.READY_FOR_REVIEW,
            DocumentStatus.APPROVED,
            DocumentStatus.REJECTED,
        ],
    )

    token = create_test_token(user.email)
    headers = auth_header(token)

    response = client_with_db.get("/api/v1/documents/summary", headers=headers)
    assert response.status_code == 200

    data = response.json()
    assert data["total"] == 7
    assert data["awaiting_review"] == 2  # NEEDS_REVIEW + READY_FOR_REVIEW
    assert data["in_pipeline"] == 3  # UPLOADED + QUEUED + PROCESSING
    assert data["approved"] == 1
    assert data["failed"] == 0


def test_summary_excludes_other_orgs_documents(
    client_with_db: TestClient,
    seed_workspace: Callable,
    create_test_token: Callable,
) -> None:
    """Summary only counts documents from the user's organization."""
    org1, user1 = seed_workspace(
        "admin1@multi-org.docextract.ai",
        "org1",
        [DocumentStatus.UPLOADED, DocumentStatus.APPROVED],
    )

    org2, user2 = seed_workspace(
        "admin2@multi-org.docextract.ai",
        "org2",
        [DocumentStatus.UPLOADED, DocumentStatus.UPLOADED, DocumentStatus.APPROVED],
    )

    # Query as user1 - should only see org1's documents
    token = create_test_token(user1.email)
    headers = auth_header(token)

    response = client_with_db.get("/api/v1/documents/summary", headers=headers)
    assert response.status_code == 200

    data = response.json()
    assert data["total"] == 2  # Only org1's documents
    assert data["approved"] == 1


def test_summary_empty_org_reports_zero_buckets(
    client_with_db: TestClient,
    seed_workspace: Callable[..., tuple[Organization, User]],
    create_test_token: Callable[..., str],
) -> None:
    """A fresh org sees honest zeros, not an error or a null."""
    _, user = seed_workspace("fresh@t.dev", "fresh-org", [])
    token = create_test_token(user.email)

    response = client_with_db.get("/api/v1/documents/summary", headers=auth_header(token))

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 0
    assert body["by_status"] == {}
    assert body["awaiting_review"] == 0


# ----------------------------------------------------------------------
# GET /review/queue
# ----------------------------------------------------------------------


def test_review_queue_returns_only_reviewable_statuses(
    client_with_db: TestClient,
    seed_workspace: Callable,
    create_test_token: Callable,
) -> None:
    """Review queue only returns documents in reviewable statuses."""
    org, user = seed_workspace(
        "admin@review-queue.docextract.ai",
        "review-queue",
        [
            DocumentStatus.UPLOADED,
            DocumentStatus.QUEUED,
            DocumentStatus.PROCESSING,
            DocumentStatus.NEEDS_REVIEW,
            DocumentStatus.READY_FOR_REVIEW,
            DocumentStatus.APPROVED,
            DocumentStatus.REJECTED,
            DocumentStatus.FAILED,
        ],
    )

    token = create_test_token(user.email)
    headers = auth_header(token)

    response = client_with_db.get("/api/v1/review/queue", headers=headers)
    assert response.status_code == 200

    data = response.json()
    # Only NEEDS_REVIEW and READY_FOR_REVIEW should appear
    assert data["total"] == 2

    statuses = {doc["status"] for doc in data["documents"]}
    assert statuses == {"needs_review", "ready_for_review"}


def test_review_queue_is_org_scoped(
    client_with_db: TestClient,
    seed_workspace: Callable,
    create_test_token: Callable,
) -> None:
    """Review queue only shows documents from the user's organization."""
    org1, user1 = seed_workspace(
        "admin1@scoped-queue.docextract.ai",
        "scoped-queue-1",
        [DocumentStatus.NEEDS_REVIEW],
    )

    org2, user2 = seed_workspace(
        "admin2@scoped-queue.docextract.ai",
        "scoped-queue-2",
        [DocumentStatus.NEEDS_REVIEW, DocumentStatus.READY_FOR_REVIEW],
    )

    # Query as user1
    token = create_test_token(user1.email)
    headers = auth_header(token)

    response = client_with_db.get("/api/v1/review/queue", headers=headers)
    assert response.status_code == 200

    data = response.json()
    assert data["total"] == 1  # Only org1's document


def test_review_queue_empty_is_an_empty_list(
    client_with_db: TestClient,
    seed_workspace: Callable,
    create_test_token: Callable,
) -> None:
    """Review queue returns empty list when no documents need review."""
    org, user = seed_workspace(
        "admin@empty-queue.docextract.ai",
        "empty-queue",
        [DocumentStatus.APPROVED, DocumentStatus.REJECTED],
    )

    token = create_test_token(user.email)
    headers = auth_header(token)

    response = client_with_db.get("/api/v1/review/queue", headers=headers)
    assert response.status_code == 200

    data = response.json()
    assert data["total"] == 0
    assert data["documents"] == []


# ----------------------------------------------------------------------
# GET /exports
# ----------------------------------------------------------------------


def test_org_exports_include_document_file_name_and_are_org_scoped(
    client_with_db: TestClient,
    db_session: Session,
    seed_workspace: Callable[..., tuple[Organization, User]],
    create_test_token: Callable[..., str],
) -> None:
    """The register carries the joined file name and stays org-scoped."""
    org, user = seed_workspace("exports@t.dev", "exports-org", [DocumentStatus.APPROVED])
    foreign_org, foreign_user = seed_workspace(
        "foreign-exports@t.dev", "foreign-exports-org", [DocumentStatus.APPROVED]
    )
    mine = (
        db_session.execute(select(Document).where(Document.organization_id == org.id))
        .scalars()
        .first()
    )
    theirs = (
        db_session.execute(select(Document).where(Document.organization_id == foreign_org.id))
        .scalars()
        .first()
    )

    db_session.add(
        Export(
            organization_id=org.id,
            document_id=mine.id,
            requested_by=user.id,
            format=ExportFormat.JSON,
            status=ExportStatus.COMPLETED,
            row_count=3,
            storage_path=f"{org.id}/{uuid_module.uuid4()}.json",
            expires_at=datetime.now(UTC) + timedelta(days=7),
        )
    )
    db_session.add(
        Export(
            organization_id=foreign_org.id,
            document_id=theirs.id,
            requested_by=foreign_user.id,
            format=ExportFormat.CSV,
            status=ExportStatus.COMPLETED,
            row_count=9,
            storage_path=f"{foreign_org.id}/{uuid_module.uuid4()}.csv",
        )
    )
    db_session.flush()
    token = create_test_token(user.email)

    response = client_with_db.get("/api/v1/exports", headers=auth_header(token))

    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1  # the foreign org's export is absent
    row = body[0]
    assert row["document_id"] == str(mine.id)
    assert row["document_file_name"] == "doc-0.pdf"
    assert row["format"] == "json"
    assert row["status"] == "completed"
    assert row["row_count"] == 3


def test_org_exports_empty_is_an_empty_list(
    client_with_db: TestClient,
    seed_workspace: Callable[..., tuple[Organization, User]],
    create_test_token: Callable[..., str],
) -> None:
    """An org with no exports answers an honest empty list."""
    _, user = seed_workspace("no-exports@t.dev", "no-exports-org", [DocumentStatus.APPROVED])
    token = create_test_token(user.email)

    response = client_with_db.get("/api/v1/exports", headers=auth_header(token))

    assert response.status_code == 200
    assert response.json() == []


# ----------------------------------------------------------------------
# GET /audit/logs
# ----------------------------------------------------------------------


def test_org_audit_logs_newest_first_and_org_scoped(
    client_with_db: TestClient,
    db_session: Session,
    seed_workspace: Callable[..., tuple[Organization, User]],
    create_test_token: Callable[..., str],
) -> None:
    """The org trail is newest first and hides a foreign org's rows."""
    # The audit register is admin-only since 11.5 (audit:read), so the
    # caller here is the admin — the least-privileged role that may read it.
    org, user = seed_workspace("audit@t.dev", "audit-org", [], roles=["admin"])
    foreign_org, _ = seed_workspace("foreign-audit@t.dev", "foreign-audit-org", [])

    base = datetime.now(UTC)
    rows = [
        AuditLog(
            organization_id=org.id,
            actor_user_id=user.id,
            action="document.approved",
            entity_type="document",
            entity_id=str(mine_id := uuid_module.uuid4()),
            metadata_json={},
            created_at=base - timedelta(seconds=i),
        )
        for i in range(3)
    ]
    rows.append(
        AuditLog(
            organization_id=foreign_org.id,
            actor_user_id=None,
            action="job.completed",
            entity_type="extraction_job",
            entity_id=str(uuid_module.uuid4()),
            metadata_json={},
            created_at=base,
        )
    )
    db_session.add_all(rows)
    db_session.flush()
    token = create_test_token(user.email)

    response = client_with_db.get("/api/v1/audit/logs", headers=auth_header(token))

    assert response.status_code == 200
    body = response.json()
    assert len(body) == 3  # the foreign org's newest row is absent
    actions = [row["action"] for row in body]
    assert actions == ["document.approved"] * 3
    stamps = [row["created_at"] for row in body]
    assert stamps == sorted(stamps, reverse=True)  # newest first
    assert str(mine_id) in {row["entity_id"] for row in body}


def test_org_audit_logs_empty_is_an_empty_list(
    client_with_db: TestClient,
    seed_workspace: Callable[..., tuple[Organization, User]],
    create_test_token: Callable[..., str],
) -> None:
    """An org with no history answers an honest empty list."""
    # Admin caller: the register is admin-only since 11.5 (audit:read).
    _, user = seed_workspace("quiet@t.dev", "quiet-org", [], roles=["admin"])
    token = create_test_token(user.email)

    response = client_with_db.get("/api/v1/audit/logs", headers=auth_header(token))

    assert response.status_code == 200
    assert response.json() == []


# ----------------------------------------------------------------------
# Unauthenticated: no numbers without a token (parametrized over all four).
# ----------------------------------------------------------------------


@pytest.mark.parametrize(
    "path",
    [
        "/api/v1/documents/summary",
        "/api/v1/review/queue",
        "/api/v1/exports",
        "/api/v1/audit/logs",
    ],
)
def test_new_endpoints_reject_missing_token(client_with_db: TestClient, path: str) -> None:
    """Every workspace read demands a Bearer token — 401, not data."""
    response = client_with_db.get(path)

    assert response.status_code == 401
    assert response.json()["error"]["code"] == "NOT_AUTHENTICATED"
