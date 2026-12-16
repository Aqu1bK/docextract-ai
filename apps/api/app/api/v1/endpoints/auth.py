# docextract-ai/apps/api/app/api/v1/endpoints/auth.py

"""Auth endpoints.

``GET /auth/me`` exists to prove the full auth stack end-to-end: JWT
validation, users-table lookup, role loading, and — since Phase 11.5 —
capability resolution: one request, all four layers. Production endpoints
declare ``require_roles`` / ``require_capabilities`` for authorization;
this one only asks for identity.

The response is a real Pydantic model (``MeOut``) rather than a dict so
the wire shape is validated and documented, and ``capabilities`` rides
along as a computed field derived from the database-loaded roles through
the same table (``ROLE_CAPABILITIES``) the server enforces — the client
renders and guards against exactly what the backend will honor.
"""

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_user, load_role_names
from app.db.models import User
from app.db.session import get_db
from app.schemas.user import MeOut

router = APIRouter()


@router.get("/me", response_model=MeOut)
def get_current_user_info(
    current_user: User = Depends(get_current_user),  # noqa: B008
    db: Session = Depends(get_db),  # noqa: B008
) -> MeOut:
    """Return the authenticated user's identity, roles, and capabilities.

    This endpoint exists to verify the authentication stack works
    end-to-end. Production endpoints use require_roles /
    require_capabilities for authorization.
    """
    return MeOut(
        user_id=current_user.id,
        email=current_user.email,
        full_name=current_user.full_name,
        roles=load_role_names(db, current_user),
    )
