# Dead-Code Register — Phase 12.7

Every symbol the program found and deliberately KEPT, with the reason. A row
here is not waste: it is the record that the question was asked and answered.
Companion artifact: `deadcode-candidates.md` (row numbers referenced below).

## Constitution keeps (framework magic / convention references)

| Candidates row | What | Why it stays |
|---|---|---|
| #12 | `fake_jwks_client` (test_auth.py ×4), `migrated_db` (test_schema.py ×9) | pytest injects fixtures by parameter name — vulture cannot see the binding; removing them breaks the fixtures' setup. Do-not-touch constitution: fixtures named in test signatures. |
| #13 | FastAPI route handlers, SQLAlchemy ORM columns, pydantic `model_config`/fields/computed properties (~110 vulture rows) | Framework magic: routes register via decorators, ORM columns exist for the database schema, pydantic fields exist for serialization. Vulture's import graph cannot see any of these references. |
| #14 | `DocumentStatus.ARCHIVED`, `JobStatus.CANCELLED`, `FieldReviewStatus.MISSING`, `ExportFormat.CSV` | Enum totality: members map to persisted DB values / API strings / client-side status-variant keys (`missing` in field-row STATUS_VARIANT; `CANCELLED` written by tests/test_worker.py). Pruning an enum by linter output corrupts the data contract. |
| #10 | `Settings._check_vision_requires_key` | `@model_validator(mode="after")` — runs on every Settings instantiation. Deleting it silently removes a fail-fast guard. |
| #9 | `StorageProvider.delete_file` (base + minio + supabase) | Used by `scripts/verify_upload_roundtrip.py` and `scripts/verify_export_roundtrip.py`, outside vulture's scan scope. Also part of the provider interface contract (ADR Phase 5). |

## Deliberate seams kept (with cause for suspicion noted)

| Candidates row | What | Why it stays |
|---|---|---|
| #6 | `DATABASE_URL_SESSION` field + `database_url_migrations` property | The property has zero callers — but that is a **wiring bug, not dead code**: `alembic/env.py` reads `DATABASE_URL` directly, so migrations run over the transaction pooler URL where DDL can break, despite .env.example, render.yaml, and config comments all promising session-pooler migration. The correct fix is to wire `env.py` to the property (separate bug-fix change, not this program). |
| #18 | `lib/fonts.ts` | knip flagged it "unused file" — false positive: it defines the `--font-inter` / `--font-jetbrains-mono` CSS custom properties that `globals.css`'s `@theme inline` block consumes. **Registered bug**: `app/layout.tsx` loads Inter/JetBrains Mono from `next/font/google` but attaches different variable names (`--font-sans`/`--font-mono`) and never imports fonts.ts, so the theme's font vars are undefined and the loaded fonts never apply. Fix = use fonts.ts in layout (separate change). |
| #45 | `createSupabaseServerClient` alias of `getSupabaseServerClient` | knip "duplicate export" — both names have live importers (callback route vs `lib/auth.ts`). Renaming is a style change outside this program; registered for a future naming pass. |
| #46 | Motion/radius tokens `--ease-standard`, `--duration-micro`, `--duration-state`, `--radius-sm`, `--radius-md` | Zero utility usage today, but globals.css documents them as the sanctioned design-system contract ("the only two sanctioned durations", "three sanctioned radius values"). Design tokens are specification, not dead code; they are pruned by design decisions, not linters. |
| #5 | `Settings.is_production` | Zero callers. Kept pending human confirmation (config-adjacent); it is the only reader of the production semantic of `ENVIRONMENT`. |

## Refuted seed hypotheses (evidence recorded)

| Hypothesis | Outcome |
|---|---|
| `react-hook-form` / `zod` npm deps unused | REFUTED — `correct-field-form.tsx` uses `useForm`; `lib/env.ts` uses zod schemas. |
| `pdfjs-dist` unused | PARTIALLY — zero direct imports, but `react-pdf` declares it in its own dependencies; root entry acts as an explicit version pin. Decision deferred to human (C4). |
| `Settings.is_production` dead | CONFIRMED dead (zero refs) — disposition deferred to human (config-adjacent). |
| Empty `apps/web/vitest` file | CONFIRMED inert — deletion approved class (C2), zero references. |
| `.env.example` entries with no reader | CONFIRMED — the four legacy Phase 1 keys have zero code readers and misleading docs; disposition deferred to human (C6). |

## Documentation defects found during sweeps (fix in C7 or separately)

1. `README.md:281` lists `VISION_MAX_PAGES` as a key environment variable — the real key is `MAX_VISION_PAGES`.
2. `docs/demo-mode-explanation.md`, `docs/local-docker-mode-explanation.md`, `docs/product-contract.md`, `docs/adr/ADR-002` document the four legacy keys as the cost-cap mechanism — actual keys differ.
3. `render.yaml` (and prior RepoTree) reference "ADR-007" — no such ADR exists in `docs/adr/` (ends at ADR-006).
4. Alembic session-pooler migration path unwired (see #6) — the most consequential item in this register.
5. Font loading wired but never applied (see #18) — visual bug, fix separately.
