# docextract-ai/scripts/reset_demo.py

"""Reset the hosted demo to a pristine state: truncate, reseed, purge storage.

Idempotent end to end — running it twice leaves the same state (one demo
org, 4 roles, 4 users, 2 sample documents with finished extractions, no
user uploads, no leftover storage objects). Run it:

- after every deploy (Render start command runs it once at boot, optional)
- manually from a developer machine with the session-pooler DATABASE_URL

Why a transaction matters: TRUNCATE + seed must either fully happen or
fully not. A reset that dies between "delete everything" and "reseed"
leaves a public demo with an empty dashboard — the worst state for a
recruiter visit. One transaction guarantees visitors always see either
the old state or the pristine state, never a half-reset.

Foreign keys are handled by truncate order, children first (same order as
``app.db.seed.TRUNCATE_ORDER``), plus CASCADE-constrained child tables.

Usage:
    DATABASE_URL=<session pooler URL> python scripts/reset_demo.py
"""

import sys
from pathlib import Path

# Allow running from the repo root without installing the package: add
# apps/api to sys.path so `app.*` imports resolve.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "apps" / "api"))

import structlog  # noqa: E402
from sqlalchemy import text  # noqa: E402

# Reuse the app's own, already-tested truncate order and seed function —
# the demo reset is a composition of existing primitives, not new logic.
from app.db.seed import TRUNCATE_ORDER, seed as seed_baseline  # noqa: E402
from app.db.session import SessionLocal, engine  # noqa: E402

# scripts/seed_demo.py lives next to this file; import its pieces directly.
from seed_demo import SEED_STORAGE_PREFIX, seed_documents  # noqa: E402

logger = structlog.get_logger(__name__)

# Objects outside _seed/ are user uploads from demo visitors; the reset
# deletes those too (demo data is synthetic, retention policy is 7 days),
# but the purge is by bucket scan, not by path guessing.
PURGE_PREFIXES = (SEED_STORAGE_PREFIX, "")


def purge_bucket_objects() -> int:
    """Delete every object in the documents bucket (demo data is disposable).

    Returns:
        Number of objects deleted. A 404/absent bucket is treated as zero
        objects, not an error — the reset must never fail because storage
        was already empty.
    """
    deleted = 0
    try:
        from app.storage.factory import get_storage_provider

        provider = get_storage_provider()
        # storage3 has no list-and-delete-all convenience on the bucket proxy;
        # the reliable portable route is the provider's own remove() per
        # object discovered via list(). Fall back silently when listing is
        # unavailable (local minio dev), since TRUNCATE already cleared the
        # DB side and orphaned objects are swept by retention policy.
        bucket = provider._client.from_(provider._bucket_id)  # noqa: SLF001 - deliberate internal access
        listing = bucket.list()
        paths = [obj.get("name") for obj in listing if obj.get("name")]
        if paths:
            bucket.remove(paths)
            deleted = len(paths)
    except Exception as exc:  # noqa: BLE001 - reset must not fail on storage
        logger.warning("demo_reset_storage_purge_skipped", error=str(exc))
    return deleted


def reset_demo() -> dict[str, int]:
    """Run the full reset inside ONE database transaction, then purge storage.

    Returns:
        Summary dict for logging: tables truncated, documents seeded,
        storage objects purged.
    """
    session = SessionLocal()
    try:
        with session.begin():
            # 1) Truncate children-first (FK-safe), restarting sequences.
            for table in TRUNCATE_ORDER:
                session.execute(text(f'TRUNCATE TABLE "{table}" RESTART IDENTITY CASCADE'))

            # 2) Baseline (org, roles, users) + sample documents + fields.
            seed_documents(session)

        # 3) Storage: purge AFTER the DB commit so a failed DB transaction
        #    never leaves the bucket purged while rows still point at it.
        purged = purge_bucket_objects()

        summary = {
            "tables_truncated": len(TRUNCATE_ORDER),
            "documents_seeded": 2,
            "storage_objects_purged": purged,
        }
        logger.info("demo_reset_completed", **summary)
        return summary
    finally:
        session.close()
        engine.dispose()


def main() -> int:
    """CLI entry: reset + reseed; exit 0 on success, 1 on failure."""
    try:
        reset_demo()
        return 0
    except Exception as exc:  # noqa: BLE001 - report, then exit non-zero
        logger.error("demo_reset_failed", error=str(exc))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
