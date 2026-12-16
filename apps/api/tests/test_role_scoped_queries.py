# docextract-ai/apps/api/tests/test_role_scoped_queries.py

"""Phase 11.5 service-level tests: the ``scope`` parameter narrows the
workspace read models' WHERE clauses, so a row the caller may not read is
absent from what the database returns — never fetched and filtered
afterward.

Seeds rows directly through the ORM (documents in several states,
uploaded by different users) and asserts on the services the endpoints
delegate to, because the guarantee under test is the query's, not the
route's.

Conftest fixtures used: ``db_session``, ``organization``, ``admin_user``,
``uploader_user``, ``other_uploader_user`` (users in one org), plus the
local factories below. If your conftest names the users differently, alias
them — only ``organization`` and ``db_session`` shapes are assumed.
"""

import pytest

from app.db.models import Document
from app.domain.enums import DocumentStatus
from app.schemas.documents_list import DocumentsListQuery
from app.services.workspace import documents_summary, list_review_queue

# Statuses chosen to land one row in each summary bucket the dashboards read.
SEEDED_STATUSES = (
    DocumentStatus.UPLOADED,  # in_pipeline
    DocumentStatus.PROCESSING,  # in_pipeline
    DocumentStatus.NEEDS_REVIEW,  # awaiting_review
    DocumentStatus.APPROVED,  # approved
    DocumentStatus.FAILED,  # failed
)


def _document(organization_id, uploaded_by, status, name):
    return Document(
        organization_id=organization_id,
        uploaded_by=uploaded_by,
        file_name=f"{name}.pdf",
        content_type="application/pdf",
        sha256=f"{name:0<64}"[:64],
        size_bytes=1024,
        storage_path=f"org/{name}.pdf",
        status=status,
    )


@pytest.fixture
def seeded_documents(db_session, organization, uploader_user, other_uploader_user):
    """Five states × two uploaders: enough to prove every scope's WHERE clause.

    ``uploader_user`` owns one row in every seeded status;
    ``other_uploader_user`` owns one approved row — the row that must be
    invisible in 'own' scope and visible in 'all'.

    The org's documents are deleted first: committed rows from a polluted
    earlier run would otherwise inflate the scope counts this fixture
    asserts on.
    """
    db_session.query(Document).filter(Document.organization_id == organization.id).delete()
    for index, status in enumerate(SEEDED_STATUSES):
        db_session.add(
            _document(organization.id, uploader_user.id, status, f"own-{status.value}-{index}")
        )
    db_session.add(
        _document(
            organization.id,
            other_uploader_user.id,
            DocumentStatus.APPROVED,
            "other-approved",
        )
    )
    db_session.flush()
    return uploader_user


class TestDocumentsSummaryScope:
    def test_own_scope_counts_only_the_callers_uploads(
        self, db_session, organization, seeded_documents
    ):
        summary = documents_summary(db_session, seeded_documents, scope="own")
        assert summary.total == len(SEEDED_STATUSES)
        assert summary.in_pipeline == 2
        assert summary.awaiting_review == 1
        assert summary.approved == 1
        assert summary.failed == 1

    def test_all_scope_counts_every_org_document(self, db_session, organization, seeded_documents):
        summary = documents_summary(db_session, seeded_documents, scope="all")
        assert summary.total == len(SEEDED_STATUSES) + 1  # + other uploader's approved
        assert summary.approved == 2

    def test_approved_scope_sees_only_approved_output(
        self, db_session, organization, seeded_documents
    ):
        summary = documents_summary(db_session, seeded_documents, scope="approved")
        assert summary.total == 2
        assert summary.approved == 2
        assert summary.in_pipeline == 0
        assert summary.awaiting_review == 0
        assert summary.failed == 0

    def test_buckets_agree_with_by_status(self, db_session, organization, seeded_documents):
        for scope in ("own", "all", "approved"):
            summary = documents_summary(db_session, seeded_documents, scope=scope)
            assert summary.total == sum(summary.by_status.values())


class TestReviewQueueScope:
    def test_queue_defaults_to_the_org_worklist(self, db_session, organization, seeded_documents):
        queue = list_review_queue(db_session, seeded_documents, DocumentsListQuery())
        # needs_review (own) is the only reviewable row in the seed.
        assert queue.total == 1

    def test_own_scope_narrows_the_queue_to_the_callers_uploads(
        self, db_session, organization, uploader_user, other_uploader_user
    ):
        db_session.add(
            _document(
                organization.id,
                other_uploader_user.id,
                DocumentStatus.READY_FOR_REVIEW,
                "other-reviewable",
            )
        )
        db_session.flush()
        queue = list_review_queue(db_session, uploader_user, DocumentsListQuery(), scope="own")
        assert queue.total == 0  # the other uploader's reviewable row is absent

    def test_all_scope_keeps_the_org_worklist(
        self, db_session, organization, uploader_user, other_uploader_user
    ):
        # Clear first: with seeded rows present the org worklist also holds
        # the own uploader's needs_review row, so count from a known world.
        db_session.query(Document).filter(Document.organization_id == organization.id).delete()
        db_session.add(
            _document(
                organization.id,
                other_uploader_user.id,
                DocumentStatus.READY_FOR_REVIEW,
                "other-reviewable",
            )
        )
        db_session.flush()
        queue = list_review_queue(db_session, uploader_user, DocumentsListQuery(), scope="all")
        assert queue.total == 1
