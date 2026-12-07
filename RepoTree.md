docextract-ai/
├── .github/
│   ├── workflows/
│   │   ├── ci.yml                    # 4-job parallel gate: secrets scan, ruff, mypy, pytest (postgres:16 service)
│   │   └── .gitkeep
│   ├── COMMIT_CONVENTION.md
│   ├── CONTRIBUTING.md
│   └── PULL_REQUEST_TEMPLATE.md
├── apps/
│   ├── api/
│   │   ├── alembic/
│   │   │   ├── versions/
│   │   │   │   └── 0001_initial_schema.py   # still the single migration — full schema incl. extraction_jobs queue (Phase 7) + review/audit/export tables (Phase 8)
│   │   │   ├── env.py
│   │   │   └── script.py.mako
│   │   ├── app/
│   │   │   ├── api/
│   │   │   │   └── v1/
│   │   │   │       ├── endpoints/
│   │   │   │       │   ├── __init__.py
│   │   │   │       │   ├── auth.py        # (Phase 4) GET /auth/me
│   │   │   │       │   ├── audit.py      # (9C) GET /audit/documents/{id}/logs; NEW (9D) GET /audit/logs — org-wide trail, newest-first, all four roles read
│   │   │   │       │   ├── documents.py   # (Phase 5) upload-url + confirm [confirm now commits + enqueues job]; (9B) GET /documents list; (9C) GET /{id} detail + GET /{id}/download; NEW (9D) GET /summary — GROUP BY status counts for the dashboard
│   │   │   │       │   ├── export.py      # (Phase 8) create export + list; (9C) GET /documents/{id}/exports/{id}/download; NEW (9D) GET "" — org-wide export register with joined document file name; UPDATED (post-9D) uses direct upload_bytes instead of httpx+presigned URL
│   │   │   │       │   ├── extraction.py   # (Phase 7) GET /documents/{document_id}/extraction-status — document status + latest job row for polling clients
│   │   │   │       │   ├── health.py
│   │   │   │       │   └── review.py      # (Phase 8) list fields + correct/accept/reject field + approve/reject document; NEW (9D) GET /queue — reviewable documents (needs_review + ready_for_review), newest-first
│   │   │   │       ├── __init__.py
│   │   │   │       └── router.py         # mounts /auth + /documents + /extraction (Phase 7) + /review + /exports (Phase 8) + /audit (9C) — no mount changes in 9D, only new routes within existing routers
│   │   │   ├── auth/                    # (Phase 4→9C.1) JWT validation + RBAC dependencies
│   │   │   │   ├── __init__.py
│   │   │   │   ├── dependencies.py      # get_current_user, require_roles, load_role_names
│   │   │   │   └── jwt_validator.py     # UPDATED (9C.1) hybrid dispatcher: reads unverified header alg/kid → HS256 shared-secret path OR ES256/RS256 via PyJWKClient against {SUPABASE_URL}/auth/v1/.well-known/jwks.json; explicit algorithms allowlist (algorithm-confusion safe); DECODE_OPTIONS verify_aud=False (aud not a trust boundary — authorization comes from the roles table); cast(Any,…) for mypy strict Options compatibility
│   │   │   ├── db/
│   │   │   │   ├── models/
│   │   │   │   │   ├── __init__.py
│   │   │   │   │   ├── core.py
│   │   │   │   │   ├── documents.py     # documents table + processing/review status machine
│   │   │   │   │   ├── extraction.py    # extracted_fields / extracted_tables rows (review_status, original_value_text) + ExtractionJob (extraction_jobs queue: lease, attempts, failure codes) — Phase 7
│   │   │   │   │   └── governance.py    # audit_logs (append-only), review_actions, exports
│   │   │   │   ├── __init__.py
│   │   │   │   ├── base.py
│   │   │   │   ├── seed.py
│   │   │   │   └── session.py
│   │   │   ├── domain/
│   │   │   │   ├── __init__.py
│   │   │   │   └── enums.py             # domain enums incl. JobStatus (Phase 7) + FieldReviewStatus (pending/accepted/corrected/rejected/missing, Phase 8)
│   │   │   ├── extraction/              # (Phase 6) the provider seam — pure library, no FastAPI/DB/queue
│   │   │   │   ├── __init__.py
│   │   │   │   ├── base.py             # ExtractionProvider ABC (one async method)
│   │   │   │   ├── confidence.py        # calculate_confidence: source quality × evidence/validation penalties, required-field floor
│   │   │   │   ├── factory.py           # get_extraction_provider: mock|light_parser|vision from EXTRACTION_MODE
│   │   │   │   ├── light_parser_provider.py  # pypdf text extraction, regex fields, keyword doc-type classifier
│   │   │   │   ├── mock_provider.py    # seeded deterministic invoice fixture
│   │   │   │   └── openai_vision_provider.py  # NEW (Phase 10) GPT-4o Vision extraction with pdf2image+Poppler rendering; UPDATED (ADR-005) capability negotiation (json_schema → json_object → plain JSON) for multi-provider support; UPDATED (ADR-006) tolerant response models (str|float|int|None), required-but-nullable provenance fields with after-validator backfill, ragged table row normalizer (pad/truncate instead of reject), markdown fence stripping, quality gap warnings (vision_confidence_default_used, vision_page_number_missing, vision_evidence_span_missing), structured error envelope on validation failure
│   │   │   ├── schemas/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── audit.py             # (Phase 8) audit-log read models — 9C timeline + 9D org-wide trail both render AuditLogOut rows
│   │   │   │   ├── documents.py          # (Phase 5) UploadUrl*/ConfirmUpload*/DocumentOut models
│   │   │   │   ├── documents_list.py    # (9B) DocumentsListQuery (skip ≥ 0, limit 1–100 clamp) + DocumentsListOut (documents + total, reuses DocumentOut) — reused by the 9D review queue
│   │   │   │   ├── documents_summary.py # NEW (9D) DocumentsSummaryOut — total + awaiting_review + in_pipeline + approved + failed + by_status dict (dashboard stat strip)
│   │   │   │   ├── export.py            # (Phase 8) ExportCreate (JSON/CSV) + ExportOut (status, row_count, expires_at)
│   │   │   │   ├── extraction.py        # (Phase 6) DocumentTypePrediction, ExtractedField, ExtractedTable, ExtractionResult; SOURCES/DOCUMENT_TYPES vocabularies
│   │   │   │   ├── jobs.py              # (Phase 7) ExtractionJobOut + ExtractionStatusResponse — the queue's wire contract (9C Job tab polls it)
│   │   │   │   ├── review.py            # (Phase 8) field-review + document-approval request/response models; UPDATED (post-ADR-006) FieldOut gains @computed_field display_value that coalesces typed columns (text > number > date > json) for review UI
│   │   │   │   └── workspace.py         # NEW (9D) ExportListItemOut (ExportOut + document_id + document_file_name) — the org-wide export register row shape
│   │   │   ├── services/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── approval.py          # (Phase 8) check_approval_eligibility, approve_document, reject_document — the 409 blockers the 9C panel previews
│   │   │   │   ├── audit.py             # (Phase 8) write_audit_log — append-only, no update/delete path (9C/9D audit routers are read-only)
│   │   │   │   ├── documents.py         # (Phase 5) request_upload_url + confirm_upload — UPDATED (post-9D): confirm_upload now calls create_extraction_job in the same transaction so the worker has work to claim; the endpoint commits (get_db closes without committing)
│   │   │   │   ├── documents_list.py    # (9B) list_documents — org-scoped WHERE, count + page in one transaction, created_at DESC id DESC
│   │   │   │   ├── export.py            # (Phase 8) generate_export (accepted/corrected fields only; expires_at = now + RETENTION_DAYS), list_document_exports, failure write-back; UPDATED (post-9D) uses storage.upload_bytes instead of httpx+presigned URL
│   │   │   │   ├── file_validation.py   # magic bytes, encryption, page count (pure)
│   │   │   │   ├── jobs.py              # (Phase 7) create_extraction_job — idempotent enqueue; sets document.status = QUEUED in the same flush
│   │   │   │   ├── review.py            # (Phase 8) list_document_fields, correct_field (original_value_text preserved), accept_field, reject_field — SELECT ... FOR UPDATE
│   │   │   │   ├── usage.py             # row-locked daily quota (FOR UPDATE)
│   │   │   │   └── workspace.py         # NEW (9D) documents_summary (one GROUP BY + Python bucket sums) + list_review_queue (server-side WHERE on REVIEWABLE_STATUSES) + REVIEWABLE_STATUSES / PIPELINE_STATUSES tuples
│   │   │   ├── storage/                 # (Phase 5) provider abstraction
│   │   │   │   ├── __init__.py
│   │   │   │   ├── base.py              # StorageProvider ABC + SignedUpload/StorageObjectMeta — UPDATED (post-9D) adds upload_bytes method for direct server-side uploads (no presigned URL needed)
│   │   │   │   ├── factory.py           # get_storage: supabase|minio from STORAGE_PROVIDER
│   │   │   │   ├── minio_provider.py   # Local Docker backend (minio SDK 7.2.20) — UPDATED (Phase 10): now talks to SeaweedFS's S3 gateway; same SDK, new target; UPDATED (post-9D) "Split-Brain" client pattern: internal client (s3:8333) for backend ops, public client (localhost:9000) for browser-facing presigned URLs
│   │   │   │   └── supabase_provider.py # hosted demo backend (storage3 2.34.1); UPDATED (post-9D) implements upload_bytes
│   │   │   ├── workers/                 # (Phase 7) standalone queue consumer — `python -m app.workers.runner`; imports nothing from FastAPI (ADR-004: the queue is the only integration point)
│   │   │   │   ├── __init__.py
│   │   │   │   ├── job_processor.py    # the unit of work: a claimed LEASED job → SUCCEEDED or raise
│   │   │   │   ├── persistence.py      # ExtractionResult → typed field/table rows + confidence; UPDATED (post-ADR-006) _sanitize_text_value replaces common PDF text layer mojibake (\u0015 → ₹, \u0016 → €, \u0017 → £, \u0018 → $, \u0019 → ¥) before typed routing
│   │   │   │   ├── retry.py            # error classification → backoff retry or dead-letter FAILED
│   │   │   │   └── runner.py           # the boring main loop: claim → process → commit → sleep WORKER_POLL_SECONDS
│   │   │   ├── __init__.py
│   │   │   ├── config.py               # EXTRACTION_MODE (Phase 6); CONFIDENCE_THRESHOLD + RETENTION_DAYS (Phases 7–8); WORKER_* (Phase 7); UPDATED (9C.1) jwt_jwks_url property ({SUPABASE_URL}/auth/v1/.well-known/jwks.json); UPDATED (ADR-005) OPENAI_BASE_URL setting for multi-provider support
│   │   │   ├── errors.py               # + ExtractionProvider/Confidence exceptions (6); + Job* (7); + APPROVAL_BLOCKED 409 ApprovalBlockedException (8) — 9C's client throws ApiError from these envelopes
│   │   │   ├── logging_config.py
│   │   │   ├── main.py
│   │   │   └── middleware.py
│   │   ├── tests/                       # 185+ tests across 25+ modules (postgres:16-backed) — was 173 pre-ADR-006, +12 display_value/mojibake tests
│   │   │   ├── __init__.py
│   │   │   ├── conftest.py              # app/client + JWT-role fixtures + storage override; job/document/3-fields seeding helper (Phases 7–8); UPDATED (9C.1) ES256 keypair fixture + fake PyJWKClient for asymmetric-path tests
│   │   │   ├── fakes.py                 # (Phase 5) FakeStorageProvider; UPDATED (post-9D) implements upload_bytes
│   │   │   ├── test_approval_logic.py   # (Phase 8) 7 tests — eligibility, low-confidence pending → 409, required-field block, approve, reject
│   │   │   ├── test_audit_trail.py      # (Phase 8) 5 tests — review actions logged, append-only immutability, audit trail query
│   │   │   ├── test_auth.py             # (Phase 4→9C.1) 14 tests — was 10; +4 ES256 asymmetric-path tests (fake JWKS, kid routing, algorithm-confusion rejection, unknown-kid refresh)
│   │   │   ├── test_confidence.py       # (Phase 6) 13 confidence-arithmetic tests
│   │   │   ├── test_documents_list.py   # (9B) 5 tests — org scoping, newest-first paging (distinct timestamps), all-four-roles read, 401 envelope, 422 pagination clamps
│   │   │   ├── test_documents_upload.py # (Phase 5) 11 end-to-end contract tests — UPDATED (post-9D): happy-path assertion now expects "queued" (confirm enqueues a job in-tx)
│   │   │   ├── test_error_format.py    # 2 tests
│   │   │   ├── test_export.py          # (Phase 8) 8 tests — JSON, CSV, accepted/corrected-only, expires_at (+RETENTION_DAYS), list, failure write-back; UPDATED (post-9D) uses upload_bytes instead of httpx monkeypatch
│   │   │   ├── test_field_display_value.py  # NEW (post-ADR-006) 5 tests — display_value coalescence order (text > number > date > json), decimal scale preservation, None handling, serialization, corrected-field-wins-text
│   │   │   ├── test_file_validation.py  # (Phase 5) 7 pure validation tests
│   │   │   ├── test_health.py           # 2 tests
│   │   │   ├── test_job_creation.py     # (Phase 7) 5 tests — fresh insert, active-job idempotent return, IntegrityError race
│   │   │   ├── test_light_parser.py    # (Phase 6) 13 tests, builds real text-bearing PDFs with pypdf
│   │   │   ├── test_mock_provider.py   # (Phase 6) 10 determinism/fixture tests
│   │   │   ├── test_mojibake_sanitization.py  # NEW (post-ADR-006) 5 tests — currency symbol repair (₹,€,£,$,¥), numeric routing after repair, non-mojibake passthrough, None handling, mixed content
│   │   │   ├── test_retry_policy.py    # (Phase 7) 12 tests — classification, backoff, dead-lettering
│   │   │   ├── test_review_fields.py   # (Phase 8) 8 tests — list, correct+original preserved, accept, reject, RBAC write-gate, concurrent edit lock, status transitions
│   │   │   ├── test_review_surface.py  # (9C) 6 tests — document detail read, source download, audit list, export download bytes + headers, org scoping, 401 envelope
│   │   │   ├── test_schema.py           # 9 tests
│   │   │   ├── test_seed.py             # 5 tests
│   │   │   ├── test_usage_limits.py    # (Phase 5) 5 quota tests
│   │   │   ├── test_vision_provider.py  # (Phase 10) 11 tests — provider construction, capability negotiation (json_schema → json_object → plain), base_url configuration, quality gap warnings, tolerant models, row normalizer, fence stripping; UPDATED (ADR-005, ADR-006) with 43 tests total
│   │   │   ├── test_worker.py           # (Phase 7) 7 tests — claim, process, persist, status transitions
│   │   │   ├── test_worker_concurrency.py # (Phase 7) 2 tests — SKIP LOCKED claiming
│   │   │   └── test_workspace_surfaces.py # NEW (9D) 14 tests — summary counts + foreign-org absence + empty-org zeros; queue only-reviewable + org-scoped + empty; org exports joined name + org-scoping + empty; org audit newest-first + org-scoped + empty; 4-way parametrized unauthenticated-401
│   │   ├── alembic.ini
│   │   └── pyproject.toml              # UPDATED (9C.1) pinned pyjwt[crypto]>=2.14 (cryptography extra for ES256/RS256); no other new runtime deps in 9D (read surfaces reuse sqlalchemy/pydantic)
│   └── web/                             # Next.js 16 + React 19 + Tailwind v4, Ink-on-Paper design system; 9B auth+register+upload; 9C full review screen; 9D four workspace surfaces; post-9D pipeline + PDF-pane + Decimal-wire fixes; post-ADR-006 display_value rendering
│       ├── app/
│       │   ├── (app)/
│       │   │   ├── audit/
│       │   │   │   └── page.tsx         # NEW (9D) server shell around AuditTrailView — the org-wide append-only trail (was a 404 nav destination)
│       │   │   ├── dashboard/page.tsx   # UPDATED (9D) server shell around DashboardView — replaced the 9A placeholder with real stat strip + worklists
│       │   │   ├── documents/
│       │   │   │   ├── [id]/
│       │   │   │   │   ├── error.tsx    # (9C) route-segment error boundary — client component, reset + route back to the register
│       │   │   │   │   ├── loading.tsx  # (9C) route-segment skeleton in the real two-column shape (PDF pane + field rows)
│       │   │   │   │   └── page.tsx     # (9C) server shell — metadata + await params (Next 16 dynamic-params-as-Promise) around DocumentDetailView
│       │   │   │   └── page.tsx        # (9B) server page around DocumentsView
│       │   │   ├── exports/
│       │   │   │   └── page.tsx         # NEW (9D) server shell around ExportsRegisterView — the org-wide export register (was a 404 nav destination)
│       │   │   ├── review/
│       │   │   │   └── page.tsx         # NEW (9D) server shell around ReviewQueueView — the reviewer's work queue (was aliased to /documents)
│       │   │   ├── upload/page.tsx     # (9B) server page around UploadView
│       │   │   └── layout.tsx           # the auth guard: requireUser() + fetchCurrentUserRoles() → AppShell with email + roles props
│       │   ├── (auth)/
│       │   │   ├── auth/callback/route.ts # (9B) exchangeCodeForSession(code) → forward; failure → /login?authError=…
│       │   │   └── login/page.tsx      # (9B) server wrapper + Suspense boundary around the real LoginForm
│       │   ├── globals.css              # the design system: @theme tokens (ink/paper/rule/accent, confidence + status scales, radius 0/2/4, font bindings) — no tailwind.config.js exists
│       │   ├── layout.tsx               # root layout — fonts + <Providers> (TanStack Query) + <Toaster> (sonner, square/hairline-styled)
│       │   └── page.tsx                 # (9B) root redirect by real auth state: signed in → /dashboard, signed out → /login
│       ├── components/
│       │   ├── audit/                    # (9C) per-document timeline; (9D) reuses the same primitives for the org-wide trail
│       │   │   ├── __tests__/
│       │   │   │   └── audit-timeline.test.tsx # (9C) 4 tests
│       │   │   ├── audit-event.tsx      # (9C) one trail entry — square dot (ink=human, muted=system) + "field — corrected" verb title + field/reason as prose
│       │   │   ├── audit-timeline.tsx  # (9C) vertical rail (border-l hairline), newest first, honest empty state — reused unchanged by the 9D org-wide view
│       │   │   └── audit-trail-view.tsx # NEW (9D) org-wide trail — renders AuditTimeline with useOrgAuditLogs data + Newer/Older pager at 20/page
│       │   ├── auth/
│       │   │   ├── __tests__/
│       │   │   │   └── login.test.tsx     # (9B) 3 tests
│       │   │   └── login-form.tsx      # (9B) email/password form + 4 one-click demo buttons; toasts via sonner
│       │   ├── dashboard/               # NEW in 9D
│       │   │   ├── __tests__/
│       │   │   │   └── dashboard-view.test.tsx # NEW (9D) 3 tests — stat tiles render real numbers, awaiting-review tile links to /review, recent-documents links to detail
│       │   │   └── dashboard-view.tsx  # NEW (9D) 4 hairline stat tiles (mono numerals; Awaiting-review tile is a Link to /review) + Awaiting-review panel (top 5 from useReviewQueue) + Recent-documents panel (top 5 from useDocuments); per-panel skeletons + honest empty states
│       │   ├── documents/
│       │   │   ├── __tests__/
│       │   │   │   ├── document-detail.test.tsx # (9C) 4 tests
│       │   │   │   └── documents-table.test.tsx # (9B) 4 tests — UPDATED (post-9D): react-pdf mock now exposes the pdfjs named export (worker registration reads GlobalWorkerOptions at import time)
│       │   │   ├── document-detail-view.tsx # (9C) the orchestrator — UPDATED (post-9D): imports PdfViewer via next/dynamic({ ssr: false }) so the server never evaluates pdf.js's browser-API code ("document is not defined")
│       │   │   ├── document-row.tsx    # (9B) one register row — 9C makes the filename the link to /documents/{id}; nine-status badge map (two-tone rule)
│       │   │   ├── documents-table.tsx # (9B) skeleton (row-shaped), error + retry, empty state, skip/limit pagination
│       │   │   └── documents-view.tsx  # (9B) client half — owns skip state, hands query data/status to the table
│       │   ├── export/                  # (9C) per-document export panel; (9D) org-wide register
│       │   │   ├── __tests__/
│       │   │   │   └── export-panel.test.tsx # (9C) 4 tests — UPDATED (post-9D): mock exposes useExportDownloadUrl; download-link assertion now checks the blob URL (Bearer-authenticated fetch) instead of the old plain HTTP href
│       │   │   ├── export-panel.tsx    # (9C) Export JSON/CSV buttons (disabled until approved — honest UI for the backend's 409), past-export list
│       │   │   ├── export-row.tsx      # (9C→post-9D) one export row — UPDATED: download switched from a plain <a href> (wrong path, no Bearer token) to the useExportDownloadUrl blob-URL hook; formatTimestamp implemented inline via Intl.DateTimeFormat
│       │   │   └── exports-register-view.tsx # NEW (9D) org-wide export table — Document (link) / Format / Status / Rows / Created / Expires / Download (blob URL); empty state "approve a document to export"; pagination
│       │   ├── jobs/                    # (9C)
│       │   │   └── job-status-tab.tsx  # (9C) document status + latest job (attempts vs ceiling, error codes) — 3s poll that returns false on terminal statuses
│       │   ├── layout/
│       │   │   ├── __tests__/
│       │   │   │   ├── demo-mode-banner.test.tsx  # 2 tests — hidden when off, exact copy when on
│       │   │   │   └── sidebar.test.tsx           # 5 tests — nav renders, session footer, collapse, expand (updated in 9B for props)
│       │   │   ├── app-shell.tsx       # (9B) the frame — threads userEmail/userRoles to Sidebar + Topbar
│       │   │   ├── demo-mode-banner.tsx  # 32px conditional strip (env.demoMode) + expandable explanation — honesty as a design feature
│       │   │   ├── nav-items.ts        # 6 destinations — UPDATED (9D): Review href /documents → /review (1:1 nav-route contract; fixes the double-active-sidebar-item bug); Audit icon ScrollText
│       │   │   ├── sidebar.tsx         # (9B) 240px→64px CSS rail + real session footer; active item from usePathname
│       │   │   └── topbar.tsx          # (9B) 56px chrome — title prop + Radix DropdownMenu user menu with working sign-out
│       │   ├── pdf/                     # (9C)
│       │   │   ├── pdf-toolbar.tsx     # (9C) page n/N prev/next, zoom out/in clamped MIN_SCALE..MAX_SCALE
│       │   │   └── pdf-viewer.tsx      # (9C→post-9D) react-pdf Document/Page — UPDATED: static react-pdf imports + worker registered via new URL('pdfjs-dist/build/pdf.worker.min.mjs', import.meta.url) (Turbopack bundles it as a static asset); SSR bypass lives at the parent (document-detail-view.tsx), not here
│       │   ├── providers.tsx           # (9B) QueryClientProvider — one QueryClient per browser session, 60s staleTime
│       │   ├── review/                  # (9C) per-document field review; (9D) org-wide queue
│       │   │   ├── __tests__/
│       │   │   │   └── field-row.test.tsx # (9C) 6 tests
│       │   │   ├── correct-field-form.tsx # (9C) react-hook-form inline replacement — optional reason travels to the audit trail verbatim
│       │   │   ├── document-actions.tsx # (9C) document verdict — client-side blocker preview (same two conditions as the backend's 409), reject with optional reason
│       │   │   ├── field-list.tsx      # (9C) owns the three field mutations + one correctingFieldId; invalidates fields/document/audit in one sweep
│       │   │   ├── field-row.tsx      # (9C) one field — mono value, confidence badge (≥0.9/≥0.75), status badge once decided, "machine:" provenance line, Accept/Correct/Reject; UPDATED (post-ADR-006) renders field.display_value instead of field.value_text so typed columns (dates, numbers) appear in review UI
│       │   │   └── review-queue-view.tsx # NEW (9D) reviewer's work queue — table of needs_review/ready_for_review docs (filename link, accent status badge, timestamp); empty state "Queue clear — nothing awaits review" (NOT the register's upload copy); pagination
│       │   ├── ui/
│       │   │   ├── badge.tsx           # variants = the domain model: confidence-high/mid/low (font-mono) + status-* mapping FieldReviewStatus
│       │   │   ├── button.tsx          # shadcn-style, asChild via @radix-ui/react-slot, radius forced to rounded-none
│       │   │   ├── card.tsx            # (9B) shadcn primitive
│       │   │   ├── dropdown-menu.tsx   # (9B) shadcn/Radix primitive — the topbar user menu
│       │   │   ├── input.tsx           # (9B) shadcn primitive — login form fields
│       │   │   ├── label.tsx           # (9B) shadcn primitive
│       │   │   ├── progress.tsx        # (9B) shadcn primitive — upload coarse progress
│       │   │   ├── separator.tsx       # (9B) shadcn primitive
│       │   │   └── table.tsx           # (9B) shadcn primitive — the documents register
│       │   └── upload/
│       │       ├── __tests__/
│       │       │   └── dropzone.test.tsx # (9B) 3 tests
│       │       ├── dropzone.tsx        # (9B) react-dropzone wrapper: PDF-only, ≤10 MB client-side (mirrors backend), rejection reasons listed
│       │       └── upload-view.tsx     # (9B) coarse 3-step progress (minted → in-flight → confirmed), file card, outcome toasts, success → /documents
│       ├── lib/
│       │   ├── api.ts                  # (9B→9C→post-9D) typed API client — fetchWithAuth (bearer, error envelope → ApiError); 9C review/export/audit/extraction calls + fetchBytesAsBlobUrl (the one Bearer-authenticated byte fetch both downloads share); UPDATED (post-9D): FieldRecordWire + toField boundary transform (Pydantic v2 serializes Decimal as a JSON string → confidence coerced to number client-side, fixing the toFixed crash); getExportDownloadUrl prefixed with /exports (router mount); 9D adds getDocumentsSummary / getReviewQueue / getOrgExports / getOrgAuditLogs; UPDATED (Phase 10): apiBaseUrl now context-aware — SSR reads API_URL (Docker internal: http://api:8000/api/v1), browser reads NEXT_PUBLIC_API_URL (http://localhost:8000/api/v1)
│       │   ├── auth-client.ts          # (9B) browser auth actions + DEMO_ACCOUNTS
│       │   ├── auth.ts                 # (9B) server-side: getCurrentUser/requireUser/fetchCurrentUserRoles
│       │   ├── env.ts                  # Zod-validated NEXT_PUBLIC_* — fail-fast; SUPABASE_URL + ANON_KEY required; UPDATED (Phase 10) API_URL added (server-only, optional) with context-aware apiBaseUrl derivation for Docker Compose networking
│       │   ├── fonts.ts                # Inter + JetBrains Mono via next/font
│       │   ├── queries.ts              # (9B→9C→9D) useDocuments (object params {page,pageSize}, keepPreviousData, ApiError generic) + useUploadDocument ({file} destructure, returns DocumentSummary-shape); 9C's 13 hooks (detail, fields, audit, exports, extraction-status terminal-aware poll, both download-URL queries at staleTime/gcTime Infinity, six verdict mutations); 9D adds useDocumentsSummary / useReviewQueue / useOrgExports / useOrgAuditLogs; invalidation sweeps extended so every verdict refreshes summary + queue + org trails
│       │   ├── supabase-browser.ts    # (9B) createBrowserClient singleton
│       │   ├── supabase-server.ts     # (9B) server-component client; middleware refreshes cookies
│       │   └── utils.ts                # cn() = clsx + tailwind-merge
│       ├── public/                      # NOTE: pdf.worker.min.mjs was copied here during PDF-worker debugging then REMOVED (post-9D) — the working setup bundles the worker from node_modules via new URL(import.meta.url), so the static copy was dead weight that also polluted ESLint
│       ├── .gitkeep                    # kept from the Phase 1 scaffold
│       ├── .prettierignore             # ignores components/ui + build artifacts
│       ├── .prettierrc
│       ├── components.json             # shadcn manifest — Tailwind v4 token mode
│       ├── eslint.config.mjs           # ESLint 9 flat config on eslint-config-next's native flat exports
│       ├── middleware.ts               # (9B) session refresh + guard for the six (app) routes — prefix match covers /documents/[id] and the 9D /review /exports /audit routes
│       ├── next-env.d.ts               # generated by Next 16
│       ├── next.config.ts              # still empty — API calls go direct to NEXT_PUBLIC_API_URL
│       ├── package.json                # 8 scripts; deps: react-pdf ^11.1.0, react-hook-form ^7.64.0; UPDATED (post-9D) pdfjs-dist ^6.5.438 pinned as a DIRECT dependency (was transitive) so the worker URL version matches react-pdf's bundled copy
│       ├── package-lock.json
│       ├── postcss.config.mjs          # @tailwindcss/postcss
│       ├── tsconfig.json               # strict, @/* → ./* alias
│       ├── vitest-setup/index.ts       # jest-dom matchers + jsdom matchMedia mock
│       └── vitest.config.ts            # jsdom, globals: true, @ alias, setup file — 48 tests across 9 suites (was 36/9 pre-9D; 9D adds 4 suites × 3 tests: dashboard-view, review-queue-view, exports-register-view, audit-trail-view)
├── docker/                              # (Phase 10) Local Docker Mode — SeaweedFS-based S3 storage, Postgres, FastAPI API, extraction worker, Next.js web. All six services orchestrated via docker-compose.
│   ├── Dockerfile.api                  # NEW (Phase 10) multi-stage Python 3.12 slim build — installs poppler-utils (pdftotext, pdfimages, pdfinfo) + libmagic for file_validation, runs alembic upgrade head then uvicorn
│   ├── Dockerfile.web                  # NEW (Phase 10) multi-stage Node 20 alpine build — deps / build (next build with NEXT_PUBLIC_* baked as ARGs) / standalone runtime. Labels OCI metadata, runs as nextjs:nodejs (non-root), HEALTHCHECK on /api/health, exposes 3000
│   ├── Dockerfile.worker               # NEW (Phase 10) mirrors Dockerfile.api minus the uvicorn CMD — runs `python -m app.workers.runner` instead
│   ├── docker-compose.yml              # NEW (Phase 10) six services: db (postgres:16-alpine, healthy), s3 (chrislusf/seaweedfs:latest, server mode master+volume+filer+S3 on internal 8333 exposed as 9000, no healthcheck — init script waits), s3-init (one-shot python:3.12-slim creating the `documents` bucket via minio SDK with 30-attempt retry), api (builds Dockerfile.api, depends on db+healthy and s3-init+completed), worker (same env, runs the queue consumer), web (builds Dockerfile.web, API_URL=http://api:8000/api/v1 for SSR, NEXT_PUBLIC_API_URL=http://localhost:8000/api/v1 for browser); UPDATED (ADR-005) passes OPENAI_BASE_URL to api and worker containers
│   ├── seaweedfs-s3.json              # NEW (Phase 10) SeaweedFS S3 identity config — admin identity with minioadmin credentials and full action set (Admin/Read/Write/List/CreateBucket/DeleteBucket). Mounted read-only into the s3 container.
│   ├── init-bucket.sh                  # NEW (Phase 10) Python one-shot script that installs the minio SDK, then with 30 retries (2s apart) creates the `documents` bucket idempotently on SeaweedFS at s3:8333. Runs as s3-init container, exits 0 on success.
│   └── .env                            # NEW (Phase 10, gitignored) — runtime env for docker-compose: real Supabase project credentials (SUPABASE_URL, SUPABASE_JWT_SECRET, SUPABASE_ANON_KEY), POSTGRES_PASSWORD=localdev, MINIO_ROOT_USER/PASSWORD (used by SeaweedFS as S3 access/secret keys), EXTRACTION_MODE=mock, OPENAI_BASE_URL=https://api.openai.com/v1 (or Groq/OpenRouter for multi-provider testing). Never committed — holds real secrets.
├── docs/
│   ├── adr/
│   │   ├── ADR-001-public-demo-uses-mock-mode.md
│   │   ├── ADR-002-local-docker-uses-real-vision-llm.md
│   │   ├── ADR-003-use-pypdf-instead-of-pymupdf.md
│   │   ├── ADR-004-postgres-queue-instead-of-redis.md
│   │   ├── ADR-005-openai-compatible-provider-negotiation.md  # NEW (Phase 10) records the decision to implement capability negotiation (json_schema → json_object → plain JSON) for multi-provider Vision LLM support (OpenAI, Groq, OpenRouter) via graceful degradation on HTTP 400
│   │   └── ADR-006-vision-output-quality-and-observability.md  # NEW (Phase 10) records the decision to harden Vision LLM extraction with tolerant response models, required-but-nullable provenance fields, ragged table row normalization, markdown fence stripping, mojibake sanitization, display_value coalescence, and quality gap warnings
│   ├── architecture.md
│   ├── demo-mode-explanation.md
│   ├── local-docker-mode-explanation.md  # NEW (Phase 10) narrative: the MinIO supply-chain incident of 2026-09-11, why SeaweedFS was chosen, and how the StorageProvider abstraction from Phase 5 made the migration a config change
│   ├── phase-2.5-ci-gate.md            # (Phase 2.5) CI gate learning note
│   ├── phase-03-database.md            # (Phase 3) database learning note
│   ├── phase-04-auth.md                # (Phase 4) auth learning note
│   ├── phase-05-storage-upload.md      # (Phase 5) storage/upload learning note
│   ├── phase-plan.md                   # UPDATED (Phase 10) Phases 01–10 Complete; 11–12 Not Started. Phase 10 milestone: full Docker Compose stack with SeaweedFS, working end-to-end pipeline in mock mode + real Vision mode with multi-provider support and production-grade extraction quality
│   └── product-contract.md
├── scripts/
│   ├── init_project.ps1
│   ├── init_project.sh
│   ├── verify_export_roundtrip.py      # (Phase 8) opt-in live round-trip
│   └── verify_upload_roundtrip.py      # (Phase 5) opt-in live Supabase round-trip
├── .editorconfig
├── .env.example                        # UPDATED (Phase 10) — added DOCKER section documenting docker/.env's required variables (POSTGRES_PASSWORD, MINIO_ROOT_USER/PASSWORD, SUPABASE_URL/JWT_SECRET/ANON_KEY, EXTRACTION_MODE, OPENAI_BASE_URL with provider recipes) with sensible defaults
├── .gitignore                          # UPDATED (Phase 10) added docker/.env (real Supabase credentials live there, never committed); previously + .vercel / .turbo / *.tsbuildinfo / coverage/ (Phase 9A)
├── LICENSE
├── Makefile                            # install also runs `cd apps/web && npm install`; dual-end lint/format/typecheck/test; dev-web, test-e2e, seed-demo, reset-demo, docker-up/down/clean; UPDATED (Phase 10) docker-up/docker-down targets wrap the new docker/ compose stack
└── README.md                           # UPDATED (Phase 10) — Local Docker Mode section with one-command startup (`docker compose up --build`), the MinIO → SeaweedFS migration rationale, the API_URL vs NEXT_PUBLIC_API_URL SSR/browser split, and multi-provider Vision LLM support (OpenAI, Groq, OpenRouter)