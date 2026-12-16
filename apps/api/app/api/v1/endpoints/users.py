# docextract-ai/apps/api/app/api/v1/endpoints/users.py

"""User management endpoints (Phase 12): the /users surface.

Five routes, one gate: ``users:manage`` (admin today — a future org-admin
role inherits the whole surface with one line in ``ROLE_CAPABILITIES``).
The routes stay thin: parameters and responses are validated at the
boundary, every rule that needs the database lives in
``services/users.py``, and — the house convention — the mutating routes
commit here, the one transaction boundary this API uses, so a user row,
its role assignment, and the audit row describing the change become
durable together or not at all.
"""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.auth.dependencies import require_capabilities
from app.db.models import User
from app.db.session import get_db
from app.domain.enums import RoleName
from app.schemas.audit import AuditLogOut
from app.schemas.users import UserCreateIn, UserOut, UserUpdateIn
from app.services.users import (
    create_user,
    deactivate_user,
    list_user_activity,
    list_users,
    update_user,
)

router = APIRouter()


@router.get("", response_model=list[UserOut])
def get_users(
    search: str | None = Query(default=None, max_length=255),
    role: RoleName | None = Query(default=None),  # noqa: B008
    # Python-side name avoids shadowing the fastapi.status module the
    # decorators below use; the wire stays ?status=active for the client.
    status_filter: Literal["active", "inactive"] | None = Query(default=None, alias="status"),  # noqa: B008
    user: User = Depends(require_capabilities(["users:manage"])),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[UserOut]:
    """List the organization's users, with their roles, in a stable order.

    All three filters (search, role, status) are applied server-side in
    the service's WHERE clause — the response is exactly what matched, so
    the client never receives a broader list to filter itself.
    """
    return list_users(db, user, search=search, role=role, status=status_filter)


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def post_create_user(
    request: UserCreateIn,
    user: User = Depends(require_capabilities(["users:manage"])),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> UserOut:
    """Add one person to the organization with their first role.

    The Supabase auth account is provisioned outside this API (the seed's
    documented pairing); this creates the workspace record — the row that
    maps the account's email to an organization, a name, and a role. A
    duplicate email inside the org is a 400, not a 500: the constraint is
    checked where it can be explained.
    """
    result = create_user(db, user, request)
    db.commit()
    return result


@router.patch("/{user_id}", response_model=UserOut)
def patch_update_user(
    user_id: uuid.UUID,
    request: UserUpdateIn,
    user: User = Depends(require_capabilities(["users:manage"])),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> UserOut:
    """Change one user's role and/or activation status.

    A user outside the caller's organization is a 404, never a 403 —
    cross-tenant ids are indistinguishable from missing ones. The one
    request this refuses outright is deactivating yourself: an admin who
    could deactivate their own account could lock the organization out of
    user management entirely.
    """
    result = update_user(db, user, user_id, request)
    db.commit()
    return result


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_user(
    user_id: uuid.UUID,
    user: User = Depends(require_capabilities(["users:manage"])),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> None:
    """Soft-delete one user: deactivate, keep every audit fact.

    Returns 204 with no body — there is nothing to say that the row's
    absence does not. Re-deleting an already-inactive user is the same
    success, for the same reason.
    """
    deactivate_user(db, user, user_id)
    db.commit()


@router.get("/{user_id}/activity", response_model=list[AuditLogOut])
def get_user_activity(
    user_id: uuid.UUID,
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=20, ge=1, le=100),
    user: User = Depends(require_capabilities(["users:manage"])),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> list[AuditLogOut]:
    """One user's recorded actions, newest first.

    The user's own audit rows (they are the actor), not the trail about
    them — the accountability question an admin asks before changing
    someone's access is "what did this person do", and that is exactly
    the rows this returns.
    """
    return [
        AuditLogOut.model_validate(log)
        for log in list_user_activity(db, user, user_id, skip, limit)
    ]
