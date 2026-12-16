# docextract-ai/apps/api/app/services/workspace.py

"""Read services for the workspace surfaces (Phase 9D; 11.5 adds scoping).

Four org-scoped read models, one per screen the web app gained: the
documents summary (GROUP BY, derived buckets), the review queue (the
register's shape filtered to reviewable statuses), the org-wide export
register (Export joined to its document's file name), and the org-wide
audit trail (the same rows the per-document timeline shows, unfiltered by
entity). All follow the house conventions: org scoping in the WHERE
clause (a foreign org's rows are simply absent), count and page from the
same transaction, newest first, and pagination via the same clamped
``DocumentsListQuery`` the register uses.

Phase 11.5 makes these reads role-aware with a ``scope`` parameter
resolved server-side from the caller's capabilities
(``resolve_document_scope``): 'all' (admin — the whole org), 'own'
(uploader/reviewer — the documents they uploaded), 'approved' (viewer —
the approved output only). The scope narrows the WHERE clause, so a row
the caller may not read is absent from the result set the database
returns — never fetched and filtered afterward (OWASP A01: access control
in the query, not around it).
"""

from typing import Literal

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

from app.db.models import Document, User
from app.domain.enums import DocumentScope, DocumentStatus
from app.schemas.documents_list import DocumentsListOut, DocumentsListQuery
from app.schemas.documents_summary import DocumentsSummaryOut

# The statuses a reviewer must act on: the review queue's WHERE clause.
REVIEWABLE_STATUSES: tuple[DocumentStatus, ...] = (
    DocumentStatus.NEEDS_REVIEW,
    DocumentStatus.READY_FOR_REVIEW,
)

# The statuses the pipeline still owns — mid-flight documents.
PIPELINE_STATUSES: tuple[DocumentStatus, ...] = (
    DocumentStatus.UPLOADED,
    DocumentStatus.QUEUED,
    DocumentStatus.PROCESSING,
)


def document_scope_filters(user: User, scope: DocumentScope) -> list[ColumnElement[bool]]:
    """WHERE fragments narrowing documents to one scope's rows.

    Shared by every scoped documents read (summary, register, single-row
    lookups) so the three scopes mean the same thing everywhere:
    ``own`` keeps the caller's uploads, ``approved`` keeps the org's
    approved documents (a viewer's whole readable world), and ``all``
    adds nothing — the organization filter every caller gets is already
    the admin's contract.
    """
    if scope == "own":
        return [Document.uploaded_by == user.id]
    if scope == "approved":
        return [Document.status == DocumentStatus.APPROVED]
    return []


def documents_summary(db: Session, user: User, scope: DocumentScope = "all") -> DocumentsSummaryOut:
    """Return the caller's document counts for one scope: per status plus derived buckets.

    One GROUP BY round-trip answers both the raw map and the buckets: the
    database counts rows per status, and the bucket totals are sums over
    that grouped result in Python — no second query, no N+1, and the
    numbers in ``by_status`` and the buckets provably agree because they
    come from the same rows. Statuses with zero documents are absent from
    ``by_status`` (a missing key is the zero).

    Since Phase 11.5 the counts honor ``scope``: a viewer's summary is
    the approved output's summary (in_pipeline and awaiting_review are
    structurally zero there — honest, not hidden), an uploader's is their
    own intake's.
    """
    filters: list[ColumnElement[bool]] = [Document.organization_id == user.organization_id]
    filters.extend(document_scope_filters(user, scope))

    rows = db.execute(
        select(Document.status, func.count()).where(*filters).group_by(Document.status)
    ).all()

    by_status = {status.value: count for status, count in rows}
    return DocumentsSummaryOut(
        total=sum(by_status.values()),
        awaiting_review=sum(by_status.get(status.value, 0) for status in REVIEWABLE_STATUSES),
        in_pipeline=sum(by_status.get(status.value, 0) for status in PIPELINE_STATUSES),
        approved=by_status.get(DocumentStatus.APPROVED.value, 0),
        failed=by_status.get(DocumentStatus.FAILED.value, 0),
        by_status=by_status,
    )


def list_review_queue(
    db: Session,
    user: User,
    query: DocumentsListQuery,
    scope: Literal["all", "own"] = "all",
) -> DocumentsListOut:
    """Return one page of the org's reviewable documents, newest first.

    The queue is its own read model, not a filter the client applies to
    the register: the WHERE clause is server-side (the reviewer's queue
    is a fact about the data, not a preference about the view), and the
    count comes from the same transaction as the rows so the pager's
    "page 1 of N" is true at render time. Newest first matches the
    register's working order — the document that arrived last is the one
    a reviewer most needs to see first.

    ``scope="own"`` narrows the queue to the caller's own uploads inside
    the reviewable statuses; the default ``"all"`` keeps the org-wide
    queue both review-capable roles work from.
    """
    filters: list[ColumnElement[bool]] = [
        Document.organization_id == user.organization_id,
        Document.status.in_(REVIEWABLE_STATUSES),
    ]
    if scope == "own":
        filters.append(Document.uploaded_by == user.id)

    count_row = db.execute(select(func.count()).select_from(Document).where(*filters)).scalar_one()
    rows = (
        db.execute(
            select(Document)
            .where(*filters)
            .order_by(Document.created_at.desc(), Document.id.desc())
            .offset(query.skip)
            .limit(query.limit)
        )
        .scalars()
        .all()
    )

    return DocumentsListOut(documents=rows, total=count_row)
