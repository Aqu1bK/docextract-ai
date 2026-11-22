"""Read models for the workspace surfaces (Phase 9D).

The review queue's list shape reuses ``DocumentsListOut`` — the queue is
the register's shape with a different WHERE clause, so a client renders
one document model in both places. The org-wide export list needs one
shape of its own (an Export joined with its document's file name), and
the org-wide audit trail reuses ``AuditLogOut`` unchanged.

These are read models in the CQRS-lite sense: each screen gets the query
its rendering needs, computed server-side in one round-trip — never a
client-side aggregation over a broader feed.
"""

import uuid

from app.schemas.export import ExportOut


class ExportListItemOut(ExportOut):
    """One export row in the org-wide register, with its document's name.

    ``ExportOut`` carries everything an export is; the org register adds
    only the joined document id and file name, because a list of exports
    without the document they came from is unreadable. The fields stay in
    one flat shape (no nested document object) so the table renders
    straight down its columns.
    """

    document_id: uuid.UUID
    document_file_name: str
