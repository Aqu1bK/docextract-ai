## REPO TREE STRUCTURE

_Synced with the repository's tracked files (`git ls-files`). Build artifacts
(`node_modules/`, `.next/`, caches, virtualenvs) are excluded by design._

```text
docextract-ai/
├── .github/
│   ├── workflows/
│   │   ├── ci.yml                    # 6-job gate: secrets scan, ruff, mypy, pytest (cov ≥90%), web-quality, Playwright e2e
│   │   ├── deploy.yml                # (Phase 11) build verification + Render keep-alive cron (every 5 min)
│   │   └── .gitkeep
│   ├── COMMIT_CONVENTION.md
│   ├── CONTRIBUTING.md
│   └── PULL_REQUEST_TEMPLATE.md
├── apps/
│   ├── api/
│   │   ├── alembic/
│   │   │   ├── versions/
│   │   │   │   ├── 0001_initial_schema.py            # Full initial schema: queue + review/audit/export tables
│   │   │   │   └── 0002_drop_organization_settings.py  # (Phase 12.6) drops organization_settings table (Settings surface removed)
│   │   │   ├── env.py                # (Phase 11) reads DATABASE_URL_SESSION for migrations if present (Supabase session pooler)
│   │   │   └── script.py.mako
│   │   ├── app/
│   │   │   ├── api/
│   │   │   │   ├── v1/
│   │   │   │   │   ├── endpoints/
│   │   │   │   │   │   ├── __init__.py
│   │   │   │   │   │   ├── admin.py          # (Phase 11.5) failed-jobs list + retry + active-users/storage stats — jobs:retry / audit:read
│   │   │   │   │   │   ├── audit.py          # GET /logs (audit:read gate) and GET /documents/{id}/logs (review surface)
│   │   │   │   │   │   ├── auth.py           # (Phase 11.5) GET /auth/me returns MeOut with computed capabilities
│   │   │   │   │   │   ├── documents.py      # (Phase 11.5) scope-aware reads (all/own/approved) via resolve_document_scope
│   │   │   │   │   │   ├── export.py         # (Phase 8/9D) create/list/download exports
│   │   │   │   │   │   ├── extraction.py     # (Phase 7) GET /documents/{id}/extraction-status
│   │   │   │   │   │   ├── health.py         # (Phase 11) /healthz/ready probe for Render/K8s
│   │   │   │   │   │   ├── review.py         # (Phase 11.5) GET /queue gated by documents:view_queue
│   │   │   │   │   │   └── users.py          # (Phase 12) /users CRUD + per-user activity — one gate: users:manage
│   │   │   │   │   ├── __init__.py
│   │   │   │   │   └── router.py             # mounts every endpoint router under the /api/v1 prefix
│   │   │   │   └── __init__.py
│   │   │   ├── auth/
│   │   │   │   ├── dependencies.py   # (Phase 11.5) require_capabilities(), resolve_document_scope() added
│   │   │   │   ├── init.py           # package docstring module (this package has no __init__.py)
│   │   │   │   └── jwt_validator.py  # (Phase 9C.1) hybrid HS256/ES256 (JWKS) validator
│   │   │   ├── db/
│   │   │   │   ├── models/
│   │   │   │   │   ├── __init__.py
│   │   │   │   │   ├── core.py               # Organization, Role, User, UserRole (Setting dropped in migration 0002)
│   │   │   │   │   ├── documents.py          # Document (incl. uploaded_by FK), DocumentPage
│   │   │   │   │   ├── extraction.py         # ExtractionJob, ExtractedField, ExtractedTable
│   │   │   │   │   └── governance.py         # AuditLog, ReviewAction, Export, UsageLimit
│   │   │   │   ├── __init__.py
│   │   │   │   ├── base.py           # declarative Base
│   │   │   │   ├── seed.py           # (Phase 3/11) idempotent demo seeder
│   │   │   │   └── session.py        # engine + SessionLocal + get_db dependency
│   │   │   ├── domain/
│   │   │   │   ├── __init__.py
│   │   │   │   └── enums.py                  # (Phase 11.5) ROLE_CAPABILITIES map, scope literals, capabilities_for_roles(), scope_for_capabilities()
│   │   │   ├── extraction/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── base.py
│   │   │   │   ├── confidence.py
│   │   │   │   ├── factory.py
│   │   │   │   ├── light_parser_provider.py
│   │   │   │   ├── mock_provider.py
│   │   │   │   └── openai_vision_provider.py  # (Phase 10/ADR-005/006) hardened vision provider
│   │   │   ├── schemas/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── admin.py                  # (Phase 11.5) failed-jobs / retry / stats read models
│   │   │   │   ├── audit.py
│   │   │   │   ├── documents.py
│   │   │   │   ├── documents_list.py
│   │   │   │   ├── documents_summary.py
│   │   │   │   ├── export.py
│   │   │   │   ├── extraction.py
│   │   │   │   ├── jobs.py                   # (Phase 11) last_attempt_at/scheduled_for computed fields
│   │   │   │   ├── review.py                 # (Phase 10) display_value computed field
│   │   │   │   ├── user.py                   # (Phase 11.5) MeOut: identity, roles, derived capabilities
│   │   │   │   ├── users.py                  # (Phase 12) user-management request/response models
│   │   │   │   └── workspace.py
│   │   │   ├── services/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── admin.py                  # (Phase 11.5) failed jobs, retry, active-users/storage queries
│   │   │   │   ├── approval.py
│   │   │   │   ├── audit.py
│   │   │   │   ├── documents.py              # (Phase 11) confirm_upload commits before returning
│   │   │   │   ├── documents_list.py         # (Phase 11.5) scope param (all/own/approved)
│   │   │   │   ├── export.py
│   │   │   │   ├── file_validation.py
│   │   │   │   ├── jobs.py
│   │   │   │   ├── review.py
│   │   │   │   ├── usage.py
│   │   │   │   ├── users.py                  # (Phase 12) roster list/create/update/deactivate + per-user activity
│   │   │   │   └── workspace.py              # (Phase 11.5) scope-aware summary/queue + document_scope_filters
│   │   │   ├── storage/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── base.py
│   │   │   │   ├── factory.py
│   │   │   │   ├── minio_provider.py          # (Phase 10) S3-compatible client for Local Docker Mode
│   │   │   │   └── supabase_provider.py
│   │   │   ├── workers/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── job_processor.py
│   │   │   │   ├── persistence.py            # (Phase 10) mojibake sanitization + typed column routing
│   │   │   │   ├── retry.py
│   │   │   │   └── runner.py
│   │   │   ├── __init__.py
│   │   │   ├── config.py             # (Phase 11) ALLOWED_ORIGINS_REGEX, DATABASE_URL_SESSION, is_demo_mode
│   │   │   ├── errors.py
│   │   │   ├── logging_config.py
│   │   │   ├── main.py
│   │   │   └── middleware.py
│   │   ├── tests/
│   │   │   ├── __init__.py
│   │   │   ├── conftest.py
│   │   │   ├── fakes.py
│   │   │   ├── test_admin_endpoints.py        # (Phase 11.5) failed jobs, retry, stats endpoints
│   │   │   ├── test_approval_logic.py
│   │   │   ├── test_audit_trail.py
│   │   │   ├── test_auth.py
│   │   │   ├── test_auth_capabilities.py      # (Phase 11.5) /auth/me capabilities + capability gates
│   │   │   ├── test_confidence.py
│   │   │   ├── test_config_validation.py
│   │   │   ├── test_documents_list.py
│   │   │   ├── test_documents_upload.py
│   │   │   ├── test_domain_capabilities.py    # (Phase 11.5) ROLE_CAPABILITIES logic + scope resolution
│   │   │   ├── test_error_format.py
│   │   │   ├── test_export.py
│   │   │   ├── test_field_display_value.py
│   │   │   ├── test_file_validation.py
│   │   │   ├── test_health.py
│   │   │   ├── test_job_creation.py
│   │   │   ├── test_jobs_schema.py
│   │   │   ├── test_light_parser.py
│   │   │   ├── test_mock_provider.py
│   │   │   ├── test_mojibake_sanitization.py
│   │   │   ├── test_persistence.py
│   │   │   ├── test_retry_error_envelope.py
│   │   │   ├── test_retry_policy.py
│   │   │   ├── test_review_fields.py
│   │   │   ├── test_review_surface.py
│   │   │   ├── test_role_scoped_queries.py    # (Phase 11.5) scope=all/own/approved service filtering
│   │   │   ├── test_schema.py
│   │   │   ├── test_seed.py
│   │   │   ├── test_usage_limits.py
│   │   │   ├── test_users_endpoints.py        # (Phase 12) /users CRUD + activity endpoints
│   │   │   ├── test_vision_provider.py
│   │   │   ├── test_worker.py
│   │   │   ├── test_worker_concurrency.py
│   │   │   ├── test_workspace_surfaces.py
│   │   │   └── vulture_whitelist.py   # vulture whitelist: pytest fixtures injected by name
│   │   ├── alembic.ini
│   │   └── pyproject.toml
│   └── web/
│       ├── app/
│       │   ├── (app)/
│       │   │   ├── audit/page.tsx            # guarded by requireCapability('audit:read')
│       │   │   ├── dashboard/page.tsx        # passes capabilities/roles into DashboardView
│       │   │   ├── documents/
│       │   │   │   ├── [id]/
│       │   │   │   │   ├── error.tsx
│       │   │   │   │   ├── loading.tsx
│       │   │   │   │   └── page.tsx
│       │   │   │   └── page.tsx
│       │   │   ├── exports/page.tsx          # guarded by requireCapability('exports:create')
│       │   │   ├── review/page.tsx           # guarded by requireCapability('documents:view_queue')
│       │   │   ├── upload/page.tsx           # guarded by requireCapability('documents:upload')
│       │   │   ├── users/page.tsx            # (Phase 12) Users roster surface — guarded by users:manage
│       │   │   └── layout.tsx                # (Phase 9B) auth guard + AppShell
│       │   ├── (auth)/
│       │   │   ├── auth/callback/route.ts
│       │   │   └── login/page.tsx            # (Phase 11) includes PrivacyWarning
│       │   ├── (marketing)/
│       │   │   ├── setup/
│       │   │   │   └── page.tsx              # Local Docker setup guide (mirrors docs/LOCAL_SETUP.md)
│       │   │   ├── layout.tsx                # shell-free marketing wrapper (no auth guard)
│       │   │   └── page.tsx                  # landing page — owns "/" (signed-in users sort to /dashboard)
│       │   ├── globals.css                   # (Phase 11.5) motion tokens + theme
│       │   └── layout.tsx
│       ├── components/
│       │   ├── audit/
│       │   │   ├── __tests__/
│       │   │   │   └── audit-timeline.test.tsx
│       │   │   ├── audit-event.tsx
│       │   │   ├── audit-timeline.tsx
│       │   │   └── audit-trail-view.tsx
│       │   ├── auth/
│       │   │   ├── __tests__/
│       │   │   │   └── login.test.tsx
│       │   │   └── login-form.tsx
│       │   ├── dashboard/
│       │   │   ├── __tests__/
│       │   │   │   ├── dashboard-view.test.tsx
│       │   │   │   └── empty-state.test.tsx
│       │   │   ├── dashboard-view.tsx        # (Phase 11.5) role-driven composition
│       │   │   ├── default-table.tsx         # (Phase 11.5) generic table for dashboard lists
│       │   │   ├── empty-state.tsx           # (Phase 11.5) reusable empty state
│       │   │   ├── failed-jobs-panel.tsx     # (Phase 11.5) admin failed-jobs triage panel (moved from components/admin)
│       │   │   └── kpi.tsx                   # (Phase 11.5) HeroKPI and SecondaryKPI
│       │   ├── documents/
│       │   │   ├── __tests__/
│       │   │   │   ├── document-detail-view.test.tsx
│       │   │   │   └── documents-table.test.tsx
│       │   │   ├── document-detail-view.tsx
│       │   │   ├── document-row.tsx
│       │   │   ├── documents-table.tsx
│       │   │   └── documents-view.tsx
│       │   ├── export/
│       │   │   ├── __tests__/
│       │   │   │   └── export-panel.test.tsx
│       │   │   ├── export-panel.tsx
│       │   │   ├── export-row.tsx
│       │   │   └── exports-register-view.tsx
│       │   ├── jobs/
│       │   │   ├── __tests__/
│       │   │   │   └── job-status-tab.test.tsx
│       │   │   └── job-status-tab.tsx
│       │   ├── layout/
│       │   │   ├── tests/
│       │   │   │   ├── demo-mode-banner.test.tsx
│       │   │   │   └── sidebar.test.tsx
│       │   │   ├── app-shell.tsx
│       │   │   ├── demo-mode-banner.tsx
│       │   │   ├── nav-items.ts              # capability-shaped nav (11.5); Settings removed (ADR-008, Phase 12.6)
│       │   │   ├── privacy-warning.tsx
│       │   │   ├── sidebar.tsx               # filters items via can(userRoles, requiredCapability)
│       │   │   └── topbar.tsx
│       │   ├── marketing/
│       │   │   ├── __tests__/
│       │   │   │   └── fade-reveal.test.tsx
│       │   │   ├── demo-credentials.tsx      # public demo role cards with per-field copy
│       │   │   ├── fade-reveal.tsx           # IntersectionObserver reveal, zero-dependency
│       │   │   ├── feature-grid.tsx
│       │   │   ├── hero.tsx
│       │   │   └── setup-steps.tsx
│       │   ├── pdf/
│       │   │   ├── pdf-toolbar.tsx
│       │   │   └── pdf-viewer.tsx
│       │   ├── providers.tsx
│       │   ├── review/
│       │   │   ├── __tests__/
│       │   │   │   ├── correct-field-form.test.tsx
│       │   │   │   └── field-row.test.tsx
│       │   │   ├── correct-field-form.tsx
│       │   │   ├── document-actions.tsx
│       │   │   ├── field-list.tsx            # owns accept/correct/reject/revert mutations (Phase 11.7)
│       │   │   ├── field-row.tsx             # button states derived from (field_status, document_status)
│       │   │   └── review-queue-view.tsx
│       │   ├── ui/
│       │   │   ├── __tests__/
│       │   │   │   └── code-block.test.tsx
│       │   │   ├── badge.tsx
│       │   │   ├── button.tsx
│       │   │   ├── card.tsx
│       │   │   ├── code-block.tsx            # copyable code block (marketing/setup)
│       │   │   ├── copy-button.tsx           # clipboard copy with honest feedback
│       │   │   ├── dropdown-menu.tsx
│       │   │   ├── input.tsx
│       │   │   ├── label.tsx
│       │   │   └── table.tsx
│       │   ├── upload/
│       │   │   ├── __tests__/
│       │   │   │   └── dropzone.test.tsx
│       │   │   ├── dropzone.tsx
│       │   │   └── upload-view.tsx
│       │   └── users/
│       │       ├── __tests__/
│       │       │   └── users-view.test.tsx
│       │       ├── invite-user-modal.tsx
│       │       ├── modal-shell.tsx
│       │       ├── users-table.tsx
│       │       └── users-view.tsx
│       ├── lib/
│       │   ├── __tests__/
│       │   │   ├── guards.test.ts            # tests for requireCapability logic
│       │   │   ├── permissions.test.ts       # tests for can() helper
│       │   │   └── workspace.test.ts         # tests for workspace config resolution
│       │   ├── api.ts                        # typed API client — every server call lives here
│       │   ├── auth-client.ts
│       │   ├── auth.ts                       # (Phase 11.5) fetchCurrentUserCapabilities() added
│       │   ├── env.ts
│       │   ├── fonts.ts
│       │   ├── guards.ts                     # (Phase 11.5) requireCapability() server-side guard helper
│       │   ├── permissions.ts                # (Phase 11.5) can() helper + ROLE_CAPABILITIES mirror
│       │   ├── queries.ts                    # TanStack Query hooks — admin (11.5) + field revert (11.7) added
│       │   ├── supabase-browser.ts
│       │   ├── supabase-server.ts
│       │   ├── utils.ts
│       │   └── workspace.ts                  # (Phase 11.5) workspace configs per role (headline, metrics, actions)
│       ├── public/                           # static assets — .gitkeep keeps the dir in git
│       │   └── .gitkeep
│       ├── .prettierignore
│       ├── .prettierrc
│       ├── components.json                   # shadcn/ui configuration
│       ├── eslint.config.mjs
│       ├── knip.json                         # knip config — documented keeps inline
│       ├── next-env.d.ts
│       ├── next.config.ts
│       ├── package-lock.json
│       ├── package.json                      # devDeps incl. @playwright/test + @vitest/coverage-v8
│       ├── playwright.config.ts              # Playwright E2E config (tests/e2e; app tsconfig excludes it)
│       ├── postcss.config.mjs
│       ├── proxy.ts                          # (Phase 11) middleware.ts renamed per Next.js convention
│       ├── test-results/
│       │   └── .last-run.json                # Playwright run state (tracked in f48a228 — see obs #11)
│       ├── tsconfig.json
│       ├── tests/
│       ├── tests/
│       │   └── e2e/                          # Playwright E2E (Phase 12.2) — app tsconfig excludes this dir; config lives at apps/web root
│       │       ├── global-setup.ts           # writes fixtures/invoice.pdf (no binary committed)
│       │       ├── auth.admin.setup.ts       # UI login → .auth/admin.json
│       │       ├── auth.viewer.setup.ts      # UI login → .auth/viewer.json
│       │       ├── recruiter-flow.admin.spec.ts  # 8-test recruiter journey
│       │       ├── scope.viewer.spec.ts      # 3-test viewer scope walls
│       │       └── tsconfig.json             # specs' own strict tsconfig
│       ├── vitest.config.ts                  # coverage thresholds = ratchet floor (35/60/40/35)
│       └── vitest.setup.ts                   # Testing Library DOM matchers + cleanup
├── docker/
│   ├── Dockerfile.api
│   ├── Dockerfile.web
│   ├── Dockerfile.worker
│   ├── docker-compose.yml            # (Phase 10/11) full local stack: Postgres, SeaweedFS, API, worker, web
│   ├── init-bucket.sh                # (Phase 10) creates the SeaweedFS/MinIO bucket on boot
│   ├── seaweedfs-s3.json
│   └── .gitkeep
├── docs/
│   ├── adr/
│   │   ├── ADR-001-public-demo-uses-mock-mode.md
│   │   ├── ADR-002-local-docker-uses-real-vision-llm.md
│   │   ├── ADR-003-use-pypdf-instead-of-pymupdf.md
│   │   ├── ADR-004-postgres-queue-instead-of-redis.md
│   │   ├── ADR-005-openai-compatible-provider-negotiation.md
│   │   └── ADR-006-vision-output-quality-and-observability.md
│   ├── architecture.md
│   ├── demo-mode-explanation.md
│   ├── local-docker-mode-explanation.md
│   ├── LOCAL_SETUP.md                # Local Docker setup guide (mirrors /setup page)
│   ├── api.md                        # API reference: endpoints, gates, error codes, contracts
│   ├── security.md                   # security model, secrets hygiene, residual risks
│   ├── deployment.md                 # topology, env matrix, migrations, rollback
│   ├── runbook.md                    # SRE playbooks: Signal → Diagnose → Fix → Verify
│   ├── phase-plan.md                 # Phase 12 in progress — demo video pending
│   └── product-contract.md
├── scripts/
│   ├── create_auth_users.py          # idempotent Supabase demo-auth user creator (stdlib only)
│   ├── init_project.ps1
│   ├── init_project.sh
│   ├── reset_demo.py                 # (Phase 11)
│   ├── seed_demo.py                  # (Phase 11)
│   ├── verify_export_roundtrip.py
│   └── verify_upload_roundtrip.py
├── .editorconfig
├── .env.example                      # (Phase 11) full environment template
├── .gitignore
├── LICENSE
├── Makefile
├── README.md                         # UPDATED (Phase 11)
├── RepoTree.md                       # this file
└── render.yaml                       # Render deployment blueprint (API + worker free-tier services)
```
