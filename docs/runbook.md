# Runbook — DocExtract AI

> **Doc type:** How-to guides (Diátaxis) in SRE playbook form. Each playbook
> follows **Signal → Diagnose → Fix → Verify** — what you see, what to check,
> what to change, how to prove the fix worked. Sources: compose stack
> (`docker/docker-compose.yml`), API structure (`apps/api/app/`), and the
> registered truths in [deployment.md](deployment.md) and
> [security.md](security.md). Last verified: 2026-12-18.

All commands assume Local Docker Mode from the repo root:

```bash
COMPOSE="docker compose -f docker/docker-compose.yml"
```

---

## 1. Worker is not claiming jobs

**Signal** — documents stuck in `queued`; worker logs show `worker_booting`
then silence; no `extraction_started` lines.

**Diagnose**
```bash
$COMPOSE logs worker --tail 50
$COMPOSE exec db psql -U docextract -d docextract \
  -c "SELECT status, count(*) FROM extraction_jobs GROUP BY status;"
```
- Worker absent from logs → container restarting (read `docker ps -a`,
  `docker logs --previous`).
- Jobs stuck `pending` with the worker alive → the worker cannot see the
  queue rows (wrong `DATABASE_URL`) or `WORKER_ENABLED=false`.

**Fix**
- Config drift: correct the env in `docker/.env`, then
  `$COMPOSE up -d --force-recreate worker`.
- Claimable residue from a crashed run holding rows leased forever is
  bounded by `max_attempts`; retry via the Job tab or
  `POST /api/v1/admin/jobs/{id}/retry`.

**Verify** — upload a PDF in mock mode: status reaches `needs_review`
within seconds; `SELECT ... WHERE status='succeeded'` counts up.

---

## 2. Jobs stuck in `retry_scheduled`

**Signal** — `retry_scheduled` jobs whose `scheduled_at` is far in the past;
attempts below `max_attempts`.

**Diagnose**
```bash
$COMPOSE exec db psql -U docextract -d docextract \
  -c "SELECT id, attempts, max_attempts, error_code, scheduled_at
      FROM extraction_jobs WHERE status='retry_scheduled' ORDER BY scheduled_at;"
```
- `EXTRACTION_PROVIDER_FAILED` / `LLM_TIMEOUT` in vision mode → provider
  outage, bad key, or non-vision model. The worker re-runs them on its next
  poll once `scheduled_at` passes — stuck means the worker is not polling
  (see playbook 1).
- Every job failing with the same code right after a deploy → bad config
  shipped (e.g. `OPENAI_BASE_URL` typo).

**Fix** — correct the provider env and `--force-recreate` the worker;
failed-beyond-retry jobs are requeued from the Job tab or the admin retry.

**Verify** — `retry_scheduled` count drains to 0 within one poll interval
(`WORKER_POLL_SECONDS`, default 3).

---

## 3. API 5xx spike

**Signal** — structured logs show `INTERNAL_ERROR` bursts; readiness probe
flapping.

**Diagnose**
```bash
$COMPOSE logs api --tail 200 | grep -i "error"
curl -s http://localhost:8000/api/v1/healthz/ready
```
- `READINESS_FAILED` / database errors → DB down or pool exhausted (see
  playbook 5's DB section).
- Errors after a deploy → the deploy itself; roll back (see the rollback
  policy in [deployment.md](deployment.md)).

**Fix** — address the logged root cause; the error envelope's
`request_id` correlates a client report to one log line.

**Verify** — readiness `200` and a clean upload → review → export pass.

---

## 4. Login 401 loop

**Signal** — correct credentials, repeated `UNAUTHORIZED`
(`unknown_or_inactive_user`), or JWT signature errors in API logs.

**Diagnose**
1. Does the user exist and hold `is_active=true`?
   ```bash
   $COMPOSE exec db psql -U docextract -d docextract \
     -c "SELECT email, is_active FROM users WHERE email='<email>';"
   ```
   (Deactivated → reactivate from **Users** or `PATCH /api/v1/users/{id}`
   with `{"is_active": true}`.)
2. JWT drift → compare `SUPABASE_JWT_SECRET` in the environment against
   Supabase Dashboard → Settings → API → JWT Settings. Any mismatch answers
   `InvalidSignatureError`.
3. Auth users never created → run `python scripts/create_auth_users.py`
   (idempotent) with `SUPABASE_URL` + `SUPABASE_SERVICE_ROLE_KEY`.

Note: there is no `/auth/login` endpoint — login happens in Supabase; the
API only verifies. A 401 with `InvalidSignatureError` means the token is
real but the secret differs.

**Fix** — align the secret, recreate the API container
(`$COMPOSE up -d --force-recreate api worker`); reactivate or recreate users.

**Verify** — sign in through the UI and confirm `GET /api/v1/auth/me`
answers 200 with the expected roles.

---

## 5. Storage 404 on download / upload

**Signal** — PDF pane shows "The source PDF is not viewable here";
`STORAGE_VERIFICATION_FAILED` on confirm; 404s on download.

**Diagnose**
```bash
$COMPOSE logs s3-init --tail 20        # must have exited 0 ("Created bucket")
$COMPOSE logs api --tail 50 | grep -i storage
```
- `s3-init` failed → the `documents` bucket never existed.
- API env wrong (`MINIO_ENDPOINT` must be `s3:8333` inside compose).

**Fix** — `$COMPOSE up -d s3` then re-run `s3-init`
(`$COMPOSE up -d --force-recreate s3-init`), then restart api/worker.

**Verify** — upload a fresh PDF and download it from the review screen.

---

## 6. Supabase project paused (free tier)

**Signal** — everything auth-related fails; API readiness itself may still
pass (its DB is local in compose) while login dies; on the hosted demo the
whole product 401s.

**Diagnose** — Supabase dashboard shows "Project paused due to inactivity"
(free tier pauses after ~7 days idle).

**Fix** — restore the project in the dashboard (one click). Hosted-demo
Postgres data survives a pause; the keep-alive cron exists to prevent this
on Render, not Supabase.

**Verify** — login works; demo data intact. If the project was restored
from a backup gap, re-run the demo reset (playbook 9).

---

## 7. Render cold start (first request slow)

**Signal** — hosted demo's first request after 15+ idle minutes takes
30–60 s, then everything is normal.

**Diagnose** — this is the free tier spinning the service down, not a fault.
`deploy.yml`'s keep-alive cron pings `/api/v1/health` every 5 minutes to
prevent it; if cold starts reappear, the cron job is failing — check its
Actions history.

**Fix** — none needed for a warm service; repair the keep-alive workflow if
it stopped running.

**Verify** — Actions cron shows recent green runs; uptime pings keep the
service warm.

---

## 8. Migration failure on deploy

**Signal** — API container exits right after boot; logs show an Alembic
error.

**Diagnose**
```bash
$COMPOSE logs api --tail 50
```
- `CREATE INDEX` / DDL errors against Supabase → the transaction pooler
  wraps each statement in its own transaction and DDL breaks there
  (**registered bug**: `alembic/env.py` ignores `DATABASE_URL_SESSION` —
  run migrations with `DATABASE_URL` pointed at the session-pooler or direct
  URL; see [deployment.md](deployment.md)).
- A broken shipped revision → never edit it; `alembic downgrade -1`, fix
  forward in a new revision.

**Fix** — correct the URL (or the new revision), redeploy.

**Verify** — `alembic upgrade head` is a no-op (`current` == `head`), API
boots, readiness 200.

---

## 9. Demo data reset

**Signal** — the demo looks wrong: visitor uploads piled up, sample
documents deleted, exports missing.

**Fix**
```bash
# Host (local Docker Mode): truncate + reseed + storage purge
DATABASE_URL=postgresql://docextract:localdev@localhost:5432/docextract \
STORAGE_PROVIDER=minio MINIO_ENDPOINT=localhost:9000 \
MINIO_ACCESS_KEY=minioadmin MINIO_SECRET_KEY=minioadmin123 \
MINIO_BUCKET=documents EXTRACTION_MODE=mock \
python scripts/reset_demo.py
```
Or use the API image directly (how `make e2e` and CI do it):
```bash
docker run --rm --network docker_default -v "$(pwd):/repo" -w /repo \
  -e DATABASE_URL=postgresql://docextract:localdev@db:5432/docextract \
  -e STORAGE_PROVIDER=minio -e MINIO_ENDPOINT=s3:8333 \
  -e MINIO_ACCESS_KEY=minioadmin -e MINIO_SECRET_KEY=minioadmin123 \
  -e MINIO_BUCKET=documents -e EXTRACTION_MODE=mock \
  docker-api python scripts/reset_demo.py
```

**Current truth:** the script's storage purge step is currently skipped —
it imports `get_storage_provider`, a name that no longer exists in
`app.storage.factory` (the live name is `get_storage`); the skip is logged
as `demo_reset_storage_purge_skipped`. Resets stay deterministic because
seeded documents upsert on fixed UUIDs and overwrite their own storage
paths. Purging leftover *visitor* uploads from the bucket manually until
the import is fixed.

**Verify** — dashboard shows exactly the two sample documents (approved),
and `SELECT count(*) FROM documents` matches the seed.
