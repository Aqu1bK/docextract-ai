# docextract-ai/apps/api/app/schemas/audit.py

"""Response model for audit log rows.

Audit rows are read-only over the API surface this phase exposes (the
trail is queried for the review history it records); the schema carries
the fields an auditor filters and sorts on — action, entity, actor, and
the structured metadata — with ``from_attributes`` so it serializes
directly from the ORM row.
"""

import datetime
import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict


class AuditLogOut(BaseModel):
    """The public view of one append-only audit row.

    ``actor_user_id`` is nullable because some audited actions are
    system-initiated (a worker finishing a job); the actor is whoever
    held the pen, human or process. ``organization_id`` scopes every
    consumer of the trail — a client rendering the activity feed groups
    by it and a per-user activity read links rows to their actor through
    it — and both must survive serialization: a field absent from the
    response model is dropped by Pydantic even when the ORM row carries
    it, which is exactly how the activity tests' ``KeyError:
    'actor_user_id'`` happened.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organization_id: uuid.UUID
    actor_user_id: uuid.UUID | None = None
    action: str
    entity_type: str
    entity_id: str
    metadata_json: dict[str, Any]
    created_at: datetime.datetime
