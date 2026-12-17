# Local Docker Setup Guide (Real Vision LLM)

> **Last updated**: December 2026  
> **Tested on**: Docker Desktop 4.35+ (Compose v2), Ubuntu 22.04 / Windows 11 WSL2 / macOS 14

## Table of Contents

1. [Quick Reference](#quick-reference)
2. [Overview](#overview)
3. [Prerequisites](#prerequisites)
4. [Quick Start](#quick-start)
5. [Detailed Setup](#detailed-setup)
   - [Step 1: Clone the Repository](#step-1-clone-the-repository)
   - [Step 2: Create a Supabase Project](#step-2-create-a-supabase-project)
   - [Step 3: Retrieve Supabase Credentials](#step-3-retrieve-supabase-credentials)
   - [Step 4: Configure Environment Variables](#step-4-configure-environment-variables)
   - [Step 5: Create Demo Auth Users](#step-5-create-demo-auth-users)
   - [Step 6: Build and Start the Docker Stack](#step-6-build-and-start-the-docker-stack)
   - [Step 7: Seed Demo Data](#step-7-seed-demo-data)
   - [Step 8: Verify Setup](#step-8-verify-setup)
6. [Troubleshooting](#troubleshooting)
7. [Development Workflow](#development-workflow)
8. [Architecture Notes](#architecture-notes)
9. [Setup Verification Checklist](#setup-verification-checklist)

---

## Quick Reference

| Component | URL | Credentials |
|-----------|-----|-------------|
| **Web App** | http://localhost:3000 | `admin@demo.docextract.ai` / `DemoAdmin123!` |
| **API + Swagger** | http://localhost:8000/docs | Bearer JWT (issued by Supabase Auth) |
| **Readiness Probe** | http://localhost:8000/api/v1/healthz/ready | Public (`GET`) |
| **PostgreSQL** | `localhost:5432` | `docextract` / `localdev` |
| **SeaweedFS S3** | http://localhost:9000 | `minioadmin` / `minioadmin123` |

### Demo Role Accounts

| Role | Email | Password |
|------|-------|----------|
| Admin | `admin@demo.docextract.ai` | `DemoAdmin123!` |
| Reviewer | `reviewer@demo.docextract.ai` | `DemoReviewer123!` |
| Uploader | `uploader@demo.docextract.ai` | `DemoUploader123!` |
| Viewer | `viewer@demo.docextract.ai` | `DemoViewer123!` |

---

## Overview

This guide sets up DocExtract AI in **Local Docker Mode** with real Vision LLM extraction. The stack runs six services via Docker Compose:

- **db**: PostgreSQL 16 (application data + `FOR UPDATE SKIP LOCKED` job queue + audit trail)
- **s3**: SeaweedFS (Apache 2.0 S3-compatible object storage)
- **s3-init**: One-shot bucket initializer (creates the `documents` bucket and exits `0`)
- **api**: FastAPI backend (runs `alembic upgrade head`, then starts `uvicorn` on port `8000`)
- **worker**: Async extraction worker polling PostgreSQL (`python -m app.workers.runner`)
- **web**: Next.js 16 standalone server on port `3000`

> **Why Supabase Auth even locally?**  
> The API validates Bearer JWTs against a trusted issuer (`SUPABASE_JWT_SECRET` / JWKS). Supabase Auth's free tier gives you production-grade JWT signing without running an auth server locally.

---

## Prerequisites

| Tool | Version | Installation | Verify |
|------|---------|--------------|--------|
| **Docker Desktop** | 24.0+ | [docker.com](https://www.docker.com/) | `docker --version` |
| **Docker Compose** | v2.20+ | Bundled with Docker Desktop | `docker compose version` |
| **Git** | 2.40+ | [git-scm.com](https://git-scm.com/) | `git --version` |
| **Python** | 3.12+ | [python.org](https://www.python.org/) | `python --version` |
| **Supabase Account** | Free tier | [supabase.com](https://supabase.com/) | Email verified |
| **LLM API Key** *(optional)* | Groq / OpenAI | [console.groq.com](https://console.groq.com/) | Key active |

> **Disk space**: Ensure at least 10 GB free for Docker images and volumes.  
> **Local PostgreSQL conflict**: If PostgreSQL is already running on host port `5432`, stop it first or map the compose `db` service to another host port (e.g. `5433:5432` in a compose override file).

---

## Quick Start

```bash
# 1. Clone the repository
git clone https://github.com/Aqu1bK/docextract-ai.git
cd docextract-ai

# 2. Create docker/.env and fill in your Supabase credentials
cp .env.example docker/.env

# 3. Create demo auth users in Supabase
export SUPABASE_URL="https://your-project.supabase.co"
export SUPABASE_SERVICE_ROLE_KEY="your-service-role-key"
python scripts/create_auth_users.py

# 4. Build and start the full stack
docker compose -f docker/docker-compose.yml up --build -d

# 5. Seed the demo organization, roles, and sample documents
docker compose -f docker/docker-compose.yml exec api python -m app.db.seed --demo

# 6. Verify readiness
curl http://localhost:8000/api/v1/healthz/ready
```

---

## Detailed Setup

### Step 1: Clone the Repository

```bash
git clone https://github.com/Aqu1bK/docextract-ai.git
cd docextract-ai
```

### Step 2: Create a Supabase Project

1. Open [supabase.com/dashboard](https://supabase.com/dashboard) and click **New Project**.
2. Choose a name (e.g. `docextract-dev`), a strong database password, and the region closest to you.
3. Select the **Free** plan and wait 2–3 minutes for provisioning.

### Step 3: Retrieve Supabase Credentials

Open **Project Settings → API** and copy four values:

| Variable | Location in Dashboard | Example |
|----------|-----------------------|---------|
| `SUPABASE_URL` | Project URL | `https://abc123.supabase.co` |
| `SUPABASE_ANON_KEY` | Project API keys → `anon` `public` | `eyJhbGciOiJIUzI1NiIs...` |
| `SUPABASE_SERVICE_ROLE_KEY` | Project API keys → `service_role` `secret` | `eyJhbGciOiJIUzI1NiIs...` |
| `SUPABASE_JWT_SECRET` | JWT Settings | `super-secret-jwt-token-...` |

> ⚠️ **Security warning**: `SUPABASE_SERVICE_ROLE_KEY` bypasses Row Level Security. Keep it in `docker/.env` (gitignored) only — never expose it in browser code or commit it to Git.

### Step 4: Configure Environment Variables

```bash
cp .env.example docker/.env
```

Edit `docker/.env` with your Supabase credentials:

```env
# === SUPABASE (REQUIRED) ===
SUPABASE_URL=https://your-project.supabase.co
SUPABASE_ANON_KEY=eyJhbGci...your-anon-key
SUPABASE_SERVICE_ROLE_KEY=eyJhbGci...your-service-role-key
SUPABASE_JWT_SECRET=your-jwt-secret

# === EXTRACTION (OPTIONAL — defaults to mock) ===
# Accepted values: mock | vision | light_parser
EXTRACTION_MODE=vision
OPENAI_API_KEY=gsk_...your-key
OPENAI_BASE_URL=https://api.groq.com/openai/v1
OPENAI_VISION_MODEL=meta-llama/llama-4-scout-17b-16e-instruct

# === LOCAL DOCKER DEFAULTS (KEEP AS-IS) ===
POSTGRES_PASSWORD=localdev
MINIO_ROOT_USER=minioadmin
MINIO_ROOT_PASSWORD=minioadmin123
STORAGE_PROVIDER=minio
NEXT_PUBLIC_DEMO_MODE=false
```

**Extraction modes (`EXTRACTION_MODE`):**

| Mode | Description | API Key Required |
|------|-------------|------------------|
| `mock` | Deterministic pre-defined results (zero cost) | No |
| `vision` | Real Vision LLM extraction (Groq / OpenAI / compatible) | Yes (`OPENAI_API_KEY`) |
| `light_parser` | Native PDF text extraction via `pypdf` (no AI calls) | No |

### Step 5: Create Demo Auth Users

`app.db.seed` populates PostgreSQL (`organizations`, `roles`, `users`), while Supabase Auth holds the login credentials. Create all four demo auth users with the idempotent helper script:

```bash
export SUPABASE_URL="https://your-project.supabase.co"
export SUPABASE_SERVICE_ROLE_KEY="eyJhbGci...your-service-role-key"

python scripts/create_auth_users.py
```

> **Alternative**: Create the four accounts manually in **Supabase Dashboard → Authentication → Users → Add user** with **Auto Confirm User** enabled.

### Step 6: Build and Start the Docker Stack

```bash
docker compose -f docker/docker-compose.yml up --build -d
```

Watch startup logs:

```bash
docker compose -f docker/docker-compose.yml logs -f
```

Expected startup sequence (30–60 seconds on warm cache):
1. `db` passes `pg_isready` healthcheck.
2. `s3` starts SeaweedFS and `s3-init` creates the `documents` bucket (`Exited (0)`).
3. `api` runs `alembic upgrade head` and starts `uvicorn` on port `8000`.
4. `worker` logs `worker_booting` and begins polling `extraction_jobs`.
5. `web` serves Next.js on port `3000`.

### Step 7: Seed Demo Data

```bash
docker compose -f docker/docker-compose.yml exec api python -m app.db.seed --demo
```

This command is idempotent (get-or-create): re-running it will not duplicate rows.

### Step 8: Verify Setup

**1. API readiness probe:**

```bash
curl http://localhost:8000/api/v1/healthz/ready
```

Expected response (`200 OK`):

```json
{"status":"ok","checks":{"database":"ok"}}
```

**2. Web application login:**

1. Open http://localhost:3000 and click **Sign in**.
2. Sign in with `admin@demo.docextract.ai` / `DemoAdmin123!`.
3. Confirm the dashboard renders with the seeded demo documents.

**3. End-to-end upload test (Vision mode):**

1. Open **Upload** and submit a PDF invoice (≤10 MB, ≤20 pages).
2. Watch its status progress: `uploaded` → `queued` → `processing` → `needs_review`.
3. Open the document from the **Review** queue, accept or correct fields, approve, and export as JSON or CSV.

---

## Troubleshooting

| Symptom | Likely Cause | Fix |
|---------|-------------|-----|
| **401 Unauthorized on every API call after login** | `SUPABASE_JWT_SECRET` mismatch, unconfirmed email, or missing auth users | Re-run `python scripts/create_auth_users.py`, verify `SUPABASE_JWT_SECRET` matches Supabase JWT Settings, then run `docker compose -f docker/docker-compose.yml up -d --force-recreate api worker`. Note: login is handled by Supabase Auth — the API exposes `GET /api/v1/auth/me` (no `/auth/login` endpoint). |
| **Storage errors on upload** | `s3-init` failed before API started | Inspect `docker compose -f docker/docker-compose.yml logs s3-init`, ensure it exited `0`, and restart with `docker compose -f docker/docker-compose.yml up -d`. |
| **Port already in use (`3000`, `5432`, or `9000`)** | Local PostgreSQL, Next.js, or MinIO already bound | Stop the conflicting service or create a `docker-compose.override.yml` mapping a different host port (e.g. `5433:5432` or `3001:3000`). |
| **Vision extraction fails or returns empty fields** | Invalid API key, wrong `OPENAI_BASE_URL`, or non-vision model | Verify `OPENAI_API_KEY` against `$OPENAI_BASE_URL/models`, pick a vision-capable model, and inspect `docker compose -f docker/docker-compose.yml logs worker`. |
| **Database migration error on API boot** | Stale volume or partial migration | Reset volumes (`docker compose -f docker/docker-compose.yml down -v` — **deletes local data**), bring the stack up again, and re-run `python -m app.db.seed --demo`. |
| **Web container fails to build** | Stale Docker layer cache | Rebuild cleanly: `docker compose -f docker/docker-compose.yml build --no-cache web && docker compose -f docker/docker-compose.yml up -d`. |

---

## Development Workflow

Docker containers run production builds (`uvicorn` without `--reload`, Next.js `server.js`) and **do not auto-reload** on source edits. For day-to-day coding, run the hot-reloading dev servers on your host:

```bash
# Hot-reloading backend + frontend
make dev-api
make dev-web

# Full quality gate (matches CI)
make lint        # ruff check + eslint
make typecheck   # mypy app + tsc --noEmit
make test        # pytest + vitest

# Logs and database shell inside Docker
docker compose -f docker/docker-compose.yml logs -f api worker
docker compose -f docker/docker-compose.yml exec db psql -U docextract -d docextract

# Reset demo data (runs on host against local DB)
make reset-demo

# Stop stack / wipe volumes
make docker-down
make docker-clean   # WARNING: deletes PostgreSQL and SeaweedFS volumes
```

---

## Architecture Notes

- **Why SeaweedFS instead of MinIO?** SeaweedFS is Apache 2.0 licensed; the API uses the S3-compatible `minio` Python SDK against SeaweedFS's S3 gateway (`s3:8333` internal, `localhost:9000` external).
- **Migrations on boot**: The `api` container executes `alembic upgrade head` before starting `uvicorn`. Migrations are versioned and idempotent.
- **Environment precedence**: `docker/.env` supplies host-level overrides to Docker Compose; explicit `environment:` entries in `docker/docker-compose.yml` map those into each container.

---

## Getting Help

- [Docker Compose documentation](https://docs.docker.com/compose/)
- [Supabase Auth documentation](https://supabase.com/docs/guides/auth)
- [Alembic tutorial](https://alembic.sqlalchemy.org/en/latest/tutorial.html)
- Project issues: [github.com/Aqu1bK/docextract-ai/issues](https://github.com/Aqu1bK/docextract-ai/issues)

---

## Setup Verification Checklist

- [ ] `docker compose -f docker/docker-compose.yml ps` shows `db`, `s3`, `api`, `worker`, `web` running and `s3-init` exited (`0`)
- [ ] `curl http://localhost:8000/api/v1/healthz/ready` returns `{"status":"ok","checks":{"database":"ok"}}`
- [ ] http://localhost:3000 loads the landing page and links to `/login`
- [ ] Signing in as `admin@demo.docextract.ai` opens the dashboard with seeded demo documents
- [ ] *(Vision mode)* Uploading a real PDF transitions through `queued` → `processing` → `needs_review`
