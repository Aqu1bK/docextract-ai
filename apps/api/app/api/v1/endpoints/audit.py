# docextract-ai/apps/api/app/api/v1/endpoints/audit.py

"""Audit endpoints: reading the append-only trail over HTTP.

One route for Phase 9C: ``GET /audit/documents/{document_id}/logs`` — the
review screen's timeline. The read is org-scoped through the document the
rows describe (the trail itself carries organization_id, but scoping
through the document answers "may this caller read this document's
history?" with the same convention as every other org-scoped read here,
and a foreign document is a 404, not a 403 that confirms existence).

Phase 9D adds ``GET /audit/logs``: the org-wide trail — the same rows
the per-document timeline shows, unfiltered by entity, newest first,
paginated with the register's clamped skip/limit. The org scoping moves
to the trail's own ``organization_id`` column (there is no document to
scope through), and a foreign org simply sees none of the rows: a list
shaped read answers absence, not existence.

Rows are read-only: this router exists so the trail can be queried, and
every write continues to funnel through ``app.services.audit.write_audit_log``
exactly as before.
"""

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.dependencies import require_capabilities, require_roles
from app.db.models import AuditLog, Document, User
from app.db.session import get_db
from app.domain.enums import RoleName
from app.errors import NotFoundException
from app.schemas.audit import AuditLogOut
from app.schemas.documents_list import DocumentsListQuery

router = APIRouter()


@router.get("/logs", response_model=list[AuditLogOut])
def get_org_audit_logs(
    query: DocumentsListQuery = Depends(),  # noqa: B008
    user: User = Depends(require_capabilities(["audit:read"])),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[AuditLogOut]:
    """List the organization's audit logs across all entities, newest first.

    The org-wide trail the sidebar's Audit item opens: system rows and
    human rows together (a worker finishing a job carries a null actor),
    newest first with the id as the tiebreaker, org-scoped by the
    signed-in user's organization. The same rows, the same order, and
    the same response model as the per-document timeline — the org trail
    is that timeline widened, not a different view of history.

    Gated on the ``audit:read`` capability (Phase 11.5 decision: the
    org-wide register is admin oversight, and only the admin role holds
    ``audit:read``) rather than on a role list, so the web app's
    ``requiredCapability: 'audit:read'`` nav gate and this endpoint can
    never disagree about who sees the trail. The per-document timeline
    below stays part of the review surface — reviewers watch the history
    of the document they are working — which is why the two routes do not
    share one gate.
    """
    logs = (
        db.execute(
            select(AuditLog)
            .where(AuditLog.organization_id == user.organization_id)
            .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
            .offset(query.skip)
            .limit(query.limit)
        )
        .scalars()
        .all()
    )
    return [AuditLogOut.model_validate(log) for log in logs]


@router.get("/documents/{document_id}/logs", response_model=list[AuditLogOut])
def get_document_audit_logs(
    document_id: str,
    user: User = Depends(  # noqa: B008
        require_roles(  # noqa: B008
            [RoleName.ADMIN, RoleName.REVIEWER, RoleName.UPLOADER, RoleName.VIEWER]
        )
    ),
    db: Session = Depends(get_db),  # noqa: B008
) -> list[AuditLogOut]:
    """List one document's audit logs, newest first.

    The caller's organization must own the document; the rows returned
    then include every actor's entries (a worker's system rows carry a
    null actor) because the timeline's job is to show what happened,
    not just what the caller did.
    """
    document = db.execute(
        select(Document).where(
            Document.id == document_id,
            Document.organization_id == user.organization_id,
        )
    ).scalar_one_or_none()
    if document is None:
        raise NotFoundException(details={"document_id": document_id})

    logs = (
        db.execute(
            select(AuditLog)
            .where(
                AuditLog.entity_type == "document",
                AuditLog.entity_id == document_id,
            )
            .order_by(AuditLog.created_at.desc())
        )
        .scalars()
        .all()
    )
    return [AuditLogOut.model_validate(log) for log in logs]
