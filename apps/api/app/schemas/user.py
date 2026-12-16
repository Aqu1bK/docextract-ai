# docextract-ai/apps/api/app/schemas/user.py

"""Read model for ``GET /auth/me``: identity, roles, derived capabilities (Phase 11.5).

The endpoint used to return a hand-built dict; Phase 11.5 gives it a real
response model so the shape is validated, documented in OpenAPI, and — the
point of the change — carries ``capabilities`` as a Pydantic v2 computed
field: it serializes into every response, never appears in the input schema,
and is derived through the same ``capabilities_for_roles`` the dependency
layer enforces, so the client can never be told a capability the server
would not honor (or vice versa).
"""

import uuid

from pydantic import BaseModel, computed_field

from app.domain.enums import capabilities_for_roles


class MeOut(BaseModel):
    """The signed-in user: identity, roles, and the capabilities those roles grant.

    Field names match the endpoint's existing wire shape (``user_id``,
    ``email``, ``full_name``, ``roles``) so no client changes; only
    ``capabilities`` is added.
    """

    user_id: uuid.UUID
    email: str
    full_name: str | None
    roles: list[str]

    @computed_field  # type: ignore[prop-decorator]
    @property
    def capabilities(self) -> list[str]:
        """Union of capabilities across ``roles``, sorted — output-only.

        Computed, not accepted: a caller can never POST a capability list;
        the roles (loaded from the database by the endpoint) are the only
        input, and the capabilities are what the server will actually
        enforce for those roles.
        """
        return capabilities_for_roles(self.roles)
