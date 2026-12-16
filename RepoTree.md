## REPO TREE STRUCTURE

```text
docextract-ai/
├── .github/
│   ├── workflows/
│   │   ├── ci.yml                    # 4-job parallel gate: secrets scan, ruff, mypy, pytest (postgres:16 service)
│   │   ├── deploy.yml                # NEW (Phase 11) Build verification (API smoke test + Web build with placeholder envs) + Render keep-alive cron (every 5 min)
│   │   └── .gitkeep
│   ├── COMMIT_CONVENTION.md
│   ├── CONTRIBUTING.md
│   └── PULL_REQUEST_TEMPLATE.md
├── apps/
│   ├── api/
│   │   ├── alembic/
│   │   │   ├── versions/
│   │   │   │   └── 0001_initial_schema.py   # Single migration — full schema incl. extraction_jobs queue + review/audit/export tables + organization_settings
│   │   │   ├── env.py                  # UPDATED (Phase 11) reads DATABASE_URL_SESSION for migrations if present (Supabase session pooler)
│   │   │   └── script.py.mako
│   │   ├── app/
│   │   │   ├── api/
│   │   │   │   └── v1/
│   │   │   │       ├── endpoints/
│   │   │   │       │   ├── __init__.py
│   │   │   │       │   ├── admin.py          # NEW (Phase 11.5) GET /jobs/failed, POST /jobs/{id}/retry, GET /stats/active-users, GET /stats/storage — gated by jobs:retry / audit:read capabilities
│   │   │   │       │   ├── auth.py           # UPDATED (Phase 11.5) GET /auth/me returns MeOut with computed 'capabilities' field
│   │   │   │       │   ├── audit.py          # UPDATED (Phase 11.5) GET /logs and GET /documents/{id}/logs now gated by audit:read capability (Admin only)
│   │   │   │       │   ├── documents.py      # UPDATED (Phase 11.5) GET /, GET /summary, GET /{id}, GET /{id}/download now scope-aware (all/own/approved) via resolve_document_scope
│   │   │   │       │   ├── export.py         # (Phase 8/9D) create/list/download exports
│   │   │   │       │   ├── extraction.py     # (Phase 7) GET /documents/{id}/extraction-status
│   │   │   │       │   ├── health.py         # UPDATED (Phase 11) /healthz/ready endpoint for Render/K8s probes
│   │   │   │       │   └── review.py         # UPDATED (Phase 11.5) GET /queue now gated by documents:view_queue capability (Admin/Reviewer)
│   │   │   │       ├── __init__.py
│   │   │   │       └── router.py             # UPDATED (Phase 11.5) mounts /admin router
│   │   │   ├── auth/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── dependencies.py           # UPDATED (Phase 11.5) added require_capabilities(), get_user_capabilities(), resolve_document_scope()
│   │   │   │   └── jwt_validator.py          # (Phase 9C.1) Hybrid HS256/ES256 validator
│   │   │   ├── db/
│   │   │   │   ├── models/
│   │   │   │   │   ├── __init__.py
│   │   │   │   │   ├── core.py               # Organization, Role, User, UserRole, Setting
│   │   │   │   │   ├── documents.py          # Document (incl. uploaded_by FK), DocumentPage
│   │   │   │   │   ├── extraction.py         # ExtractionJob, ExtractedField, ExtractedTable
│   │   │   │   │   └── governance.py         # AuditLog, ReviewAction, Export
│   │   │   │   ├── __init__.py
│   │   │   │   ├── base.py
│   │   │   ├── seed.py                 # (Phase 3/11) Idempotent demo seeder; TRUNCATE_ORDER for reset
│   │   │   │   └── session.py
│   │   │   ├── domain/
│   │   │   │   ├── __init__.py
│   │   │   │   └── enums.py                  # UPDATED (Phase 11.5) added ROLE_CAPABILITIES map, DocumentScope/QueueScope literals, capabilities_for_roles(), scope_for_capabilities()
│   │   │   ├── extraction/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── base.py
│   │   │   │   ├── confidence.py
│   │   │   │   ├── factory.py
│   │   │   │   ├── light_parser_provider.py
│   │   │   │   ├── mock_provider.py
│   │   │   │   └── openai_vision_provider.py # (Phase 10/ADR-005/006) Hardened vision provider
│   │   │   ├── schemas/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── admin.py                  # NEW (Phase 11.5) FailedJobOut, FailedJobsOut, RetryJobOut, ActiveUsersOut, StorageUsedOut
│   │   │   │   ├── audit.py
│   │   │   │   ├── documents.py
│   │   │   │   ├── documents_list.py
│   │   │   │   ├── documents_summary.py
│   │   │   │   ├── export.py
│   │   │   │   ├── extraction.py
│   │   │   │   ├── jobs.py                   # UPDATED (Phase 11) last_attempt_at/scheduled_for computed fields
│   │   │   │   ├── review.py                 # UPDATED (Phase 10) display_value computed field
│   │   │   │   ├── user.py                   # NEW (Phase 11.5) MeOut with computed capabilities list
│   │   │   │   └── workspace.py
│   │   │   ├── services/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── admin.py                  # NEW (Phase 11.5) list_failed_jobs, retry_failed_job, count_active_users, total_storage_used
│   │   │   │   ├── approval.py
│   │   │   │   ├── audit.py
│   │   │   │   ├── documents.py              # UPDATED (Phase 11) confirm_upload commits transaction before returning (fixes race condition)
│   │   │   │   ├── documents_list.py         # UPDATED (Phase 11.5) list_documents accepts scope param (all/own/approved)
│   │   │   │   ├── export.py
│   │   │   │   ├── file_validation.py
│   │   │   │   ├── jobs.py
│   │   │   │   ├── review.py
│   │   │   │   ├── usage.py
│   │   │   │   └── workspace.py              # UPDATED (Phase 11.5) documents_summary/list_review_queue accept scope param; added document_scope_filters helper
│   │   │   ├── storage/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── base.py
│   │   │   │   ├── factory.py
│   │   │   │   ├── minio_provider.py         # (Phase 10) Split-brain client for SeaweedFS (internal s3:8333 / public localhost:9000)
│   │   │   │   └── supabase_provider.py
│   │   │   ├── workers/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── job_processor.py
│   │   │   │   ├── persistence.py            # (Phase 10) Mojibake sanitization + typed routing
│   │   │   │   ├── retry.py
│   │   │   │   └── runner.py
│   │   │   ├── __init__.py
│   │   │   ├── config.py                     # UPDATED (Phase 11) ALLOWED_ORIGINS_REGEX, DATABASE_URL_SESSION, is_demo_mode property
│   │   │   ├── errors.py
│   │   │   ├── logging_config.py
│   │   │   ├── main.py
│   │   │   └── middleware.py
│   │   ├── tests/
│   │   │   ├── __init__.py
│   │   │   ├── conftest.py
│   │   │   ├── fakes.py
│   │   │   ├── test_admin_endpoints.py       # NEW (Phase 11.5) Tests for failed jobs, retry, stats endpoints
│   │   │   ├── test_approval_logic.py
│   │   │   ├── test_audit_trail.py
│   │   │   ├── test_auth.py
│   │   │   ├── test_auth_capabilities.py     # NEW (Phase 11.5) Tests for /auth/me capabilities computation
│   │   │   ├── test_confidence.py
│   │   │   ├── test_documents_list.py
│   │   │   ├── test_documents_upload.py
│   │   │   ├── test_domain_capabilities.py   # NEW (Phase 11.5) Tests for ROLE_CAPABILITIES logic and scope resolution
│   │   │   ├── test_error_format.py
│   │   │   ├── test_export.py
│   │   │   ├── test_field_display_value.py
│   │   │   ├── test_file_validation.py
│   │   │   ├── test_health.py
│   │   │   ├── test_job_creation.py
│   │   │   ├── test_light_parser.py
│   │   │   ├── test_mock_provider.py
│   │   │   ├── test_mojibake_sanitization.py
│   │   │   ├── test_retry_policy.py
│   │   │   ├── test_review_fields.py
│   │   │   ├── test_review_surface.py
│   │   │   ├── test_role_scoped_queries.py     # NEW (Phase 11.5) Tests for scope=all/own/approved filtering in services
│   │   │   ├── test_schema.py
│   │   │   ├── test_seed.py
│   │   │   ├── test_usage_limits.py
│   │   │   ├── test_vision_provider.py
│   │   │   ├── test_worker.py
│   │   │   ├── test_worker_concurrency.py
│   │   │   └── test_workspace_surfaces.py
│   │   ├── alembic.ini
│   │   └── pyproject.toml
│   └── web/
│       ├── app/
│       │   ├── (app)/
│       │   │   ├── audit/page.tsx            # UPDATED (Phase 11.5) guarded by requireCapability('audit:read')
│       │   │   ├── dashboard/page.tsx        # UPDATED (Phase 11.5) passes userRoles to DashboardView for config-driven composition
│       │   │   ├── documents/
│       │   │   │   ├── [id]/...
│       │   │   │   └── page.tsx
│       │   │   ├── exports/page.tsx          # UPDATED (Phase 11.5) guarded by requireCapability('exports:create')
│       │   │   ├── review/page.tsx           # UPDATED (Phase 11.5) guarded by requireCapability('documents:view_queue')
│       │   │   ├── settings/page.tsx         # NEW (Phase 11.5) Stub/Redirect for coming soon (guarded by users:manage)
│       │   │   ├── upload/page.tsx           # UPDATED (Phase 11.5) guarded by requireCapability('documents:upload')
│       │   │   ├── users/page.tsx            # NEW (Phase 11.5) Stub/Redirect for coming soon (guarded by users:manage)
│       │   │   └── layout.tsx                # (Phase 9B) Auth guard + AppShell
│       │   ├── (auth)/
│       │   │   ├── auth/callback/route.ts
│       │   │   └── login/page.tsx            # UPDATED (Phase 11) includes PrivacyWarning
│       │   ├── globals.css                   # UPDATED (Phase 11.5) added motion tokens (--ease-standard, --duration-micro, etc.)
│       │   ├── layout.tsx
│       │   └── page.tsx
│       ├── components/
│       │   ├── admin/                        # NEW (Phase 11.5)
│       │   │   └── failed-jobs-panel.tsx     # Admin dashboard panel for triaging failed jobs
│       │   ├── audit/...
│       │   ├── auth/...
│       │   ├── dashboard/                    # UPDATED (Phase 11.5)
│       │   │   ├── __tests__/...
│       │   │   ├── dashboard-view.tsx        # REWRITTEN (Phase 11.5) Config-driven composition based on role (Admin/Reviewer/Uploader/Viewer)
│       │   │   ├── default-table.tsx         # NEW (Phase 11.5) Generic table for dashboard lists
│       │   │   ├── empty-state.tsx           # NEW (Phase 11.5) Reusable empty state component
│       │   │   └── kpi.tsx                   # NEW (Phase 11.5) HeroKPI and SecondaryKPI components
│       │   ├── documents/...
│       │   ├── export/...
│       │   ├── jobs/...
│       │   ├── layout/
│       │   │   ├── __tests__/...
│       │   │   ├── app-shell.tsx
│       │   │   ├── demo-mode-banner.tsx
│       │   │   ├── nav-items.ts            # UPDATED (Phase 11.5) added requiredCapability field and Administration group (Users/Settings)
│       │   │   ├── privacy-warning.tsx
│       │   │   ├── sidebar.tsx               # UPDATED (Phase 11.5) filters items based on can(userRoles, item.requiredCapability)
│       │   │   └── topbar.tsx
│       │   ├── pdf/...
│       │   ├── providers.tsx
│       │   ├── review/...
│       │   ├── ui/...
│       │   └── upload/...
│       ├── lib/
│       │   ├── __tests__/                    # NEW (Phase 11.5)
│       │   │   ├── guards.test.ts            # Tests for requireCapability logic
│       │   │   ├── permissions.test.ts       # Tests for can() helper
│       │   │   └── workspace.test.ts         # Tests for workspace config resolution
│       │   ├── api.ts                        # UPDATED (Phase 11.5) added admin endpoints (getFailedJobs, retryJob, getActiveUsersStat, getStorageUsedStat)
│       │   ├── auth-client.ts
│       │   ├── auth.ts                       # UPDATED (Phase 11.5) added fetchCurrentUserCapabilities()
│       │   ├── env.ts
│       │   ├── fonts.ts
│       │   ├── guards.ts                     # NEW (Phase 11.5) requireCapability() server-side guard helper
│       │   ├── permissions.ts                # NEW (Phase 11.5) can() helper and ROLE_CAPABILITIES mirror
│       │   ├── queries.ts                    # UPDATED (Phase 11.5) added useFailedJobs, useRetryJob, useActiveUsersStat, useStorageUsedStat hooks
│       │   ├── supabase-browser.ts
│       │   ├── supabase-server.ts
│       │   ├── utils.ts
│       │   └── workspace.ts                  # NEW (Phase 11.5) Workspace configurations per role (headline, metrics, actions)
│       ├── public/
│       ├── proxy.ts                          # RENAMED (Phase 11) from middleware.ts to proxy.ts (Next.js 16 convention)
│       ├── next.config.ts
│       ├── package.json
│       ├── package-lock.json
│       ├── postcss.config.mjs
│       ├── tsconfig.json
│       ├── vitest-setup/index.ts
│       └── vitest.config.ts
├── docker/
│   ├── Dockerfile.api
│   ├── Dockerfile.web
│   ├── Dockerfile.worker
│   ├── docker-compose.yml              # (Phase 10/11) SeaweedFS stack; API healthcheck added in Phase 11
│   ├── seaweedfs-s3.json
│   └── .env                            # (Gitignored)
├── docs/
│   ├── adr/
│   │   ├── ADR-001...
│   │   ├── ADR-005...
│   │   ├── ADR-006...
│   │   └── ADR-007-public-deployment-architecture.md  # NEW (Phase 11)
│   ├── architecture.md
│   ├── demo-mode-explanation.md
│   ├── local-docker-mode-explanation.md
│   ├── phase-plan.md                   # UPDATED (Phase 11.5)
│   └── product-contract.md
├── scripts/
│   ├── init_project.ps1
│   ├── init_project.sh
│   ├── reset_demo.py                   # (Phase 11)
│   ├── seed_demo.py                    # (Phase 11)
│   ├── verify_export_roundtrip.py
│   └── verify_upload_roundtrip.py
├── .editorconfig
├── .env.example                        # UPDATED (Phase 11)
├── .gitignore
├── LICENSE
├── Makefile
└── README.md                           # UPDATED (Phase 11)
```