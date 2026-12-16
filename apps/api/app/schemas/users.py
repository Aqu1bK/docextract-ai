# docextract-ai/apps/api/app/schemas/users.py

"""Request and response models for the user management endpoints (Phase 12).

User management is a write surface, so unlike the read models in
``schemas/admin.py`` these carry input models too: the invite form
(``UserCreateIn``) and the edit form (``UserUpdateIn``). Every constraint a
caller can get wrong is declared here as Pydantic validation — FastAPI
turns each into a 422 before any route code runs, so the service layer only
ever sees well-formed requests and spends its exceptions on the questions
validation cannot answer (does this email already exist? is this role
seeded? is the caller deactivating themselves?).
"""

import datetime
import uuid

from pydantic import BaseModel, Field

from app.domain.enums import RoleName

#: Email syntax as a field pattern rather than ``EmailStr`` on purpose:
#: ``EmailStr`` requires the ``email-validator`` package, and Phase 12 adds
#: no new dependencies. The pattern accepts ``local@domain.tld`` addresses
#: (the shape every seeded demo account uses) and rejects the strings the
#: tests pin, which is the whole job here. Swap to ``EmailStr`` if
#: ``pydantic[email]`` is already in the lockfile.
EMAIL_PATTERN = r"^[^@\s]+@[^@\s]+\.[^@\s]+$"


class UserOut(BaseModel):
    """One managed user: identity, status, and the roles they hold.

    ``roles`` (plural, a list) mirrors ``MeOut``'s wire shape instead of
    inventing a singular ``role`` field: ``user_roles`` is a join table and
    a user may hold several assignments, so the response says what is
    actually stored rather than what the table happens to render. The
    admin UI badges each entry.
    """

    id: uuid.UUID
    email: str
    full_name: str
    is_active: bool
    roles: list[str]
    created_at: datetime.datetime


class UserCreateIn(BaseModel):
    """The invite form: who is joining the organization, and with which role.

    ``role`` is the ``RoleName`` enum, not a free string, so a typo'd role
    is a 422 at the boundary — the service can then assume the value is one
    of the four known roles and only check that the roles table was seeded.
    """

    email: str = Field(min_length=3, max_length=255, pattern=EMAIL_PATTERN)
    full_name: str = Field(min_length=1, max_length=255)
    role: RoleName


class UserUpdateIn(BaseModel):
    """The edit form: a new role and/or status, both optional.

    PATCH semantics: only the fields the caller sent change. ``None`` is
    "not sent" here, which ``model_dump(exclude_unset=True)`` in the
    service distinguishes from an explicit value — the reason the endpoint
    validates the model itself rather than accepting a dict.
    """

    role: RoleName | None = None
    is_active: bool | None = None
