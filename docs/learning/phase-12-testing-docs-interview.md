# Phase 12 — Testing, Docs, Interview Pack (Learning Note)

> Obsidian note · 2026-12-18 · Phase 12.1–12.5 · tag `pre-phase12` →
> commits `bdba8ea` (12.1 coverage ratchets + component tests),
> `b07dc4c` (12.2 Playwright E2E + 12.3 CI e2e job + 12.4 operational
> docs — the four docs rode along in this commit), 12.5 (README pass,
> interview script, this note). Result: 336 pytest (+coverage gate 90%),
> 117 vitest (+thresholds 35/60/40/35), 14 Playwright E2E green twice
> consecutively, 6 CI jobs, four truth-cited operational docs.

## Program Flow Trace Pack

### Trace A — the E2E recruiter flow (entry → export)

```
make e2e
 └─ compose up --build (EXTRACTION_MODE=mock forced onto api/worker)
 └─ curl-wait /api/v1/healthz/ready  (migrations ran on api boot)
 └─ python scripts/create_auth_users.py      (idempotent Supabase ensure)
 └─ docker run …reset_demo.py                (truncate 13 tables + reseed
                                              2 approved samples; storage
                                              purge currently skipped —
                                              registered wrinkle)
 └─ playwright test
      ├─ setup-admin  : UI login → storageState → .auth/admin.json
      ├─ setup-viewer : UI login → storageState → .auth/viewer.json
      ├─ admin project (8 tests):
      │    landing (anonymous ctx — storageState explicitly cleared!)
      │    → login form → dashboard KPI → register lists sample-invoice
      │    → detail: confidence badges + PDF pane + audit tab
      │    → upload fixture → status poll crosses processing→needs_review
      │      → 11.7 sweep invalidates fields/document/audit/exports
      │      → fields appear WITHOUT reload (proves the sweep live)
      │    → correct Vendor Name (fill value! required blocks empty)
      │      → badge flips corrected + "machine:" provenance line
      │    → /audit register shows "field — corrected" (+ reason)
      │    → Export JSON → completed badge count grows
      └─ viewer project (3 tests): no Upload nav · approved-only register
           · direct /upload redirected to /dashboard by requireCapability
```

### Trace B — the CI pipeline (push → green)

```
git push development
 └─ ci.yml (6 jobs in parallel, no continue-on-error anywhere):
      secrets-scan    : blocks any committed .env
      backend-lint    : ruff check + ruff format --check
      backend-typecheck: mypy app (strict)
      backend-test    : postgres:16 service → alembic → pytest
                        --cov=app --cov-report=xml --cov-fail-under=90
                        → coverage.xml uploaded (if: always())
      web-quality     : tsc → eslint → vitest --coverage (thresholds
                        35/60/40/35) → next build (placeholder
                        NEXT_PUBLIC_* — no secrets needed to build)
                        → coverage/ uploaded
      e2e (needs backend-test + web-quality):
        compose up --build (mock; Supabase from repo secrets)
        → curl-wait api + web → ensure auth users (stdlib script)
        → reset via api image + mounted repo → npm ci → chromium
        → playwright run → report + traces uploaded (if: always())
```

## Deep-dive concepts (7-part anatomy: Definition · Why · Mechanism · Example here · Tooling · Failure mode · Rule of thumb)

### 1. The test pyramid — and why E2E is *few*

1. **Definition.** Many fast unit/component tests at the base, a thin
   layer of integration in the middle, and a deliberately small set of
   end-to-end journeys at the top.
2. **Why.** Cost grows and precision falls as you climb: E2E tests are
   slow, environment-hungry, and flake-prone; units are milliseconds and
   pinpoint failures. The pyramid keeps total feedback fast while still
   proving the whole system walks.
3. **Mechanism.** Unit tests own branches and contracts (one behavior per
   test, AAA). Integration tests own seams (API + DB). E2E owns *user
   journeys* only — here, exactly the path a recruiter walks.
4. **Example here.** 336 pytest + 117 vitest own the logic (including the
   `fieldButtonStates` matrix and the 11.7 invalidation contract — both
   testable without a browser). 14 Playwright tests own the journey:
   land → login → upload → fields live → correct → audit → export.
5. **Tooling.** pytest/vitest for the base; Playwright with
   `storageState` project dependencies so journeys never re-login.
6. **Failure mode.** Inverting the pyramid: "test it in E2E" makes the
   suite slow and red-for-the-wrong-reason. This phase hit the inverse
   trap — asserting E2E what the unit layer already proved (the
   `field.corrected` timeline string, which the API filters out by
   design).
7. **Rule of thumb.** Write the E2E list FIRST (the journeys a user
   cares about), then push every other behavior down the pyramid to the
   cheapest layer that can prove it.

### 2. Playwright `storageState` auth reuse

1. **Definition.** Sign in once in a *setup project*, save the
   authenticated session (`storageState`), and let dependent projects
   start every test already logged in.
2. **Why.** UI login is the slowest, most fragile step in any E2E
   suite; repeating it per test multiplies flake and runtime.
3. **Mechanism.** Projects declare `testMatch` on the setup files and
   `dependencies: [setup]`; the setup test saves
   `page.context().storageState({ path })`, and dependent projects load
   it via `use: { storageState }`. Cookies + localStorage travel with
   the file (`.auth/` — gitignored).
4. **Example here.** `auth.admin.setup.ts` / `auth.viewer.setup.ts`
   sign in as two roles; `admin`/`viewer` projects pin their own state
   files — so a viewer-role test and an admin-role test can run in one
   suite with two different identities and zero duplicate logins.
5. **Tooling.** `@playwright/test` config `projects` + `dependencies`;
   `.auth/` in `.gitignore` (sessions are secrets-adjacent artifacts).
6. **Failure mode.** Assuming `browser.newContext()` is anonymous: in
   current Playwright it *inherits the project's storageState*. The
   landing-page test proved it — the "anonymous" visitor landed on the
   dashboard with 1 cookie. The documented opt-out is an explicit empty
   state: `newContext({ storageState: { cookies: [], origins: [] } })`.
7. **Rule of thumb.** One setup project per role; anonymous tests must
   *clear* storageState explicitly, never assume a fresh browser is
   fresh.

### 3. Coverage ratchet vs coverage target

1. **Definition.** A ratchet locks in *today's measured floor* as a CI
   gate that only moves up by deliberate commit; a target demands an
   aspirational number regardless of today's reality.
2. **Why.** Targets block honest work (untestable glue code fails the
   build) or invite dishonest tests (assert-nothing tests to hit the
   number). A ratchet guarantees one thing only: coverage never goes
   *down*.
3. **Mechanism.** Backend: `pytest --cov=app --cov-report=xml
   --cov-fail-under=90` (non-zero exit when below; the report flag must
   accompany the fail-under flag — pytest-cov gotcha #641). Frontend:
   `coverage.thresholds {35/60/40/35}` in vitest.config with
   `@vitest/coverage-v8`. Floors = measured reality rounded DOWN to the
   nearest 5.
4. **Example here.** Backend measured 90.24% → gate 90. Frontend
   measured 37.41/61.08/44.97/37.41 → gates 35/60/40/35. The 24 new
   12.1 tests immediately lifted real coverage to
   40.29/66.99/47.66/40.29 — the ratchet held the new ground the same
   day it was gained.
5. **Tooling.** pytest-cov 7.x; `@vitest/coverage-v8` 2.1.x
   (`coverage.thresholds`); both exit non-zero on failure — CI just
   checks the exit code.
6. **Failure mode.** Setting the gate to a target (e.g. 80% over a
   37% reality) turns CI permanently red and trains the team to ignore
   it — the gate dies. The other failure: raising the floor without
   first improving coverage, blocking every PR.
7. **Rule of thumb.** Measure, round down, commit the floor, and let
   every coverage-improving PR carry the floor bump with it.

### 4. The runbook as an operational contract

1. **Definition.** A runbook entry is a promise: given this Signal, a
   responder who has never seen the system can Diagnose, Fix, and
   Verify — with commands that actually run.
2. **Why.** Incidents are won by the responder's next command, not by
   architecture knowledge. An entry without a Verify step is a note, not
   a contract — "finished" must mean "a stranger resolved a staged
   incident with it" (the 3 a.m. game-day test).
3. **Mechanism.** Fixed shape per playbook — Signal (what alerts),
   Diagnose (read-only commands that localize the fault), Fix (the
   change), Verify (the proof it worked) — one playbook per failure
   mode, each citing the file that implements the behavior.
4. **Example here.** Nine playbooks in `docs/runbook.md`: worker not
   claiming, jobs stuck `retry_scheduled`, 5xx spike, login 401 loop
   (JWT drift / inactive user), storage 404, Supabase pause, Render
   cold start, migration failure (pooler truth), demo reset.
5. **Tooling.** Plain markdown + the real commands (`docker compose
   exec db psql…`, `curl /healthz/ready`, reset script), kept honest by
   the same rule as tests: if the command does not run, the entry is
   not done.
6. **Failure mode.** Runbooks rot into architecture essays. The
   counters: every entry states CURRENT TRUTH (registered bugs are
   documented as such, e.g. the alembic pooler wiring and the reset
   purge skip) and cites the file — so the doc fails visibly when the
   file changes.
7. **Rule of thumb.** Write the playbook for the responder at 3 a.m. —
   copy-paste commands, expected outputs, and one Verify line per Fix.

## Interview questions (STAR)

1. **"Tell me about a time your test caught a real bug."** (S) Phase 11.7
   made an open review tab auto-refresh when extraction lands. (T) Prove
   it end-to-end without a manual reload. (A) A component test pinned
   the invalidation sweep (four query keys, exactly once, no sweep on
   mount), and a Playwright test uploaded a PDF against the live stack
   and waited for fields to appear unprompted. (R) Both pass in CI on
   every push — the sweep cannot silently regress.
2. **"Tell me about a time the process overruled you."** (S) I adjudicated
   a Playwright failure as flake: the 'corrected' badge assertion passed
   while the provenance line never appeared. (T) Charter says no flake —
   prove it. (A) The trace showed the Save click produced NO network
   call, and the DB showed the first field had an empty machine value —
   the browser's `required` constraint had silently blocked the submit,
   and my `'corrected'` substring had matched the form's "Corrected
   value" label. (R) The test now fills a real replacement value and
   matches the badge exactly — and the suite went green twice in a row,
   which is the actual definition of not-flaky.
3. **"Tell me about a time you deleted code that wasn't dead."** (S) The
   Phase 12.7 dead-code program flagged `lib/fonts.ts` as an unused
   file. (T) Every removal needed proof of zero references — including
   convention references. (A) A string sweep found `globals.css`
   consuming the CSS variables that file defines — an import-invisible
   contract. (R) Kept with a register entry; the *real* finding was that
   the layout never imported the file, a font bug fixed separately.
4. **"How do you keep docs from rotting?"** (S) Four operational docs had
   to describe current behavior, including known bugs. (T) Every claim
   needed a file citation. (A) While writing the runbook I verified each
   command against the live stack — and found the demo reset's storage
   purge silently skipped (a renamed factory function). (R) The docs
   state that as current truth with the log line to expect, and the two
   registered bugs (alembic pooler wiring, per-document timeline scoping)
   are documented as bugs — not silently worked around.
5. **"Why is your E2E suite only 14 tests?"** (S) The pyramid policy says
   E2E proves journeys, not logic. (T) Cover the recruiter path and the
   security walls. (A) Eight admin-journey tests + three viewer-scope
   tests; everything else — RBAC matrices, state machines, invalidation
   — lives in 453 unit/component tests that run in seconds. (R) The
   whole E2E suite finishes in ~45 seconds against a pristine reset and
   has been green twice consecutively.

## Glossary

- **storageState** — Playwright's serialized cookies+storage for a
  context; saved once after login, loaded by dependent projects.
- **AAA** — Arrange, Act, Assert: the three movements of every good test.
- **Fixture (pytest)** — setup provided to tests *by parameter name*;
  invisible to import-graph tools (the vulture false-positive class).
- **Ratchet** — a gate set to today's measured floor that only moves up
  by deliberate commit.
- **Fail-under** — coverage below the floor fails the run (exit ≠ 0).
- **Retain-on-failure** — record traces/videos for every test, keep only
  failed runs' artifacts.
- **Diátaxis** — docs framework: tutorials / how-to / reference /
  explanation. This phase's docs: runbook + setup = how-to, api.md =
  reference, security.md = explanation.
- **Golden signals** — latency, traffic, errors, saturation (Google SRE);
  the "Signal" column of every runbook playbook.

## Understanding checklist

- [ ] I can name the three test layers and what each alone can prove.
- [ ] I can write a Playwright auth-setup project from memory.
- [ ] I know why `browser.newContext()` needed an explicit empty storageState.
- [ ] I can explain the ratchet to a PM in one sentence.
- [ ] I know which audit rows appear on the per-document timeline — and why.
- [ ] I can run the full local gate stack and interpret each exit code.

## Session log

| Step | Result |
|---|---|
| Floor | `pre-phase12` tagged; 336 pytest (90.24% under pytest-cov), 117 vitest, tsc/eslint/ruff/mypy/build clean |
| 12.1 | 24 component tests; pytest-cov + @vitest/coverage-v8 gates; CI web-quality job + artifacts; CONTRIBUTING ratchet paragraph — `bdba8ea` |
| 12.2 | Playwright scaffold + 14 E2E tests; 4 spec bugs found and fixed via traces/DB (empty-value submit, substring false positive, storageState inheritance, reset-truthful export baseline); green ×2 on pristine resets |
| 12.3 | ci.yml e2e job (compose mock stack, secrets, wait loops, stdlib ensure, image-based reset, chromium, always() artifacts) — YAML validated, 6 jobs |
| 12.4 | docs/api.md, security.md, deployment.md, runbook.md — truth-cited; registered bugs stated as current truth |
| 12.5 | README 30-second block + CI badge + Testing & CI + docs index + video slot; interview script; this note |
| Handoff | Human: add 4 Supabase repo secrets, open the PR, record the video into `<!-- VIDEO_LINK -->` |
