# ADR-008: Frontend Coverage Scope Is the Unit-Test Layer

- **Status:** Accepted
- **Date:** 2026-12-30
- **Builds on:** Phase 12.1 coverage ratchet (CONTRIBUTING.md, "Coverage ratchet")

## Context

The Phase 12.1 coverage gate set frontend floors at 35/60/40/35 (statements/branches/functions/lines) with no explicit `coverage.include` or `coverage.exclude`. Because Vitest's coverage `all` semantics then counted every non-excluded source file in the denominator, the report grew to include files no unit test can or should execute: build/test configuration (`next.config.ts`, `postcss.config.mjs`, `playwright.config.ts` — the last moved to the app root when the E2E scaffold landed), async Server Components, layouts and route handlers under `app/**` (Vitest cannot render async Server Components — the Next.js testing guide assigns them to E2E), middleware (`proxy.ts`), and the Supabase auth/server modules. Each never-executed file entered the denominator with zero coverage; by 2026-12-30 the report carried 42 such files (42 zero functions, 2,228 zero statements), and the functions metric fell to 38.2% against its 40% floor while statements/branches/lines passed — a pure denominator defect, with one genuine numerator defect beside it (`lib/api.ts` and `lib/queries.ts` carried 66 uncovered functions between them: the data layer's transforms, error mapping, cache keys, and invalidation sweeps had only component-mocked coverage).

## Decision

1. **The frontend coverage denominator is the unit-test layer's surface**: client code under `lib/**` and `components/**`, declared explicitly via `coverage.include`.
2. **Scoped-out files and their owners**, each recorded in `coverage.exclude` with its reason inline:
   - Config files (`next.config.ts`, `postcss.config.mjs`, `playwright.config.ts`, `vitest.config.ts`, `vitest.setup.ts`) — exercised by `next build` and the Playwright run. Vitest's default coverage excludes do not list them (vitest-dev/vitest#6508), so they are excluded by hand.
   - `app/**` pages, layouts, error/loading files and the auth callback route — async server code Vitest cannot render; owned by the Playwright E2E layer (`recruiter-flow.admin.spec.ts` walks landing → login → dashboard → register → detail → upload → correct → audit → export, exercising every one).
   - `proxy.ts` (middleware) — runs on every E2E navigation.
   - `lib/supabase-server.ts`, `lib/auth.ts`, `lib/supabase-browser.ts`, `lib/auth-client.ts` — the server and browser auth paths the E2E login flows drive.
   - `lib/fonts.ts` — build-time (`next/font`), compiled by `next build`.
3. **The numerator is paid, not deferred**: `lib/api.ts` and `lib/queries.ts` gain boundary-and-hook tests (`lib/__tests__/api.test.ts`, `lib/__tests__/queries.test.tsx`) covering the envelope→ApiError mapping, the wire→domain transforms, every api method's path/verb/body contract, every hook's cache key and fetch, and every mutation's invalidation sweep.
4. **Thresholds stay at 35/60/40/35.** The floors do not move in this commit; the corrected denominator plus the new tests clear them with margin (75.46% functions at certification).

## Alternatives considered

- **Whole-app denominator with `coverage.all`** (status quo): measures files no unit test owns; the metric decays as the app grows regardless of test discipline. Rejected — a gate that fails on untestable code trains the team to exclude silently.
- **Merged Playwright + Vitest coverage** (single whole-app number): honest about the E2E layer's ownership but requires a coverage merge pipeline, couples the two runners' gate semantics, and produces a number no single suite can be held to. Deferred until the E2E suite is large enough that its own coverage matters.
- **`coverage.all: false`** (restrict the denominator to files tests import): inflates the percentage by hiding untested code instead of covering it. Rejected outright.
- **Excluding untested client components**: rejected outright — `components/**` stays in scope in full.

## Consequences

- The frontend floor is a **unit-layer** floor: a new server page or config file does not move it, and a new client component does. CONTRIBUTING.md states the scope so the floor cannot be read as whole-app coverage.
- The gate still bites: thresholds apply to the corrected denominator, and the fail-path is verified (raising a threshold above the measurement fails the run).
- When the E2E suite grows, the merged-coverage alternative can be revisited; the exclude entries' inline reasons make that migration mechanical.
