# docextract-ai/apps/api/app/domain/enums.py

"""Domain enums: the closed vocabularies of DocExtract AI.

These enums live in ``app.domain``, outside the SQLAlchemy models in
``app.db.models``, on purpose. Pydantic response schemas (Phase 4+), the
database models, and future worker code all need the exact same value sets,
and if the models owned the enums, importing them from a schema module would
drag the whole ORM (and its engine) into every import chain. A shared
vocabulary module keeps the dependency graph flat: schemas, models, and
migrations all import ``app.domain.enums`` and nothing else.

Each class subclasses ``str`` as well as ``Enum`` (``StrEnum``, Python 3.11+)
so every member IS its own string value: serialization, logging, and
SQLAlchemy column values all use the same literal without a conversion layer.

Phase 11.5 added the RBAC vocabulary to this module: the
``ROLE_CAPABILITIES`` table (roles are assignment, capabilities are checks —
components ask ``can the caller do X?``, never ``is the caller an admin?``)
and the ``DocumentScope`` literal with the two pure functions that interpret
them. The functions live beside the data they interpret so the union rule
and the scope-precedence rule each exist exactly once, for the dependency
layer, the /auth/me response model, and the tests to share.

Phase 12 added ``users:manage`` — the gate the users administration surface
checks. Phase 12.6 removed the settings vocabulary (the ``ExtractionMode``
enum and the ``settings:manage`` capability) together with the Settings
feature itself: deploy-varying configuration belongs to environment
variables, not a tenant-scoped page (ADR-008). A capability with no route
behind it is a promise nothing keeps, so it left in the same commit.
"""

from collections.abc import Iterable
from enum import StrEnum
from typing import Literal


class RoleName(StrEnum):
    """The four roles a user can hold inside an organization."""

    ADMIN = "admin"
    REVIEWER = "reviewer"
    UPLOADER = "uploader"
    VIEWER = "viewer"


class DocumentStatus(StrEnum):
    """Lifecycle of a document from upload through review to archive."""

    UPLOADED = "uploaded"
    QUEUED = "queued"
    PROCESSING = "processing"
    NEEDS_REVIEW = "needs_review"
    READY_FOR_REVIEW = "ready_for_review"
    APPROVED = "approved"
    REJECTED = "rejected"
    FAILED = "failed"
    ARCHIVED = "archived"


class JobStatus(StrEnum):
    """Lifecycle of an extraction job on the PostgreSQL queue."""

    PENDING = "pending"
    LEASED = "leased"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
    RETRY_SCHEDULED = "retry_scheduled"


class FieldReviewStatus(StrEnum):
    """Review state of one extracted field or table."""

    PENDING = "pending"
    ACCEPTED = "accepted"
    CORRECTED = "corrected"
    REJECTED = "rejected"
    MISSING = "missing"


class ExportFormat(StrEnum):
    """Supported export output formats."""

    JSON = "json"
    CSV = "csv"


class ExportStatus(StrEnum):
    """Lifecycle of an export request."""

    PENDING = "pending"
    COMPLETED = "completed"
    FAILED = "failed"


# ---------------------------------------------------------------------------
# Capability-based RBAC (Phase 11.5)
# ---------------------------------------------------------------------------

#: The widest set of documents a caller may read, resolved from capabilities.
#: ``all`` = the organization's documents (admin); ``own`` = documents the
#: caller uploaded (uploader/reviewer); ``approved`` = approved documents only
#: (viewer). A scope, not a role: the same word narrows the summary, the
#: register, and the single-document reads.
DocumentScope = Literal["all", "own", "approved"]

#: The review queue's narrower variant: the queue is a judgment worklist, so
#: it only distinguishes the org's queue (``all``) from the caller's own
#: uploads inside it (``own``); "approved" is not a state a queue row has.
QueueScope = Literal["all", "own"]

#: Roles each mapped to the capabilities they grant. Keys are ``RoleName``
#: members, which as ``StrEnum`` values hash identically to their plain
#: strings — ``ROLE_CAPABILITIES.get("admin")`` works — so database role
#: names (plain strings from ``load_role_names``) and enum members share one
#: table without a conversion layer.
#:
#: The single source of truth for what each role may do. Endpoints gate on
#: capabilities (``require_capabilities``), the /auth/me response computes
#: them per user, and the web app mirrors this table in
#: ``apps/web/lib/permissions.ts`` — a new role is a data change here plus
#: its mirror, not a sweep of ``role == "x"`` checks through the codebase.
ROLE_CAPABILITIES: dict[str, tuple[str, ...]] = {
    RoleName.ADMIN: (
        "documents:view_approved",
        "documents:upload",
        "documents:view_own",
        "documents:view_queue",
        "documents:view_all",
        "extractions:edit",
        "documents:approve",
        "documents:reject",
        "exports:create",
        "audit:read",
        "jobs:retry",
        "users:manage",
    ),
    RoleName.REVIEWER: (
        "documents:upload",
        "documents:view_own",
        "documents:view_queue",
        "extractions:edit",
        "documents:approve",
        "documents:reject",
        "exports:create",
    ),
    RoleName.UPLOADER: (
        "documents:upload",
        "documents:view_own",
    ),
    RoleName.VIEWER: ("documents:view_approved",),
}


def capabilities_for_roles(role_names: Iterable[str]) -> list[str]:
    """Union of capabilities across the given roles, sorted and deduplicated.

    Pure on purpose: ``/auth/me``'s computed field and the dependency
    layer's database-backed check must produce the same list from the same
    roles, so both call this one function instead of each restating the
    union. Unknown role names contribute nothing (deny by default).
    """
    granted: set[str] = set()
    for role_name in role_names:
        granted.update(ROLE_CAPABILITIES.get(role_name, ()))
    return sorted(granted)


def scope_for_capabilities(capabilities: Iterable[str]) -> DocumentScope:
    """Widest document scope the capabilities permit: all > own > approved.

    Most-permissive wins because roles are additive — an admin who also
    holds the viewer role still reads all documents. A caller with no
    document-view capability resolves to ``approved``, the narrowest read;
    that branch is unreachable through the read endpoints (they gate on
    roles first) and exists so the pure function is total.
    """
    held = set(capabilities)
    if "documents:view_all" in held:
        return "all"
    if "documents:view_own" in held:
        return "own"
    return "approved"
