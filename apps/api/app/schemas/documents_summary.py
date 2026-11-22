"""Read model for the workspace summary (GET /documents/summary).

Phase 9D's dashboard read: one org-scoped GROUP BY over document statuses
returns every count the dashboard's stat strip shows, in one round-trip.
The three derived buckets (awaiting_review, in_pipeline, approved) are
computed in Python from the grouped rows — the database answers "how many
per status", the domain layer answers "what those statuses mean together".
"""

import pydantic


class DocumentsSummaryOut(pydantic.BaseModel):
    """The organization's document counts, by raw status and by bucket.

    ``by_status`` carries every status the org actually has documents in
    (statuses with zero documents are simply absent — a dashboard renders
    the raw map, a missing key reads as zero). The named buckets are the
    dashboard's four headline tiles: awaiting_review (needs_review +
    ready_for_review), in_pipeline (uploaded + queued + processing),
    approved, and failed. ``total`` is the sum over every status, so it
    never disagrees with ``by_status``.
    """

    total: int
    awaiting_review: int
    in_pipeline: int
    approved: int
    failed: int
    by_status: dict[str, int]
