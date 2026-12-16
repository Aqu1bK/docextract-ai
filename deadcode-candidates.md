# Dead-Code Candidates — Phase 12.7 Program

Discovery date: 2026-12-16 · Base: tag `pre-deadcode-12.7` (clean tree, branch `development`)
Tools: `ruff check --select F401,F841` · `vulture 2.16 --min-confidence 80` (supplementary 60 on `app/` only) · `knip` (apps/web/knip.json) · `depcheck` · `rg` string/convention sweeps.

Legend — verdicts: `DELETE` (proven zero refs) · `DE-EXPORT` (symbol used internally; drop `export` keyword only) · `ASK` (touches dependencies / env-config contract / error envelope → human confirmation required per charter) · `KEEP` (false positive) · `KEEP-REG` (keep + register reason/bug in docs/dead-code-register.md).

## A. Python — production code

| # | path | symbol / block | tool | confidence | verdict | evidence |
|---|------|----------------|------|-----------|---------|----------|
| 1 | app/workers/retry.py:140–147 | unreachable block after `return` in `classify_error` | vulture | 100% | DELETE (C1) | code after terminal return; legacy duplicate of live fallthrough |
| 2 | app/errors.py:220–226 | `JobNotFoundException` | vulture 60 + rg | class def only | ASK (C3) | zero raises/imports; error code `JOB_NOT_FOUND` absent client-side; touches error envelope → confirm |
| 3 | app/auth/jwt_validator.py:70 | `SUPPORTED_ALGORITHMS` | vulture 60 + rg | def only | DELETE (C3) | zero refs (validator branches on `HS256_ALGORITHM`/`ASYMMETRIC_ALGORITHMS` directly) |
| 4 | app/schemas/extraction.py:24 | `SOURCES` tuple | vulture 60 + rg | def only | DELETE (C3) | zero refs incl. tests |
| 5 | app/config.py:177–179 | `is_production` property | vulture 60 + rg | def only | ASK (C3) | zero callers; `ENVIRONMENT` field stays (logging/health/tests read it) |
| 6 | app/config.py:69,192–201 | `DATABASE_URL_SESSION` field + `database_url_migrations` property | vulture 60 + rg | def only | KEEP-REG (BUG) | zero callers — **alembic/env.py reads `DATABASE_URL` directly**, so the documented session-pooler migration path is unwired; fix separately, do not delete the seam |
| 7 | app/extraction/openai_vision_provider.py:135 | `_backfill_provenance_defaults` | vulture 60 + rg | def only | DELETE (C3) | zero call sites |
| 8 | app/extraction/openai_vision_provider.py:167 | `_normalize_rows_to_header_count` | vulture 60 + rg | def only | DELETE (C3) | zero call sites |
| 9 | app/storage/{base,minio_provider,supabase_provider}.py `delete_file` | vulture 60 | — | KEEP | used by `scripts/verify_upload_roundtrip.py:129`, `scripts/verify_export_roundtrip.py:263` (outside vulture scan scope) |
| 10 | app/config.py:151 | `_check_vision_requires_key` | vulture 60 | — | KEEP | `@model_validator(mode="after")` — runs at every Settings instantiation (framework magic) |
| 11 | tests/test_job_creation.py:35 | `Settings.model_construct(**base) if False else Settings(**base)` | vulture | 100% unsatisfiable ternary | DELETE dead branch (C1) | simplify to `Settings(**base)` |
| 12 | tests/test_auth.py:254…295 `fake_jwks_client` ×4; tests/test_schema.py `migrated_db` ×9 | vulture | 100% | KEEP | pytest fixture injection by parameter name (constitution: fixtures named in test signatures) |
| 13 | app/ endpoint handlers, ORM columns, enum members, pydantic `model_config`/fields/computed props (~110 rows at 60%) | vulture 60 | — | KEEP-REG | framework magic: FastAPI decorator registration, SQLAlchemy declarative columns, StrEnum DB/API value totality, pydantic serialization |
| 14 | app/domain/enums.py `ARCHIVED`, `CANCELLED`, `MISSING`, `CSV` | vulture 60 | — | KEEP-REG | enum totality: `CANCELLED` written by tests/test_worker.py, `missing` in field-row STATUS_VARIANT; DB values must not be pruned by linter |
| 15 | scripts/seed_demo.py:42 | commented-out `from app.storage.factory import get_storage_provider` + “✅ This is the real name” note | rg commented-code sweep | — | DELETE line (C1) | leftover debug commentary; live import directly below |

## B. Web — files (knip)

| # | path | tool | verdict | evidence |
|---|------|------|---------|----------|
| 16 | components/ui/progress.tsx | knip unused file | DELETE (C2) | zero importers (knip + `rg "ui/progress"` across app/components/lib) |
| 17 | components/ui/separator.tsx | knip unused file | DELETE (C2) | zero importers |
| 18 | lib/fonts.ts | knip unused file | KEEP-REG (BUG) | **convention-referenced**: defines `--font-inter` / `--font-jetbrains-mono` consumed by `globals.css` `@theme inline`. Real bug: `app/layout.tsx` loads Inter/JetBrains Mono but attaches different variable names and never imports fonts.ts, so the theme vars are undefined and loaded fonts never apply. Fix separately. |
| 19 | apps/web/vitest (empty tracked file) | rg + manual | DELETE (C2) | zero refs; inert; case-insensitive FS shadow risk |

## C. Web — dependencies (knip + depcheck) — all C4, human confirmation required

| # | dependency | verdict | evidence |
|---|------------|---------|----------|
| 20 | @radix-ui/react-progress | ASK: remove | only consumer is file #16 (itself unused) |
| 21 | @radix-ui/react-separator | ASK: remove | only consumer is file #17 (itself unused) |
| 22 | @radix-ui/react-dropdown-menu | ASK: remove | `ui/dropdown-menu.tsx` is a custom implementation (docstring + zero package imports); file is imported but never touches the package |
| 23 | @radix-ui/react-label | ASK: remove | `ui/label.tsx` is native `<label>` (docstring + zero package imports) |
| 24 | pdfjs-dist (root listing) | ASK: KEEP recommended | zero direct imports; `react-pdf` declares `pdfjs-dist` in its **own** dependencies (bundled). Root entry is an explicit version pin; removal is safe only with lockfile regen + build gate |
| 25 | @eslint/eslintrc | ASK: remove | zero source refs; `eslint.config.mjs` uses flat-config `eslint/config`; `eslint-config-next` does **not** depend on it |
| 26 | tailwindcss, @tailwindcss/postcss | KEEP | string-referenced in `postcss.config.mjs`; `globals.css` `@import 'tailwindcss'` (depcheck FP) |
| 27 | react-hook-form | KEEP | `correct-field-form.tsx` `useForm` (seed hypothesis refuted) |
| 28 | zod | KEEP | `lib/env.ts` schema parsing (seed hypothesis refuted) |
| 29 | @radix-ui/react-slot | KEEP | `button.tsx` imports `Slot` |

## D. Web — unused exports (knip) — C3

| # | path | export | verdict | evidence |
|---|------|--------|---------|----------|
| 30 | components/pdf/pdf-viewer.tsx:105 | `BASE_PAGE_WIDTH` | DE-EXPORT | used internally (:49) |
| 31 | components/review/document-actions.tsx:41 | `computeBlockers` | DE-EXPORT | used internally (:68) |
| 32 | components/review/field-row.tsx:107 | `fieldButtonStates` | DE-EXPORT | used internally (:156); update docstring's testing-seam claim |
| 33 | components/ui/badge.tsx:47 | `badgeVariants` | DE-EXPORT | internal only |
| 34 | components/ui/card.tsx:93 | `CardAction` | DELETE (upgraded from DE-EXPORT) | zero internal composition use — eslint no-unused-vars after de-export proved the function fully dead |
| 35 | components/ui/dropdown-menu.tsx:210 | `dropdownMenuItemVariants` | DE-EXPORT | internal only |
| 36 | components/ui/table.tsx:107 | `TableFooter` | DELETE (upgraded from DE-EXPORT) | zero internal use — eslint-confirmed fully dead |
| 37 | components/ui/button.tsx:47 | `ButtonProps` | DE-EXPORT | internal only |
| 38 | lib/api.ts:22 | `ApiErrorEnvelope` | DE-EXPORT | internal only (:372) |
| 39 | lib/auth.ts:28 | `BackendMe` | DE-EXPORT | internal only |
| 40 | lib/workspace.ts:30,54,63,73 | `MetricKey`, `PrimaryActionSpec`, `TableSpec`, `PanelKind` | DE-EXPORT ×4 | internal only |
| 41 | lib/api.ts:93 | `DocumentStatus` type | DE-EXPORT (corrected from DELETE — gate caught internal use at :98/:133) | internal only |
| 42 | lib/env.ts:106 | `Env` type | DELETE | zero refs |
| 43 | lib/auth-client.ts:88 | `getUser` | DELETE | zero importers (`supabase.auth.getUser()` method calls are unrelated) |
| 44 | components/dashboard/kpi.tsx:22 | `formatBytes` | DELETE local + import canonical | used internally, but duplicates `document-row.tsx` `formatBytes` (which upload-view + detail-view already import) — dedupe to the canonical export |
| 45 | lib/supabase-server.ts:53 | `createSupabaseServerClient` alias | KEEP | NOT dead: `lib/auth.ts` imports it; `getSupabaseServerClient` used by callback route — both names alive (knip “duplicate export” is style, register note) |

## E. Web — CSS (C5)

| # | token | verdict | evidence |
|---|-------|---------|----------|
| 46 | `--ease-standard`, `--duration-micro`, `--duration-state`, `--radius-sm`, `--radius-md` | KEEP-REG | zero utility usage today, but they are a documented design-system contract (globals.css motion/radius sections) — tokens are spec, not dead code |
| 47 | `@keyframes fade-rise` / `--animate-fade-rise` | KEEP | 6 usage sites |

## F. Config / env / docs (C6/C7) — human confirmation required

| # | item | verdict | evidence |
|---|------|---------|----------|
| 48 | .env.example legacy block: `OPENAI_MODEL`, `VISION_MAX_PAGES`, `LLM_TIMEOUT_SECONDS`, `LLM_MAX_OUTPUT_TOKENS` | ASK: remove keys + lockstep docs | zero code readers (`config.py` reads `OPENAI_VISION_MODEL`, `MAX_VISION_PAGES`, `OPENAI_TIMEOUT_SECONDS`); docs still document the dead keys — README:281 even lists `VISION_MAX_PAGES` as a key env var (factually wrong) |
| 49 | render.yaml `ENVIRONMENT=production` | KEEP | read by logging_config, /health, tests |
| 50 | render.yaml comment + docs referencing “ADR-007” | C7 note | `docs/adr/` ends at ADR-006; dangling reference (comment-only fix or register) |
| 51 | globals.css comments describing lib/fonts.ts wiring | KEEP-REG | describe intended wiring; bug registered under #18 |
| 52 | apps/web/knip.json | tooling commit | drop `eslint-config-next` from `ignoreDependencies` (knip hint: plugin covers it) |
