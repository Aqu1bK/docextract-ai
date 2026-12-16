# docextract-ai/apps/api/app/api/v1/endpoints/review.py

"""Review endpoints: the human-in-the-loop surface over HTTP.

Reading document data is broad (ADMIN, REVIEWER, UPLOADER, VIEWER —
anyone trusted to see the data the org has); deciding is narrow (ADMIN,
REVIEWER — the two roles whose job is judgment). Every mutating endpoint
commits before responding: the service layer only flushes inside the
caller's transaction, so the endpoint is the transaction boundary where
a review decision either becomes durable together with its
review_action and audit rows, or not at all.

Phase 9D added ``GET /review/queue``: the org's reviewable documents as
their own read model — not a client-side filter on the register, but a
server-side WHERE on the reviewable statuses.

Phase 11.5 narrows the queue itself to the roles whose job it is:
reading the queue now requires the ``documents:view_queue`` capability
(ADMIN, REVIEWER). The queue is a judgment worklist, not information —
an uploader's queue is the documents register (their own uploads), and
a viewer's is the approved output. The decisions the queue feeds were
already gated on the endpoints below; the list now matches them.

Phase 11.7 adds ``POST /review/fields/{id}/revert`` — the reverse half
of reject that reopens a rejected field — and puts every field mutation
behind the document-verdict gate in the service layer (VERDICT_CLOSED
409 once the document is approved or rejected): the row's buttons
hiding is a UI affordance, the 409 is the enforcement.
"""

import uuid

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth.dependencies import require_capabilities, require_roles
from app.db.models import User
from app.db.session import get_db
from app.domain.enums import QueueScope, RoleName
from app.schemas.documents import DocumentOut
from app.schemas.documents_list import DocumentsListOut, DocumentsListQuery
from app.schemas.review import (
    CorrectFieldRequest,
    FieldOut,
    RejectDocumentRequest,
    RejectFieldRequest,
)
from app.services.approval import approve_document, reject_document
from app.services.review import (
    accept_field,
    correct_field,
    list_document_fields,
    reject_field,
    revert_field,
)
from app.services.workspace import list_review_queue

router = APIRouter()


@router.get("/queue", response_model=DocumentsListOut)
def get_review_queue(
    query: DocumentsListQuery = Depends(),  # noqa: B008
    scope: QueueScope = "all",
    user: User = Depends(require_capabilities(["documents:view_queue"])),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> DocumentsListOut:
    """List the organization's reviewable documents, newest first.

    The queue the sidebar's Review item opens: documents in
    needs_review or ready_for_review, org-scoped by the signed-in user's
    organization, readable only by the roles that can work it
    (``documents:view_queue`` — ADMIN and REVIEWER). ``scope="own"``
    narrows the list to the caller's own uploads inside the reviewable
    statuses. The response reuses the register's shape
    (``DocumentsListOut``) so the client renders one document model in
    both places.
    """
    return list_review_queue(db, user, query, scope)


@router.get("/documents/{document_id}/fields", response_model=list[FieldOut])
def get_document_fields(
    document_id: uuid.UUID,
    user: User = Depends(  # noqa: B008
        require_roles(  # noqa: B008
            [RoleName.ADMIN, RoleName.REVIEWER, RoleName.UPLOADER, RoleName.VIEWER]
        )
    ),
    db: Session = Depends(get_db),  # noqa: B008
) -> list[FieldOut]:
    """List every extracted field of one document with its review status.

    The review screen's primary read: the reviewer sees all fields, their
    machine values, confidences, and which still need a decision.
    """
    return [
        FieldOut.model_validate(field) for field in list_document_fields(db, user, str(document_id))
    ]


@router.patch("/fields/{field_id}", response_model=FieldOut)
def patch_field(
    field_id: uuid.UUID,
    req: CorrectFieldRequest,
    user: User = Depends(require_roles([RoleName.ADMIN, RoleName.REVIEWER])),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> FieldOut:
    """Correct one field's value, preserving the machine original.

    The service locks the field row, copies the machine value into
    ``original_value_text``, applies the reviewer's replacement, and writes
    the review_action and audit rows in the same transaction this endpoint
    commits.
    """
    field = correct_field(db, user, str(field_id), req.value, req.reason)
    db.commit()
    return FieldOut.model_validate(field)


@router.post("/fields/{field_id}/accept", response_model=FieldOut)
def post_accept_field(
    field_id: uuid.UUID,
    user: User = Depends(require_roles([RoleName.ADMIN, RoleName.REVIEWER])),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> FieldOut:
    """Accept one field's machine value unchanged.

    Acceptance is a decision without an edit; it exists as its own endpoint
    so the audit trail distinguishes "the human endorsed the machine" from
    "the human replaced the machine".
    """
    field = accept_field(db, user, str(field_id))
    db.commit()
    return FieldOut.model_validate(field)


@router.post("/fields/{field_id}/reject", response_model=FieldOut)
def post_reject_field(
    field_id: uuid.UUID,
    req: RejectFieldRequest,
    user: User = Depends(require_roles([RoleName.ADMIN, RoleName.REVIEWER])),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> FieldOut:
    """Reject one field: clear its value, keep the machine original.

    The cleared value keeps rejected fields out of exports by data, not
    by filtering: there is simply nothing to export for a rejected field.
    """
    field = reject_field(db, user, str(field_id), req.reason)
    db.commit()
    return FieldOut.model_validate(field)


@router.post("/fields/{field_id}/revert", response_model=FieldOut)
def post_revert_field(
    field_id: uuid.UUID,
    user: User = Depends(require_roles([RoleName.ADMIN, RoleName.REVIEWER])),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> FieldOut:
    """Revert a rejected field: restore the machine value, return to pending.

    The undo half of reject — only reachable from ``rejected``, and only
    while the document is still reviewable. The service restores the
    preserved ``original_value_text`` into ``value_text`` and writes the
    review_action and audit rows in the same transaction this endpoint
    commits, so a reopen is as traceable as the rejection it reverses.
    """
    field = revert_field(db, user, str(field_id))
    db.commit()
    return FieldOut.model_validate(field)


@router.post("/documents/{document_id}/approve", response_model=DocumentOut)
def post_approve_document(
    document_id: uuid.UUID,
    user: User = Depends(require_roles([RoleName.ADMIN, RoleName.REVIEWER])),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> DocumentOut:
    """Approve a document after its blocking conditions are all clear.

    The eligibility check runs inside the document's FOR UPDATE lock, so
    the verdict is formed on data that cannot be concurrently edited.
    """
    document = approve_document(db, user, str(document_id))
    db.commit()
    return DocumentOut.model_validate(document)


@router.post("/documents/{document_id}/reject", response_model=DocumentOut)
def post_reject_document(
    document_id: uuid.UUID,
    req: RejectDocumentRequest,
    user: User = Depends(require_roles([RoleName.ADMIN, RoleName.REVIEWER])),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> DocumentOut:
    """Reject a document: mark its extraction unusable for export.

    The optional reason travels into the audit row verbatim, so the
    rejection can be explained months later without guessing.
    """
    document = reject_document(db, user, str(document_id), req.reason)
    db.commit()
    return DocumentOut.model_validate(document)
