"""Read services for the workspace surfaces (Phase 9D).

Four org-scoped read models, one per screen the web app gained: the
documents summary (GROUP BY, derived buckets), the review queue (the
register's shape filtered to reviewable statuses), the org-wide export
register (Export joined to its document's file name), and the org-wide
audit trail (the same rows the per-document timeline shows, unfiltered by
entity). All four follow the house conventions: org scoping in the WHERE
clause (a foreign org's rows are simply absent), count and page from the
same transaction, newest first, and pagination via the same clamped
``DocumentsListQuery`` the register uses.
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db.models import Document, User
from app.domain.enums import DocumentStatus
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


def documents_summary(db: Session, user: User) -> DocumentsSummaryOut:
    """Return the org's document counts: per status plus derived buckets.

    One GROUP BY round-trip answers both the raw map and the buckets: the
    database counts rows per status, and the bucket totals are sums over
    that grouped result in Python — no second query, no N+1, and the
    numbers in ``by_status`` and the buckets provably agree because they
    come from the same rows. Statuses with zero documents are absent from
    ``by_status`` (a missing key is the zero).
    """
    rows = db.execute(
        select(Document.status, func.count())
        .where(Document.organization_id == user.organization_id)
        .group_by(Document.status)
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


def list_review_queue(db: Session, user: User, query: DocumentsListQuery) -> DocumentsListOut:
    """Return one page of the org's reviewable documents, newest first.

    The queue is its own read model, not a filter the client applies to
    the register: the WHERE clause is server-side (the reviewer's queue
    is a fact about the data, not a preference about the view), and the
    count comes from the same transaction as the rows so the pager's
    "page 1 of N" is true at render time. Newest first matches the
    register's working order — the document that arrived last is the one
    a reviewer most needs to see first.
    """
    org_filter = Document.organization_id == user.organization_id

    count_row = db.execute(
        select(func.count())
        .select_from(Document)
        .where(org_filter, Document.status.in_(REVIEWABLE_STATUSES))
    ).scalar_one()
    rows = (
        db.execute(
            select(Document)
            .where(org_filter, Document.status.in_(REVIEWABLE_STATUSES))
            .order_by(Document.created_at.desc(), Document.id.desc())
            .offset(query.skip)
            .limit(query.limit)
        )
        .scalars()
        .all()
    )

    return DocumentsListOut(documents=rows, total=count_row)
