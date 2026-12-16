# docextract-ai/apps/api/app/services/users.py

"""User management services (Phase 12): the admin's people operations.

Everything here is org-scoped by the caller's organization, and a foreign
organization's user is indistinguishable from a missing one: the loader
returns 404 (never a 403) so a caller cannot use the endpoint as an
existence oracle for other tenants — the OWASP access-control rule the
read surfaces already follow.

Mutations write an audit row in the caller's transaction (the route
commits, the same boundary every mutating endpoint in this API uses), so
"who changed whose role, and when" is answerable from the trail alone —
which is also what the per-user activity read serves.

Soft delete is ``is_active = False``: the ``users`` table has no
``deleted_at`` column, and deactivation is the mechanism the auth chain
already honors (``get_current_user`` refuses inactive rows), so a
deactivated user disappears from every future request without losing
their audit history.
"""

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import AuditLog, Role, User, UserRole
from app.domain.enums import RoleName
from app.errors import NotFoundException, ValidationException
from app.schemas.users import UserCreateIn, UserOut, UserUpdateIn

#: The copy for the self-deactivation guard. One constant because the
#: service and the tests must agree on the exact sentence the user sees.
CANNOT_DEACTIVATE_YOURSELF = "Cannot deactivate yourself"


def list_users(
    db: Session,
    actor: User,
    *,
    search: str | None = None,
    role: RoleName | None = None,
    status: str | None = None,
) -> list[UserOut]:
    """List the org's users with their roles, filtered, in a stable order.

    All filtering happens in the WHERE clause (search, status, role), so
    the response is exactly what the database matched — the client never
    receives a broader list to filter itself. Roles are fetched in one
    extra query for the whole result set rather than one per user, so the
    org roster costs two queries regardless of headcount.
    """
    stmt = (
        select(User)
        .where(User.organization_id == actor.organization_id)
        .order_by(User.created_at, User.email)
    )
    if search:
        # One substring across both identity fields: the admin types a name
        # fragment or an email fragment and cannot tell which they typed.
        pattern = f"%{search}%"
        stmt = stmt.where(User.full_name.ilike(pattern) | User.email.ilike(pattern))
    if status == "active":
        stmt = stmt.where(User.is_active.is_(True))
    elif status == "inactive":
        stmt = stmt.where(User.is_active.is_(False))
    if role is not None:
        # Membership in the requested role, as a subquery: users are listed
        # because a row says they hold the role, not because of a join that
        # would duplicate a multi-role user once per role.
        stmt = stmt.where(
            User.id.in_(
                select(UserRole.user_id)
                .join(Role, Role.id == UserRole.role_id)
                .where(Role.name == role)
            )
        )
    users = list(db.execute(stmt).scalars())

    # The roster's roles, one query for every listed user (empty result
    # sets included — the IN clause is simply never satisfied).
    roles_by_user: dict[uuid.UUID, list[str]] = {}
    if users:
        rows = db.execute(
            select(UserRole.user_id, Role.name)
            .join(Role, Role.id == UserRole.role_id)
            .where(UserRole.user_id.in_([user.id for user in users]))
            .order_by(Role.name)
        ).all()
        for user_id, role_name in rows:
            roles_by_user.setdefault(user_id, []).append(role_name)

    return [
        UserOut(
            id=user.id,
            email=user.email,
            full_name=user.full_name,
            is_active=user.is_active,
            roles=roles_by_user.get(user.id, []),
            created_at=user.created_at,
        )
        for user in users
    ]


def create_user(db: Session, actor: User, request: UserCreateIn) -> UserOut:
    """Add one person to the organization with their first role.

    Pre-checks what the database could also reject: a duplicate email inside
    the org (the unique constraint exists, but a clean 400 beats an
    IntegrityError 500) and a role the seed never created. The Supabase
    auth account is created outside this API (the same pairing the seed
    documents) — this creates the workspace record the account maps to.
    """
    existing = db.execute(
        select(User).where(
            User.organization_id == actor.organization_id, User.email == request.email
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise ValidationException(
            message="This email is already a member of the organization",
            details={"email": request.email},
        )

    role = _role_by_name(db, request.role)
    created = User(
        organization_id=actor.organization_id,
        email=request.email,
        full_name=request.full_name,
        is_active=True,
    )
    db.add(created)
    db.flush()  # Assigns created.id before the UserRole row references it.
    db.add(UserRole(user_id=created.id, role_id=role.id, assigned_by=actor.id))
    db.add(
        _audit_row(
            actor,
            created,
            action="user.created",
            details={"email": request.email, "full_name": request.full_name, "role": role.name},
        )
    )
    return UserOut(
        id=created.id,
        email=created.email,
        full_name=created.full_name,
        is_active=created.is_active,
        roles=[role.name],
        created_at=created.created_at,
    )


def update_user(db: Session, actor: User, user_id: uuid.UUID, request: UserUpdateIn) -> UserOut:
    """Change one user's role and/or activation status.

    Role changes replace the assignment set (the product's model is one
    role per person — the join table is general, the admin surface is not),
    and a no-op update (same role, same status) writes no audit row: the
    trail records what changed, not every form submitted.
    """
    target = _org_user(db, actor, user_id)

    if request.is_active is False and target.id == actor.id:
        # The one rule the caller cannot break: deactivating yourself
        # removes your own ability to fix it (get_current_user refuses
        # inactive rows), so the guard is server-side, not a hidden button.
        raise ValidationException(
            message=CANNOT_DEACTIVATE_YOURSELF,
            details={"user_id": str(target.id)},
        )

    changes: dict[str, object] = {}
    if request.role is not None:
        role = _role_by_name(db, request.role)
        assignments = list(
            db.execute(select(UserRole).where(UserRole.user_id == target.id)).scalars()
        )
        if role.id not in {assignment.role_id for assignment in assignments}:
            # Replace, not append: assign the new role and drop the old
            # ones in the same transaction, so the user is never without a
            # role (or holding two) between statements.
            for assignment in assignments:
                db.delete(assignment)
            db.add(UserRole(user_id=target.id, role_id=role.id, assigned_by=actor.id))
            changes["role"] = role.name
    if request.is_active is not None and request.is_active != target.is_active:
        target.is_active = request.is_active
        changes["is_active"] = request.is_active

    if changes:
        db.add(_audit_row(actor, target, action="user.updated", details={"changes": changes}))

    # Flush changes before _user_out queries the updated roles
    db.flush()

    return _user_out(db, target)


def deactivate_user(db: Session, actor: User, user_id: uuid.UUID) -> None:
    """Soft-delete one user: deactivate, keep every audit fact.

    Idempotent on purpose — deactivating an already-inactive user is the
    state the caller asked for, not an error, and re-deleting writes no
    second audit row for a change that did not happen.
    """
    target = _org_user(db, actor, user_id)
    if target.id == actor.id:
        raise ValidationException(
            message=CANNOT_DEACTIVATE_YOURSELF,
            details={"user_id": str(target.id)},
        )
    if target.is_active:
        target.is_active = False
        db.add(_audit_row(actor, target, action="user.deactivated", details={}))


def list_user_activity(
    db: Session, actor: User, user_id: uuid.UUID, skip: int, limit: int
) -> list[AuditLog]:
    """One user's audit rows — their actions, not actions about them.

    Scoped by organization AND actor, so the trail answers "what did this
    person do" without leaking another org's rows even if ids collide
    across tenants (they cannot — but the filter never depends on that).
    """
    target = _org_user(db, actor, user_id)
    return list(
        db.execute(
            select(AuditLog)
            .where(
                AuditLog.organization_id == actor.organization_id,
                AuditLog.actor_user_id == target.id,
            )
            .order_by(AuditLog.created_at.desc())
            .offset(skip)
            .limit(limit)
        ).scalars()
    )


def _org_user(db: Session, actor: User, user_id: uuid.UUID) -> User:
    """(Internal) load one user inside the caller's organization, or 404.

    A user outside the caller's org is reported exactly like a missing
    one: 404, never 403, so the endpoint cannot be used to confirm that a
    user id exists in another tenant.
    """
    target = db.execute(
        select(User).where(User.id == user_id, User.organization_id == actor.organization_id)
    ).scalar_one_or_none()
    if target is None:
        raise NotFoundException(details={"user_id": str(user_id)})
    return target


def _role_by_name(db: Session, role_name: RoleName) -> Role:
    """(Internal) load the Role row, or explain why it is missing.

    The seed creates all four roles; a miss here means the database was
    never seeded, and assigning an unseeded role would produce a user who
    authenticates but holds nothing — worse than refusing.
    """
    role = db.execute(select(Role).where(Role.name == role_name)).scalar_one_or_none()
    if role is None:
        raise ValidationException(
            message="This role does not exist in the database",
            details={"role": role_name.value},
        )
    return role


def _audit_row(actor: User, target: User, *, action: str, details: dict[str, Any]) -> AuditLog:
    """(Internal) the audit row every user mutation appends.

    One constructor for the three mutation sites, so the trail's shape
    (organization, actor, action, "user" entity, the target's id) cannot
    drift between create, update, and deactivate.
    """
    return AuditLog(
        organization_id=actor.organization_id,
        actor_user_id=actor.id,
        action=action,
        entity_type="user",
        entity_id=target.id,
        metadata_json=details,
    )


def _user_out(db: Session, user: User) -> UserOut:
    """(Internal) the response model with the user's current roles."""
    role_names = list(
        db.execute(
            select(Role.name)
            .join(UserRole, UserRole.role_id == Role.id)
            .where(UserRole.user_id == user.id)
            .order_by(Role.name)
        ).scalars()
    )
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        is_active=user.is_active,
        roles=role_names,
        created_at=user.created_at,
    )
