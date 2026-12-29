# API Reference — DocExtract AI v1

> **Doc type:** Reference (Diátaxis) — lookup, not narrative. For the "why", see
> [architecture.md](architecture.md) and the ADRs in [adr/](adr/).
> **Sources of truth:** `apps/api/app/api/v1/router.py` (route map),
> `apps/api/app/errors.py` (error codes), `apps/api/app/domain/enums.py`
> (`ROLE_CAPABILITIES`), `apps/api/app/auth/dependencies.py` (gates),
> `apps/api/app/services/usage.py` (quotas). Last verified: 2026-12-18.

## Base URL and versioning

| Environment | Base URL |
|---|---|
| Local Docker / dev | `http://localhost:8000/api/v1` |
| Hosted demo | `https://docextract-api-5ccp.onrender.com/api/v1` |

All v1 routes live under the `/api/v1` prefix (`API_V1_STR` in `app/config.py`).
Breaking changes would ship as `/api/v2` alongside v1 — no v2 exists yet.

Interactive OpenAPI docs: **`http://localhost:8000/docs`** (Swagger UI) and
`/redoc`. The raw schema is served at `/openapi.json`.

## Authentication

Every endpoint except the health probes requires a Supabase JWT as a Bearer
token:

```
Authorization: Bearer <Supabase access token>
```

The validator (`app/auth/jwt_validator.py`) accepts two signing regimes:

- **HS256** — tokens signed with the project's `SUPABASE_JWT_SECRET`.
- **ES256 / RS256** — asymmetric tokens verified against the project's JWKS
  endpoint (`SUPABASE_URL + /.well-known/jwks.json`).

The token proves *identity*; authorization is decided by the database — the
API loads the caller's `User` row on every request, so deactivating a user or
revoking a role takes effect on the next request, not the next token.

### Capability and role gates

Endpoints gate in two styles (`app/auth/dependencies.py`):

- `require_capabilities([...])` — Phase 11.5 style. The caller's roles union
  into capabilities (`ROLE_CAPABILITIES` in `app/domain/enums.py`); holding
  any listed capability passes.
- `require_roles([...])` — legacy direct role list, still used by the review
  and read surfaces.

Both answer **401 before 403**: an unauthenticated caller never learns which
roles or capabilities exist.

## Error envelope

Every non-2xx response uses one envelope (`app/errors.py`):

```json
{
  "error": {
    "code": "MACHINE_READABLE_CODE",
    "message": "Human-readable sentence.",
    "details": {}
  }
}
```

| Code | HTTP | Raised when |
|---|---|---|
| `UNAUTHORIZED` | 401 | Missing/invalid token, unknown email, deactivated user |
| `FORBIDDEN` | 403 | Authenticated but lacking the role/capability |
| `NOT_FOUND` | 404 | Resource absent **or** outside the caller's organization |
| `VALIDATION_ERROR` | 400 | Request failed validation (bad input shape) |
| `RATE_LIMITED` | 429 | Daily upload quota exhausted (`MAX_UPLOADS_PER_DAY`) |
| `FILE_TOO_LARGE` | 413 | PDF exceeds `MAX_UPLOAD_MB` |
| `UNSUPPORTED_FILE_TYPE` | 415 | Not a PDF |
| `ENCRYPTED_PDF` | 422 | Password-protected PDF |
| `PAGE_LIMIT_EXCEEDED` | 422 | PDF exceeds `MAX_PAGES` |
| `STORAGE_VERIFICATION_FAILED` | 409 | Upload confirm: bytes not found in storage |
| `INTERNAL_ERROR` | 500 | Unclassified server failure |
| `LLM_TIMEOUT` | 504 | Vision LLM call exceeded `OPENAI_TIMEOUT_SECONDS` |
| `EXTRACTION_PROVIDER_FAILED` | 500 | Vision provider returned an error |
| `CONFIDENCE_SCORING_FAILED` | 500 | Confidence post-processing failed |
| `JOB_ALREADY_EXISTS` | 409 | Concurrent upload confirm lost the idempotency race — treat 409 as success |
| `JOB_ACTIVE` | 409 | Re-extract requested while a job is in flight |
| `APPROVAL_BLOCKED` | 409 | Approve: unresolved required / low-confidence pending fields (`details.blockers`) |
| `VERDICT_CLOSED` | 409 | Decision requested on an approved/rejected document |
| `READINESS_FAILED` | 503 | `/healthz/ready`: database unreachable |

## Endpoints

Roles: **A**dmin, **R**eviewer, **U**ploader, **V**iewer. "Scope" is the
server-side row filter (`all` = org-wide, `own` = caller's uploads,
`approved` = approved only) resolved from capabilities in
`resolve_document_scope` — never a client parameter.

### Health (public — no token)

| Method | Path | Notes |
|---|---|---|
| GET | `/healthz` | Liveness: process + version |
| GET | `/healthz/ready` | Readiness: `SELECT 1` via the app's own session stack |

### Auth

| Method | Path | Gate | Notes |
|---|---|---|---|
| GET | `/auth/me` | any authenticated user | identity + roles + computed capabilities |

### Documents

| Method | Path | Gate | Notes |
|---|---|---|---|
| GET | `/documents/summary` | A R U V | org counts, narrowed by scope |
| GET | `/documents` | A R U V | paginated register; scope all/own/approved; `skip`/`limit` |
| GET | `/documents/{id}` | A R U V | scope-narrowed (foreign/hidden → 404) |
| GET | `/documents/{id}/download` | A R U V | viewers: approved only; authenticated stream |
| POST | `/documents/upload-url` | A R U | step 1 of upload: signed storage URL + headers |
| POST | `/documents` | A R U | step 2: confirm bytes landed, create document + job |

### Extraction

| Method | Path | Gate | Notes |
|---|---|---|---|
| GET | `/extraction/documents/{id}/extraction-status` | A R U | document status + latest job (11.7 timeline fields) |
| POST | `/extraction/documents/{id}/reextract` | capabilities: `extractions:edit` | retry failed / fresh run on succeeded; `JOB_ACTIVE` while in flight |

### Review

| Method | Path | Gate | Notes |
|---|---|---|---|
| GET | `/review/queue` | capabilities: `documents:view_queue` | the review worklist (A R) |
| GET | `/review/documents/{id}/fields` | A R U | fields for one document |
| PATCH | `/review/fields/{field_id}` | A R | correct a field (value + optional reason) |
| POST | `/review/fields/{field_id}/accept` | A R | endorse the current value |
| POST | `/review/fields/{field_id}/reject` | A R | dismiss the field |
| POST | `/review/fields/{field_id}/revert` | A R | undo a rejection (rejected → pending) |
| POST | `/review/documents/{id}/approve` | A R | `APPROVAL_BLOCKED` while fields unresolved |
| POST | `/review/documents/{id}/reject` | A R | close the verdict |

Field decisions follow the backend state machine
(`pending <-> accepted/corrected/rejected`); deciding an already-decided field
answers `VALIDATION_ERROR` ("already accepted or rejected"), and an accepted
field is read-only until a new correction reopens it.

### Exports

| Method | Path | Gate | Notes |
|---|---|---|---|
| GET | `/exports` | A R U V | org-wide export register |
| POST | `/exports/documents/{id}/export` | A R | `{ "format": "json" \| "csv" }`; approved docs only |
| GET | `/exports/documents/{id}/exports` | A R U V | per-document export history |
| GET | `/exports/documents/{id}/exports/{export_id}/download` | A R U V | signed bytes |

Export payloads carry accepted/corrected fields only, and label the
extraction mode (`extraction_mode`) so mock output can never pass as
production data.

### Audit

| Method | Path | Gate | Notes |
|---|---|---|---|
| GET | `/audit/logs` | capabilities: `audit:read` | org-wide trail, newest first, paginated |
| GET | `/audit/documents/{id}/logs` | A R U V | one document's timeline — **document-entity actions only** (currently excludes field-level rows such as `field.corrected`; those are recorded and visible through `/audit/logs`) |

### Admin

| Method | Path | Gate | Notes |
|---|---|---|---|
| GET | `/admin/jobs/failed` | capabilities: `jobs:retry` | failed jobs + attempt counts |
| POST | `/admin/jobs/{job_id}/retry` | capabilities: `jobs:retry` | bulk requeue |
| GET | `/admin/stats/active-users` | capabilities: `audit:read` | distinct actors over a window |
| GET | `/admin/stats/storage` | capabilities: `audit:read` | storage bytes used |

### Users (Phase 12)

| Method | Path | Gate | Notes |
|---|---|---|---|
| GET | `/users` | capabilities: `users:manage` | roster; `search`, `role`, `status` filters |
| POST | `/users` | capabilities: `users:manage` | invite (workspace record) |
| PATCH | `/users/{id}` | capabilities: `users:manage` | role / activation change |
| DELETE | `/users/{id}` | capabilities: `users:manage` | soft delete (deactivate) |
| GET | `/users/{id}/activity` | capabilities: `users:manage` | that user's audit rows |

## Pagination contract

List endpoints take `skip` (default 0) and `limit` (default 20, clamped
1–100 — `app/schemas/documents_list.py`) and answer:

```json
{ "documents": [ ... ], "total": 42, "page": 1, "page_size": 20, "total_pages": 3 }
```

Ordering is newest-first with a stable tiebreaker. The audit endpoints use
the same `skip`/`limit` clamp.

## Upload flow (two steps, one idempotency key)

1. `POST /documents/upload-url` with `{ file_name, content_type, size_bytes, page_count }`
   — the API validates the *metadata* (size/page limits, PDF type), writes a
   `documents` row in `uploaded` state, and returns a signed storage URL +
   the exact headers to send. Quota check (`MAX_UPLOADS_PER_DAY`) happens here.
2. The client `PUT`s the raw bytes straight to object storage.
3. `POST /documents` confirms the bytes landed (the API verifies the stored
   object — `STORAGE_VERIFICATION_FAILED` if not), queues the extraction job,
   and returns the document.

The confirm step is idempotent by `idempotency_key`: a client retry after a
network blip returns the existing document/job rather than creating a
duplicate (`JOB_ALREADY_EXISTS` is reserved for the lost race — treat it as
success).

## Usage limits

`MAX_UPLOADS_PER_DAY` (default 10) is enforced per user per calendar day in
`app/services/usage.py` with a `SELECT ... FOR UPDATE` row lock — concurrent
requests cannot race past the limit. Exhausting it answers `RATE_LIMITED`.

## OpenAPI snapshot

The schema is generated from the code, so it is always current:

```bash
curl http://localhost:8000/openapi.json -o openapi.json
# or, without a running server:
python -c "from app.main import app; import json; print(json.dumps(app.openapi(), indent=2))" > openapi.json
```
