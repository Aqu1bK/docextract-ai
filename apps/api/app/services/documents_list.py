# docextract-ai/apps/api/app/services/documents_list.py

"""The documents register's read service (Phase 9B; 11.5 adds scope).

One org-scoped page of documents, newest first — the register every role
browses. Since Phase 11.5 it takes a ``scope`` resolved server-side from
the caller's capabilities (``resolve_document_scope``: 'all' for admin,
'own' for uploader/reviewer, 'approved' for viewer) and narrows the WHERE
clause with it, so the register is one endpoint serving four honestly
different lists — a viewer's "documents" IS the approved output, and the
database says so.

NOTE (Phase 11.5): this file was rewritten from the register's documented
behavior (org scoping, soft-delete exclusion, newest-first, clamped
skip/limit, count in the same transaction) because the original was not
part of the pasted reference set — diff against your repo before applying.
"""

from sqlalchemy import ColumnElement, func, select
from sqlalchemy.orm import Session

from app.db.models import Document, User
from app.domain.enums import DocumentScope
from app.schemas.documents_list import DocumentsListOut, DocumentsListQuery
from app.services.workspace import document_scope_filters


def list_documents(
    db: Session,
    user: User,
    query: DocumentsListQuery,
    scope: DocumentScope = "all",
) -> DocumentsListOut:
    """Return one page of the org's documents narrowed by scope, newest first.

    The count comes from the same transaction as the rows so the pager's
    "page 1 of N" is true at render time; soft-deleted rows stay absent
    (``deleted_at`` exists so audit history outlives the visible record —
    the register shows only the living one); pagination is the query
    model's clamped skip/limit.
    """
    filters: list[ColumnElement[bool]] = [
        Document.organization_id == user.organization_id,
        Document.deleted_at.is_(None),
    ]
    filters.extend(document_scope_filters(user, scope))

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
