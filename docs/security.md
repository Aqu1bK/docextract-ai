# Security — DocExtract AI

> **Doc type:** Explanation + how-to hybrid (Diátaxis) — the security model,
> then the operational rules that keep it true. Every claim cites the file or
> ADR that implements it. Last verified: 2026-12-18.

## Identity and access

### Authentication is Supabase; the API only verifies

Login never touches this API: the browser calls Supabase Auth directly
(`apps/web/lib/auth-client.ts`), and the API validates the resulting JWT on
every request (`app/auth/jwt_validator.py`). Two signing regimes are accepted:
HS256 (project secret) and ES256/RS256 (project JWKS) — the hybrid exists so
Supabase key rotation does not strand active sessions.

The token proves identity only. The API loads the caller's `User` row on
every request (`app/auth/dependencies.py::get_current_user`), which is what
makes deactivation and role revocation effective immediately — caching roles
inside a JWT would extend a revoked user's access for the token's lifetime.

### 401 before 403

Every gate (`require_roles` / `require_capabilities`) resolves identity
first. An unauthenticated caller gets `UNAUTHORIZED` and never learns which
roles or capabilities the endpoint checks.

### Tenant isolation is 404, not 403

Every read and mutation filters by the caller's `organization_id`. A foreign
tenant's row is answered exactly like a missing one (`NOT_FOUND`) — a 403
would confirm the id exists, making the endpoint an existence oracle for
other tenants (OWASP A01). The convention is documented at each loader
(e.g. `app/services/users.py::_org_user`).

### Capabilities, not roles, gate surfaces (Phase 11.5)

`ROLE_CAPABILITIES` (`app/domain/enums.py`) is the single mapping from roles
to what they may do; endpoints ask for capabilities
(`require_capabilities`), read services narrow rows by the derived scope
(`resolve_document_scope`: all/own/approved), and the web app mirrors the
table in `apps/web/lib/permissions.ts`. Viewers are hard-scoped to approved
documents at the SQL level — not by hiding buttons.

### Verdict gate

Approved/rejected documents are closed: every mutating endpoint answers
`VERDICT_CLOSED` 409 (`app/services/review.py`), and the frontend renders the
same rows read-only (`components/review/field-row.tsx::fieldButtonStates`).

## Secrets hygiene

- **Environment-only.** Secrets enter through env vars / `.env` files
  (gitignored); `.env.example` documents the shape. CI's `secrets-scan` job
  fails any commit containing `.env`.
- **`SUPABASE_SERVICE_ROLE_KEY` bypasses row-level security** — it is
  server-side only (Render env, compose `docker/.env`), never shipped to the
  browser bundle. The browser receives the public pair (`SUPABASE_URL` +
  anon key) by design.
- **CI placeholders are deliberate.** `deploy.yml` builds the web image with
  placeholder `NEXT_PUBLIC_*` values: Next.js inlines them at build time and
  the build fails fast without them, but placeholders prove no real
  credential is needed to *build* — real values live in the platform
  dashboards.
- **CI e2e secrets** (Phase 12.3) — the Playwright job needs
  `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`,
  `SUPABASE_JWT_SECRET` as repository secrets (Settings → Secrets → Actions);
  they are consumed as job-level env, never echoed or written to disk.

## Storage and uploads

- Buckets are **private**. Downloads flow through the API with the caller's
  token (authorization + org scoping on every request), producing a
  short-lived authenticated stream — there are no public object URLs.
- The upload is **two-step with server-side verification**: the API signs a
  storage URL for the exact object, then the confirm step checks the bytes
  actually landed (`STORAGE_VERIFICATION_FAILED` otherwise) — an unverified
  "confirmed" document would be a broken promise to the reviewer.
- The validation chain before any bytes are queued
  (`app/services/file_validation.py`): content type PDF, size
  `MAX_UPLOAD_MB`, page count `MAX_PAGES` via `pypdf`, encrypted-PDF
  rejection — each with its own machine-readable error code
  (`FILE_TOO_LARGE`, `UNSUPPORTED_FILE_TYPE`, `ENCRYPTED_PDF`,
  `PAGE_LIMIT_EXCEEDED`).
- Daily per-user quota (`MAX_UPLOADS_PER_DAY`) is enforced with a row lock
  (`app/services/usage.py`) — the check-then-increment race cannot be
  interleaved.

## Audit trail

Every governance-relevant action funnels through one write path
(`app/services/audit.py::write_audit_log`): actor, action, entity, metadata,
IP and user-agent where a request exists. Rows are append-only (updates and
deletes are possible at the SQL level and deliberately unused — proven by
`tests/test_audit_trail.py`), and each action commits in the same transaction
as its effect: the trail can never show an action that did not happen.

**Known gap (current truth, not fixed here):** the per-document timeline
endpoint filters `entity_type == "document"`, so field-level rows such as
`field.corrected` are recorded but not surfaced there — they are visible in
the org-wide register (`GET /audit/logs`, `audit:read`). Surfacing them on
the document timeline is a product decision, not a cleanup task.

## Transport and CORS

CORS is Starlette's `CORSMiddleware` wired in `app/middleware.py` with two
settings: exact origins (`ALLOWED_ORIGINS`) for the known front doors and one
regex (`ALLOWED_ORIGINS_REGEX`, e.g. `https://.*\.vercel\.app`) for Vercel's
per-PR preview origins — the regex is a single string because Starlette's
`allow_origin_regex` accepts nothing else (a silently-ignored list cost one
debugging session; see `app/config.py` comments).

## Supply chain

- Two-stage Docker builds: dependencies compile in a builder stage, the
  runtime image ships only installed wheels (`docker/Dockerfile.api`).
- The web container runs as a non-root user (`USER nextjs`).
- Lockfiles are committed (`package-lock.json`) and CI installs from them
  (`npm ci`, `pip install -e ".[dev]"` with hash-locked cache keys).
- The `pyjwt[crypto]>=2.14` pin exists for the CVE-2026-102267
  redirect-trust fix (see `apps/api/pyproject.toml` comment).
- The CI `secrets-scan` job blocks `.env` files from ever entering history.

## Residual risks, stated plainly

- **The public demo's credentials are published** in the README by design;
  the demo runs on synthetic data with mock extraction, and its data resets.
  Do not reuse those passwords anywhere real.
- **Free-tier reality:** Supabase pauses inactive projects (~7 days) and
  Render spins down idle services (15 min). Availability is best-effort; no
  SLA.
- **`NEXT_PUBLIC_*` values are public** — they are inlined into the browser
  bundle at build time. Only the anon key may live there; the service-role
  key and JWT secret must never join it.
- **Client-side guards are UX, not security** (`apps/web/lib/guards.ts`) —
  the backend re-enforces every capability server-side.
