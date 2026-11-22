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
def seed_workspace(db_session: Session) -> Callable[..., tuple[Organization, User]]:
    """Return a helper seeding an org, a viewer user, and documents.

    The user gets the viewer role (the read surface's least-privileged
    caller — if a viewer can read it, every role can), created
    get-or-create like ``seed_test_user`` so the suite works whether or
    not the Phase 3 seed has run. Documents get deterministic file
    names (``doc-<index>.pdf``) and strictly decreasing ``created_at``
    stamps so newest-first ordering is assertable without sleeps. One
    call = one org; calling twice = two orgs, for the org-scoping tests.
    """

    def _seed(
        email: str,
        org_slug: str,
        statuses: list[DocumentStatus],
        base_created_at: datetime | None = None,
    ) -> tuple[Organization, User]:
        org = Organization(name=f"{org_slug} Org", slug=org_slug, settings_json={})
        db_session.add(org)
        db_session.flush()

        user = User(
            organization_id=org.id,
            email=email,
            full_name="Workspace Seeder",
            is_active=True,
        )
        db_session.add(user)
        db_session.flush()

        role = db_session.execute(select(Role).where(Role.name == "viewer")).scalar_one_or_none()
        if role is None:
            role = Role(name="viewer", description="Created by workspace tests")
            db_session.add(role)
            db_session.flush()
        db_session.add(UserRole(user_id=user.id, role_id=role.id))

        base = base_created_at or datetime.now(UTC)
        for index, status in enumerate(statuses):
            db_session.add(
                Document(
                    organization_id=org.id,
                    uploaded_by=user.id,
                    file_name=f"doc-{index}.pdf",
                    content_type="application/pdf",
                    sha256=uuid_module.uuid4().hex,
                    size_bytes=2048,
                    page_count=1,
                    storage_path=f"{org.id}/{uuid_module.uuid4()}.pdf",
                    status=status,
                    parsing_mode="text",
                    created_at=base - timedelta(seconds=index),
                )
            )
        db_session.flush()
        return org, user

    return _seed


# ----------------------------------------------------------------------
# GET /documents/summary
# ----------------------------------------------------------------------


def test_summary_counts_match_seeded_rows(
    client_with_db: TestClient,
    seed_workspace: Callable[..., tuple[Organization, User]],
    create_test_token: Callable[..., str],
) -> None:
    """The summary's buckets and total match the seeded statuses exactly."""
    _, user = seed_workspace(
        "workspace@t.dev",
        "workspace-org",
        [
            DocumentStatus.NEEDS_REVIEW,
            DocumentStatus.READY_FOR_REVIEW,
            DocumentStatus.UPLOADED,
            DocumentStatus.PROCESSING,
            DocumentStatus.APPROVED,
            DocumentStatus.FAILED,
            DocumentStatus.APPROVED,
        ],
    )
    token = create_test_token(user.email)

    response = client_with_db.get("/api/v1/documents/summary", headers=auth_header(token))

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 7
    assert body["awaiting_review"] == 2  # needs_review + ready_for_review
    assert body["in_pipeline"] == 2  # uploaded + processing
    assert body["approved"] == 2
    assert body["failed"] == 1
    assert body["by_status"] == {
        "needs_review": 1,
        "ready_for_review": 1,
        "uploaded": 1,
        "processing": 1,
        "approved": 2,
        "failed": 1,
    }


def test_summary_excludes_other_orgs_documents(
    client_with_db: TestClient,
    seed_workspace: Callable[..., tuple[Organization, User]],
    create_test_token: Callable[..., str],
) -> None:
    """A foreign org's documents do not move the caller's counts."""
    _, user = seed_workspace("mine@t.dev", "mine-org", [DocumentStatus.NEEDS_REVIEW])
    seed_workspace(
        "foreign@t.dev",
        "foreign-org",
        [DocumentStatus.APPROVED, DocumentStatus.APPROVED, DocumentStatus.QUEUED],
    )
    token = create_test_token(user.email)

    response = client_with_db.get("/api/v1/documents/summary", headers=auth_header(token))

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1  # the foreign org's 3 documents are absent
    assert body["approved"] == 0
    assert body["in_pipeline"] == 0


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
    seed_workspace: Callable[..., tuple[Organization, User]],
    create_test_token: Callable[..., str],
) -> None:
    """The queue holds needs_review/ready_for_review rows — nothing else."""
    _, user = seed_workspace(
        "queue@t.dev",
        "queue-org",
        [
            DocumentStatus.NEEDS_REVIEW,
            DocumentStatus.READY_FOR_REVIEW,
            DocumentStatus.APPROVED,
            DocumentStatus.QUEUED,
            DocumentStatus.FAILED,
        ],
    )
    token = create_test_token(user.email)

    response = client_with_db.get("/api/v1/review/queue", headers=auth_header(token))

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 2
    statuses = {document["status"] for document in body["documents"]}
    assert statuses == {"needs_review", "ready_for_review"}


def test_review_queue_is_org_scoped(
    client_with_db: TestClient,
    seed_workspace: Callable[..., tuple[Organization, User]],
    create_test_token: Callable[..., str],
) -> None:
    """A foreign org's reviewable documents never appear in the queue."""
    _, user = seed_workspace("mine-queue@t.dev", "mine-queue-org", [DocumentStatus.NEEDS_REVIEW])
    seed_workspace(
        "foreign-queue@t.dev",
        "foreign-queue-org",
        [DocumentStatus.NEEDS_REVIEW, DocumentStatus.READY_FOR_REVIEW],
    )
    token = create_test_token(user.email)

    response = client_with_db.get("/api/v1/review/queue", headers=auth_header(token))

    assert response.status_code == 200
    body = response.json()
    assert body["total"] == 1  # only the caller org's one reviewable row


def test_review_queue_empty_is_an_empty_list(
    client_with_db: TestClient,
    seed_workspace: Callable[..., tuple[Organization, User]],
    create_test_token: Callable[..., str],
) -> None:
    """A queue with nothing to review answers an honest empty list."""
    _, user = seed_workspace("clear@t.dev", "clear-org", [DocumentStatus.APPROVED])
    token = create_test_token(user.email)

    response = client_with_db.get("/api/v1/review/queue", headers=auth_header(token))

    assert response.status_code == 200
    body = response.json()
    assert body["documents"] == []
    assert body["total"] == 0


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
    org, user = seed_workspace("audit@t.dev", "audit-org", [])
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
    _, user = seed_workspace("quiet@t.dev", "quiet-org", [])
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
