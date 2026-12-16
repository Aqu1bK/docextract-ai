# Phase 12.7 — Dead-Code Elimination Program (Learning Pack)

> Obsidian note. Program: 2026-12-16, tag `pre-deadcode-12.7` → commits
> `5237f75`(artifacts) `ff4e12f`(C1) `762f5ad`(C2) `16b06c4`(C3)
> `bae9008`(C4) `ec3ca9f`(C6) `c2072aa`(C7). Result: 36 files, +186/−987,
> all gates at-or-above floor.
>
> Each concept below follows a 7-part anatomy: Definition · Why it
> matters · Mechanism · Example from this repo · Tooling · Failure mode ·
> Rule of thumb.

---

## Concept 1 — Static vs dynamic dead-code detection, and why neither suffices alone

1. **Definition.** Static detection inspects source (imports, symbols,
   control flow) without running it. Dynamic detection observes execution
   (coverage traces, runtime reachability). Dead code = code that can
   never affect program behavior.
2. **Why it matters.** Dead code rots: it misleads readers, gets
   "maintained" pointlessly, hides bugs behind branches nobody runs, and
   inflates security surface. But *proving* deadness is the hard part —
   every false deletion is a production incident.
3. **Mechanism.** Static tools build a reference graph: ruff (F401/F841)
   flags unused imports/locals syntactically; vulture scores symbol
   references by confidence (60–100%); knip/depcheck resolve module
   graphs for JS exports, files, and package.json entries. Dynamic tools
   (coverage.py, Istanbul/v8) record what actually executed under test.
4. **Example (this repo).** Vulture at 100% confidence found the
   unreachable tail of `classify_error` (retry.py) — statically provable.
   But the *reason* it was dead (a legacy duplicate fallthrough) is
   invisible to coverage, which would happily show the live lines above
   it covered. Conversely, coverage at 90% says nothing about
   `JobNotFoundException` being never raised — only a static reference
   search does.
5. **Tooling.** `ruff check --select F401,F841` · `vulture --min-confidence 80`
   (+ whitelist file for false positives) · `knip` · `depcheck` ·
   `coverage run -m pytest`.
6. **Failure mode.** Trusting one tool. Knip alone would have deleted
   `lib/fonts.ts` (zero TS imports) — but the file defines CSS custom
   properties consumed by `globals.css`, a reference no import graph
   sees. Coverage alone never flags never-called exports.
7. **Rule of thumb.** Static tools *nominate*; string/convention search
   and tests *adjudicate*; coverage *corroborates*. A deletion needs at
   least two independent witnesses.

## Concept 2 — Convention-referenced code: framework magic that defeats import graphs

1. **Definition.** Code "used" by a framework through naming, string
   keys, decorators, or file-system conventions rather than explicit
   imports — invisible to any import-graph analysis.
2. **Why it matters.** Modern stacks are convention-dense. Deleting
   convention-referenced code passes every static check and still breaks
   production, because the reference lives in a contract, not the AST.
3. **Mechanism.** Frameworks bind by: file location (App Router
   `page.tsx`, `error.tsx`, `loading.tsx`), decorator registration
   (FastAPI `@router.get`, pytest fixtures by parameter name, pydantic
   `@model_validator`), string keys (`"@tailwindcss/postcss"` in
   postcss.config.mjs, factory keys, error codes matched client-side),
   name mirrors (backend `ROLE_CAPABILITIES` ↔ frontend
   `permissions.ts`), CSS custom properties, Alembic's immutable
   revision chain.
4. **Example (this repo).** 14 of vulture's test-side hits
   (`fake_jwks_client`, `migrated_db`) were pytest fixtures injected by
   signature — flagged "100% confidence unused," yet deletion breaks the
   tests. `@model_validator _check_vision_requires_key` similarly
   flagged at 60% while running on every Settings load. The four legacy
   env keys were provably dead *only because* we grepped the framework
   boundary too (`config.py` field list), not just app code.
5. **Tooling.** `rg` sweeps across the whole repo (not just app dirs) —
   `apps/ scripts/ docker/ docs/ .github/ render.yaml` — plus a
   pitfall checklist reviewed per candidate (fixtures-by-name, App
   Router conventions, Alembic chain, `models/__init__` re-exports,
   factory string keys, error-code mirrors, capability mirrors,
   enum-value totality).
6. **Failure mode.** The mirror trap: `permissions.ts` mirrors backend
   capability strings, and `globals.css` status tokens mirror the
   backend enum — deleting the "unused" side of a mirror orphans the
   live side silently.
7. **Rule of thumb.** For every candidate ask: "what could reference
   this *without importing it*?" If any answer exists — string search it
   explicitly, or KEEP with a register entry.

## Concept 3 — Removal as a reviewed change program: adjudication gate, atomic commits, regression floor

1. **Definition.** Dead-code removal run as a formal change program:
   discovery produces candidates, an adjudication gate rules each one,
   removal lands as one-commit-per-class, and a captured regression
   floor defines "no worse than before."
2. **Why it matters.** Ad-hoc deletion conflates discovery, decision,
   and proof. A program structure makes deletions reviewable, revertible
   (per-class reverts), and auditable — every removed line traces to a
   numbered verdict.
3. **Mechanism.** Floor first: tag a clean tree, record every gate
   (pytest 336, ruff, mypy, tsc, eslint, vitest 88, build, coverage 90%).
   Then C1→C7 classes, each commit `chore(deadcode): C<n> — …(verdicts
   #x–#y)` followed by the *full* gate. Verdict vocabulary: DELETE /
   DE-EXPORT / ASK (human gate for deps, env, error codes) / KEEP-REG.
4. **Example (this repo).** The gate twice overruled adjudication:
   deleting the `DocumentStatus` type broke `tsc` (used internally at
   :98/:133 — verdict corrected DELETE→DE-EXPORT), and de-exporting
   `CardAction`/`TableFooter` produced `no-unused-vars` warnings proving
   the functions were *fully* dead (DE-EXPORT→DELETE). The process, not
   the reviewer's confidence, caught both.
5. **Tooling.** git tags (`pre-deadcode-12.7`) · conventional commits ·
   `git diff tag..HEAD --stat` reviewed line-by-line · a dead-code
   register (`docs/dead-code-register.md`) holding every KEEP-WITH-REASON
   and refuted hypothesis.
6. **Failure mode.** Gate-after-commit (our C2 slipped when a shell
   `cd` failed and `&&` short-circuited past the web gate). It was
   caught and disclosed — the discipline is: a commit without its gate
   is not done, it is *open*.
7. **Rule of thumb.** Never delete from discovery output directly. The
   noun of this work is the *verdict*, not the candidate.

---

## Program Flow Trace Pack (discovery → adjudication → commit → gate)

```
[0] PRE-WORK      tool-flag R&D (vulture/knip/depcheck/ruff/coverage)
                  + read 9 configs + floor gates + tag pre-deadcode-12.7
        ↓
[1] DISCOVER      ruff F401/F841 (0) · vulture ≥80 (15 rows; +60-conf
                  supplementary on app/) · knip (files/deps/exports/types)
                  · depcheck (corroboration) · rg TODO + commented-code
                  → deadcode-candidates.md (52 numbered rows)
        ↓
[2] ADJUDICATE    per row: rg string sweep across repo (incl. docs,
                  compose, render.yaml, .github) + pitfall checklist
                  → DELETE / DE-EXPORT / ASK / KEEP-REG
                  → docs/dead-code-register.md  ⛔ STOP for human on ASK
        ↓
[3] REMOVE        one commit per class, each = full gate
                  C1 statements · C2 files · C3 exports/types · C4 deps
                  (ask) · C5 css (none kept-dead) · C6 env (ask) · C7 docs
        ↓
[4] VERIFY        knip/vulture clean modulo whitelist · floor-vs-final
                  table · docker smoke · diff stat reviewed line-by-line
```

Edge cases this run actually hit: knip FP via CSS contract (fonts.ts);
knip "duplicate export" that was two live names (supabase-server);
deps flagged by depcheck but string-referenced (tailwindcss in
postcss.config.mjs); peer-bundled deps (pdfjs-dist inside react-pdf);
gate-identified verdict upgrades (DocumentStatus, CardAction,
TableFooter); two registered *bugs* found while hunting dead code
(alembic session-pooler path unwired; fonts loaded but never applied).

## Interview questions (STAR)

1. **"Tell me about a time you deleted code that wasn't dead."**
   (S) Knip flagged `lib/fonts.ts` as an unused file in our Next.js app.
   (T) I had to rule on 52 candidates with proof, not intuition. (A)
   Before deleting I ran a string sweep and found `globals.css`'s
   `@theme inline` consumes the `--font-inter`/`--font-jetbrains-mono`
   variables the file defines — an import-invisible contract. (R) Kept
   the file, registered the false positive, and surfaced the *real* bug:
   `layout.tsx` never imports fonts.ts, so fonts load but never apply.
2. **"Tell me about a time your own decision was wrong and the process
   caught it."** (S) I adjudicated the `DocumentStatus` type in
   `lib/api.ts` as deletable because no file imported it. (T) The C3
   gate must pass before commit. (A) `tsc` failed: two interfaces in the
   same file used the type. (R) Corrected to de-export, recorded the
   verdict correction in the candidates table — the gate, not my
   confidence, is the proof standard.
3. **"How do you remove code safely in a team?"** (S) Our monorepo had
   ~987 dead lines across 36 files after 12 phases of feature churn.
   (T) Remove without regressing any of 8 gates. (A) Regression floor
   tagged first; one commit per class so any class reverts atomically;
   ASK-verdicts (dependencies, env keys, error classes) stopped for
   human sign-off; every KEEP registered with a reason. (R) Seven
   commits, gates matched-or-exceeded (336 tests, 88 vitest, 90%
   coverage), net −801 lines, zero unexplained deletions.
4. **"What do you do when two tools disagree?"** depcheck called
   `tailwindcss` unused; a string sweep showed `postcss.config.mjs`
   loads it by key and `globals.css` imports it — depcheck lost, register
   recorded why. Tool disagreement is a signal to widen the search, not
   to vote.

## Understanding checklist

- [ ] I can name the four verdicts and what each requires before action.
- [ ] I can list three framework-magic reference kinds that defeat import graphs.
- [ ] I know why the floor is captured *before* the first deletion.
- [ ] I can explain why `min-confidence 100` vulture still has false positives (fixtures).
- [ ] I know what a whitelist file is and why it needs ruff per-file-ignores.
- [ ] I can trace one candidate from discovery row to commit message.

## Session log

| Step | Result |
|---|---|
| Floor | 336 pytest · ruff/mypy/tsc/eslint 0 · 88 vitest · build ok · coverage 90% · tag `pre-deadcode-12.7` |
| Discovery | 52 candidates (ruff 0, vulture 15@80 + ~110@60 supplementary, knip 25, depcheck corroboration, rg sweeps) |
| Adjudication | 24 DELETE/DE-EXPORT · 10 ASK · 18 KEEP/KEEP-REG · 2 registered bugs |
| Removal | C1 ff4e12f · C2 762f5ad · C3 16b06c4 · C4 bae9008 · C6 ec3ca9f · C7 c2072aa (+ artifacts 5237f75) |
| Final | 336 pytest · 88 vitest · all linters/typechecks/build 0 · coverage 90% (2315 stmts) · knip clean modulo register · diff reviewed · −801 net lines |
