# Deployment — DocExtract AI

> **Doc type:** How-to guide (Diátaxis) — operational deployment truth.
> Topology diagrams live in [architecture.md](architecture.md); the build
> decision records in [adr/](adr/). Every claim cites the repo file that
> implements it. Last verified: 2026-12-18.

## Topology (summary)

Three platforms, one codebase:

| Piece | Platform | What runs | Config source |
|---|---|---|---|
| Web (Next.js 16) | Vercel | static + SSR frontend | Vercel env vars |
| API + worker (FastAPI) | Render (one service, free tier) | `alembic upgrade head`, worker, `uvicorn` | `render.yaml` |
| Database + Auth + Storage | Supabase | managed Postgres, JWT issuer, object storage | dashboard |

Local Docker Mode runs the same stack via
[docker/docker-compose.yml](../docker/docker-compose.yml) with SeaweedFS as
storage (see [LOCAL_SETUP.md](LOCAL_SETUP.md)).

## Environment matrix

| Variable | Local compose | Render (`render.yaml`) | Vercel |
|---|---|---|---|
| `DATABASE_URL` | compose default (`db:5432`) | secret: **transaction pooler** URL | n/a |
| `DATABASE_URL_SESSION` | empty (same DB) | secret: **session pooler** URL | n/a |
| `SUPABASE_URL` / `ANON_KEY` / `SERVICE_ROLE_KEY` / `JWT_SECRET` | `docker/.env` | secrets (`sync: false`) | `NEXT_PUBLIC_*` only |
| `EXTRACTION_MODE` | `mock` (or `vision` for real AI) | `mock` (ADR-001) | n/a |
| `STORAGE_PROVIDER` | `minio` (SeaweedFS) | `supabase` | n/a |
| `ALLOWED_ORIGINS` / `ALLOWED_ORIGINS_REGEX` | localhost pair | production + `*.vercel.app` regex | n/a |
| `WORKER_ENABLED` / `WORKER_ID` / `WORKER_POLL_SECONDS` | `true` / `worker-1` / 3 | `true` / `render-1` / 3 | n/a |
| `NEXT_PUBLIC_API_URL` / `NEXT_PUBLIC_SUPABASE_URL` / `NEXT_PUBLIC_SUPABASE_ANON_KEY` / `NEXT_PUBLIC_DEMO_MODE` | build args | n/a | project env vars |

**Build-time vs runtime rule:** `NEXT_PUBLIC_*` values are inlined into the
browser bundle at build time — Vercel sets the real ones per environment, and
CI's `deploy.yml` builds with documented placeholders precisely because no
secret is needed to *build*. `API_URL` (Docker-internal API host) is
server-only and optional; it never reaches the bundle
(`apps/web/lib/env.ts`).

## Migrations — the procedure and its current truth

Alembic runs automatically on API boot (`render.yaml` `dockerCommand`,
compose `api` command). For a manual run against Supabase:

```bash
export DATABASE_URL="<session-pooler URL, port 5432>"
alembic upgrade head
```

**Current truth (registered bug):** `apps/api/alembic/env.py` reads
`DATABASE_URL` directly and ignores `DATABASE_URL_SESSION`, even though the
env template, `render.yaml`, and code comments all promise the session-pooler
override. DDL through Supabase's transaction pooler (port 6543) can fail —
so **set `DATABASE_URL` (not `DATABASE_URL_SESSION`) to the session-pooler
URL for any manual migration** until the wiring is fixed. Migrations are
append-only: never edit a shipped revision; rollback = `alembic downgrade -1`
against the same URL.

## Deploy steps

### API + worker (Render, blueprint)

1. Push to `main` (Render autodeploys; `render.yaml` is the blueprint).
2. First deploy: supply the `sync: false` secrets when prompted
   (database pooler URLs, Supabase keys, JWT secret/issuer).
3. Render builds `docker/Dockerfile.api` and starts the supervisor command
   — migrations run, the worker boots, then `uvicorn`.
4. Health check `/api/v1/health` keeps the free service warm; the keep-alive
   cron in `deploy.yml` pings it every 5 minutes (Render sleeps after 15).

### Web (Vercel)

1. Import the repo; framework preset Next.js.
2. Set `NEXT_PUBLIC_API_URL` (Render URL + `/api/v1`),
   `NEXT_PUBLIC_SUPABASE_URL`, `NEXT_PUBLIC_SUPABASE_ANON_KEY`,
   `NEXT_PUBLIC_DEMO_MODE=false` for Production; per-PR previews inherit or
   override.
3. Redeploy — `NEXT_PUBLIC_*` changes require a rebuild (they are inlined).

### CI gate before merge

`.github/workflows/ci.yml` runs on `development` and `main`: secrets scan,
backend lint, backend typecheck, backend tests (postgres:16 service,
coverage ratchet ≥90%), web quality (tsc/eslint/vitest coverage/build), and
the Playwright E2E recruiter flow against the compose stack in mock mode.
The e2e job requires four repository secrets (`SUPABASE_URL`,
`SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_JWT_SECRET`) —
see [CONTRIBUTING.md](../.github/CONTRIBUTING.md).

## Post-deploy verification

```bash
curl https://<render-host>/api/v1/healthz/ready
# {"status":"ok","checks":{"database":"ok"}}
```

Then sign in on the deployed frontend, upload a PDF (mock mode: fields land
immediately), approve, and export once. On Render, the first request after
15 idle minutes is cold — that is the free tier, not an outage.

## Demo reset procedure

The hosted demo resets to a pristine, deterministic state (truncate +
reseed + storage purge) via `scripts/reset_demo.py` — it needs the
session-pooler `DATABASE_URL` and Supabase storage credentials:

```bash
DATABASE_URL="<session pooler>" \
SUPABASE_URL=... SUPABASE_SERVICE_ROLE_KEY=... \
python scripts/reset_demo.py
```

Locally, `make e2e` and the CI e2e job run the same script inside the API
image with the repo mounted. **Known wrinkle (current truth):** the script's
storage-purge step is currently skipped — it imports
`get_storage_provider`, a name that no longer exists in
`app.storage.factory` (`get_storage` is the live name). Resets remain
deterministic because the seeded documents upsert on fixed UUIDs and
overwrite their own storage paths; the skip is logged
(`demo_reset_storage_purge_skipped`), not silent.
