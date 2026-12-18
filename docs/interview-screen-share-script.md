# Interview Screen-Share Script — DocExtract AI

> **Doc type:** Operating guide for live demos and the recorded video.
> Companion: the recorded video replaces the `<!-- VIDEO_LINK -->` slot in
> the README once hosted. Last verified: 2026-12-18.

## The 2-minute beat sheet

| Time | Screen | Action | Narration |
|------|--------|--------|-----------|
| 0:00 | Landing page (`/`) | Scroll the hero slowly, then the feature grid | "This is DocExtract AI — it turns messy business PDFs into reviewed, exportable data. The design principle everywhere is: the machine proposes, a human decides." |
| 0:20 | Login (`/login`) | Sign in as `admin@demo.docextract.ai` / `DemoAdmin123!` | "Four roles, capability-gated server-side. The demo runs in mock mode — deterministic extraction, zero AI cost (ADR-001)." |
| 0:40 | Dashboard | Point at the KPI band, then the failed-jobs panel | "The dashboard composes per role — this admin view leads with pipeline failures because that is the admin's job." |
| 0:50 | Upload (`/upload`) | Drop `fixtures/invoice.pdf` | "Two-step upload: a signed storage URL, then a verified confirm — the API checks the bytes landed before promising anything." |
| 1:00 | Document detail | Open the Job tab while it runs, then Fields | "A PostgreSQL queue with FOR UPDATE SKIP LOCKED — no Redis. The page polls the status, and when it crosses into review the fields refresh themselves — no manual reload." |
| 1:10 | Fields tab | Point at the confidence badges (red one below threshold) | "Every field carries a confidence score; low-confidence fields route to review. This one is the reviewer's actual work." |
| 1:20 | Correct form | Click Correct on the vendor row, change the value, add a reason, Save | "Correction keeps the machine value as provenance — 'machine: …' right under the human's value. The reason lands in the audit trail verbatim." |
| 1:35 | Approval + Export | Approve, then Export tab → Export JSON | "Approval is blocked until required fields resolve — the backend enforces it, the UI previews it. Exports carry accepted and corrected fields only, labeled with the extraction mode." |
| 1:50 | Audit (`/audit`) | Open the org-wide audit trail | "Append-only: who did what, when, from where. This is the difference between a spreadsheet and a system of record." |
| 2:00 | Close | Brief flash of CI or `make test` | "336 backend tests, 117 frontend, a 90% coverage ratchet, and a Playwright flow that runs this exact demo in CI on every push." |

## Pre-flight checklist (10 minutes before)

- [ ] Docker stack up in **mock mode**: `EXTRACTION_MODE=mock docker compose -f docker/docker-compose.yml up -d --build` (vision mode is for the deep-dive only — see the fallback plan).
- [ ] Pristine demo world: `python scripts/reset_demo.py` with the compose env (see `docs/runbook.md` §9).
- [ ] Auth users ensured: `python scripts/create_auth_users.py` (idempotent).
- [ ] `curl http://localhost:8000/api/v1/healthz/ready` → `{"status":"ok","checks":{"database":"ok"}}`.
- [ ] Browser cache cleared for `localhost:3000`; signed out; window 1280×800+.
- [ ] Recorder ready (OBS or Win+G), mic level checked, notifications off.
- [ ] `fixtures/invoice.pdf` exists (any `make e2e` run generates it; or any real invoice ≤10 MB).

## Fallback plan

If the live demo site is cold or Groq/OpenAI throttles (OTPM) during a
vision-mode deep-dive: switch the stack to mock mode
(`EXTRACTION_MODE=mock docker compose -f docker/docker-compose.yml up -d
api worker`) and narrate why — "the provider seam is one environment
variable; the demo stays deterministic and free (ADR-001)." That recovery
is itself the demonstration of ADR-001's extraction-provider abstraction.

## 10-minute CTO cut (outline)

1. **(0:00) Architecture walk** — C4 diagrams from `docs/architecture.md`:
   provider seam, Postgres-as-queue (ADR-004), Supabase JWT verification
   (hybrid HS256/ES256 per `app/auth/jwt_validator.py`).
2. **(2:00) Security model** — `docs/security.md`: 401-before-403, 404-not-403
   tenant isolation, capability scopes, verdict gate, append-only audit.
3. **(4:00) The hard bugs** — coverage-gate story from
   `docs/learning/`: transition-driven invalidation (11.7), the audit
   entity-type scoping gap, the pooler wiring bug in
   `docs/deployment.md`.
4. **(6:00) Testing strategy** — pyramid policy, coverage ratchet
   (CONTRIBUTING.md), Playwright storageState reuse, `make e2e` locally ==
   the CI e2e job (same reset, same mock world).
5. **(8:00) Ops** — `docs/runbook.md` playbooks; the free-tier truths;
   what the next phase would harden first.

## Anticipated Q&A

| Question | Answer anchor |
|---|---|
| "Why Postgres as a queue instead of Redis?" | ADR-004 — one fewer moving part; `FOR UPDATE SKIP LOCKED` (`app/workers/runner.py`) |
| "How do you trust LLM output?" | Confidence scoring + review routing (`app/extraction/confidence.py`), tolerant response models (ADR-006) |
| "What stops a viewer from seeing pending data?" | Server-side scope resolution (`resolve_document_scope`) + E2E proof: `tests/e2e/scope.viewer.spec.ts` |
| "How does the page update when extraction finishes?" | Transition-driven invalidation — `components/documents/document-detail-view.tsx::useEffect` and its test suite |
| "Can an LLM outage take the product down?" | Retry vs permanent classification with dead-lettering (`app/workers/retry.py`), `JOB_ACTIVE`/`LLM_TIMEOUT` envelopes (`app/errors.py`) |
| "What is the coverage policy?" | Ratchet, not target — CONTRIBUTING.md; floors are committed facts |
| "How do I run all of this?" | `docs/LOCAL_SETUP.md` — compose up, reset, sign in |
