# ADR-006: Vision Output Quality and Observability

- **Status:** Accepted — amended 2026-12-06 by Amendment A1 (post-deployment regression)
- **Date:** 2026-12-06
- **Phase:** 10 (Local Docker Real Vision Mode) — post-completion hardening
- **Builds on:** ADR-005 (OpenAI-compatible provider capability negotiation)

## Context

Real Vision LLM extraction (Phase 10, post-ADR-005) exposed six output
quality gaps and one dashboard gap that a reviewer — or a CTO demoing the
pipeline — hits on the first real scanned invoice:

1. **Free-tier models ignore optional-sounding prompt instructions.**
   `confidence`, `page_number`, and `evidence_span` were *mentioned* in
   the system prompt, so models omitted them, and every field silently
   fell back to the schema default 0.85 — the review-routing threshold
   then had nothing real to route on. Values were sometimes whole
   paragraphs dumped into a single field.
2. **Mixed types fail strict validation.** Weak providers return
   numbers as JSON numbers (`1086`, not `"1086"`); one wrong-typed cell
   failed the whole document.
3. **Downgraded strategies wrap JSON in markdown fences.** Under
   `json_object` or the plain strategy (ADR-005), responses frequently
   arrive as `` ```json ... ``` `` — chrome that `model_validate_json`
   rejects, burning a retry for a formatting artifact.
4. **Typed DB columns starved.** The schema has `value_date` and
   `value_number`, but vision values arrive as strings ("₹1086",
   "01/06/2026") and all landed in `value_text`.
5. **Failures were opaque.** A validation failure logged only the
   attempt number; the dead-letter `error_message` was the generic
   "The extraction provider encountered an error." Nobody — operator,
   reviewer, or dashboard — could see *which* field failed or *why*.
6. **The dashboard looked stuck.** A 3–5 minute vision attempt renders
   as "attempts 1 / 3" with no timestamps: indistinguishable from a
   hung job (the "10-minute retry" problem).

Research verified against the installed stack (Pydantic 2.14.4, OpenAI
SDK 3.65.0, Python 3.12): `ValidationError.errors()` accepts
`include_input=False` / `include_context=False` (defaults **do** leak
the offending input — NFR-017 forbids that); `model_validator(mode=
"after")` reports nested errors with a precise `loc`
(e.g. `("tables", 0)`) and `type` `value_error`; and `Decimal` will
happily construct `NaN`/`Infinity`, so numeric parsing needs a strict
shape guard rather than a bare `Decimal(...)`.

## Decision

1. **Demand, don't hope (prompt).** The system prompt states five
   MANDATORY output rules: per-field `confidence` (never one score for
   all fields), `page_number`, `evidence_span`, single atomic values
   (never paragraphs), and one cell per table column header. The
   embedded JSON Schema skeleton stays (ADR-005).
2. **Tolerate at the boundary, coerce at the mapping.**
   `VisionFieldResponse.value_text` accepts `str | float | int | None`;
   `VisionTableResponse.rows` accepts mixed cells including `None`.
   `VisionTableResponse` carries a `@model_validator(mode="after")`
   that rejects any row whose length differs from `headers` — malformed
   tables die at the trust boundary instead of corrupting `rows_json`.
   `_map_to_result` coerces everything to wire strings (`None` cells
   become `""` — an unread cell a reviewer fills in); typed routing is
   the persistence seam's single job, unchanged.
3. **Strip fences before parsing.** `_strip_markdown_fences` removes an
   optional leading ` ``` ` / ` ```json ` fence and an optional trailing
   fence (each side independently — a stray single fence is handled) and
   is a no-op on fence-free content. `_validated_payload` applies it
   immediately before `model_validate_json`.
4. **Typed routing at the persistence seam (stdlib only).**
   `_column_value`'s existing runtime-type branches are untouched; a
   new string branch parses before routing: date-shaped strings
   (ISO, day-first slash/dash, "1 Jun 2026") → `value_date` as
   `datetime.date`; currency-prefixed and plain numeric strings
   (including thousands separators) → `value_number` as `Decimal`;
   boolean words ("PAID", "true") and everything else stay
   `value_text` (never coerced to bool). A failed parse falls through
   to `value_text`. Dates are parsed day-first (DD/MM/YYYY) — the
   deployment's invoices are ₹-denominated and that is the locale's
   convention. The numeric guard is a strict regex: `Decimal` alone
   would accept "NaN"/"Infinity".
5. **Observe without leaking.** Validation failures log a structured
   `vision_schema_validation_failed` warning carrying each error's
   `loc`/`type`/`msg` — extracted with `errors(include_input=False,
   include_context=False)`, so document content never reaches logs,
   metadata, or the job row (NFR-017). Successful results stamp
   `response_format_used` (the ADR-005 strategy that won: "json_schema"
   / "json_object" / "none") and, only when a retry was needed,
   `schema_retry_count` + `last_validation_errors` into result
   metadata — absent keys mean a clean first-attempt run.
   `_request_with_capability_fallback` now returns `(content,
   strategy_name)` — instrumentation only; the ladder algorithm is
   unchanged from ADR-005.
6. **A structured error envelope for dead letters.** An exhausted
   schema retry raises `ExtractionProviderException` with
   `reason`/`attempts` (existing) plus `validation_error_count`,
   `sample_error_loc`, `sample_error_type`, `sample_error_msg`.
   `handle_failure` serializes provider-exception `details` as JSON
   into the Text `error_message` column (job and document rows — the
   same story on both surfaces); the reason string stays
   "vision_schema_invalid", which the Phase 7 classifier already
   treats as permanent.
7. **The dashboard shows the queue is alive.**
   `ExtractionJobOut` exposes `last_attempt_at` (alias of the row's
   `started_at`) and `scheduled_for` (alias of `scheduled_at`) —
   aliases, not new columns, so existing consumers keep the row-name
   fields. The job status tab renders "Attempt N of 3 failed at
   HH:MM:SS UTC — retrying at HH:MM:SS UTC" for `retry_scheduled`,
   "Attempt N of 3 started at HH:MM:SS UTC" for `running`, a live
   "Time elapsed since last attempt: Xm Ys" ticker while a job is
   running or scheduled, and pretty-prints the failure envelope when
   `error_message` parses as JSON. The 3-second polling with
   terminal-state stop is untouched.

## Alternatives considered

- **`python-dateutil` for date parsing.** Rejected: dependency lock
  (stdlib only). An explicit four-format list is deterministic,
  testable, and documents the locale decision instead of guessing.
- **Coerce to final types inside the vision models.** Rejected: the
  wire contract is strings; typed routing already lives at the
  persistence seam, and moving it would split one job across two
  boundaries.
- **Drop malformed table rows silently.** Rejected: a silently dropped
  row is lost data a reviewer never sees; rejecting the table costs
  one temperature-0 retry and, if it persists, a precise failure.
- **`NaN`/`Infinity` via bare `Decimal`.** Rejected: both parse
  successfully and would land in `value_number`; the strict shape
  regex keeps them as text.
- **A JSONB `error_details` column.** Rejected: no migrations in
  scope; serializing details into the existing Text column keeps the
  envelope on every surface that already renders `error_message`.
- **Websocket/SSE for liveness.** Rejected: out of scope; the 3-second
  poll plus a client-side elapsed ticker is enough signal.

## Consequences

**Positive**

- Free-tier providers produce review-routable fields (real confidence,
  page provenance, evidence) instead of uniform 0.85 defaults.
- One wrong-typed value or cell no longer fails a document; genuinely
  malformed tables fail precisely, with the table index in `loc`.
- Fence-wrapped responses parse on the first call instead of burning
  the retry.
- Monetary and date values land in `value_number`/`value_date`, where
  they are filterable and computable.
- A failed vision job answers "which field, why, how many errors" —
  in logs, in the job row, and on the dashboard — without leaking
  document content.
- A multi-minute attempt visibly ticks instead of looking stuck.

**Negative / accepted costs**

- Day-first date parsing misreads US-style MM/DD/YYYY dates written by
  a model that ignores the prompt's locale; the alternative
  (locale-guessing) is worse. Accepted for this deployment.
- The strict numeric regex rejects Indian lakh-grouping ("1,25,000")
  and ISO-8601 partials; those stay in `value_text`. Accepted:
  extending the pattern is a one-line change with tests to pin it.
- `error_message` now holds JSON for provider failures — plain-message
  consumers must tolerate the JSON shape (the dashboard does; the
  fallback rendering handles plain text).
- The embedded schema in the prompt grows slightly with the tolerant
  unions (anyOf string/number/integer/null); negligible against page
  images.
- The tab renders from a local structural view of the job object
  (`LatestJobView`); when `apps/web/lib/api.ts`'s job type gains the
  two alias fields, the bridging cast can be removed.

## Amendment A1 — Post-deployment regression fix (2026-12-06)

**Status: Accepted — reverses parts of Decisions 1, 2, and 5.**

ADR-006 shipped, then a real extraction on the sample invoice
(Groq `qwen3.8-27b`, json_object strategy) **regressed against the
pre-ADR-006 baseline**: 21 → 19 fields, 1 table (3 rows) → 0 tables,
provenance still all defaults/nulls. Four root causes, four reversals:

1. **Row rejection caused table self-censorship.** The strict
   row-length validator rejected a merged-cell artifact (a 7-cell row
   against 5 headers); on the temperature-0 retry the model dropped
   the *entire table* rather than risk failing again. **Reversed:**
   `VisionTableResponse` now *normalizes* rows to the header count —
   short rows padded with `None`, long rows truncated — and logs every
   normalization (`vision_table_rows_normalized` with
   `padded_row_count`/`truncated_row_count`). Prompt rule 5 (one cell
   per header) is removed: the normalizer owns row shape now. This
   matches production table-extraction practice, where merged cells
   routinely surface as ragged or duplicated rows that are repaired
   rather than rejected.
2. **The "atomic value" rule dropped multi-word values.** The model
   read "Gaur City 2, Ghaziabaad, UP" (an address) and "INVOICE" (a
   document type) as "multi-part" and dropped both. **Reversed:** rule
   4 now demands one value *as printed on the page*, explicitly
   instructs that multi-word values are one value — extracted whole,
   never split, never dropped for containing several words or commas —
   and only bars long prose paragraphs.
3. **Prompt demands were unenforceable.** "MANDATORY" prompt text did
   not make a free-tier model emit provenance; the field defaults
   (0.85 / None / None) let omissions pass silently. **Enforced
   structurally:** `confidence` (`ge=0.0, le=1.0`), `page_number`
   (`ge=1`), and `evidence_span` are now **required-but-nullable** in
   the JSON schema — the keys are required (an omitted key fails
   validation and retries; strict `json_schema` providers enforce them
   server-side through the `minimum`/`maximum` constraints), while an
   honest `null` still parses. A `mode="after"` model validator
   backfills a null confidence with `DEFAULT_VISION_CONFIDENCE` *only
   after* validation — the model must attempt the field.
4. **Silent defaults became visible gaps.** New post-validation
   warnings — `vision_confidence_default_used`,
   `vision_page_number_missing`, `vision_evidence_span_missing` —
   carry the document id, a count, and the affected `field_keys` (the
   model's own key names, never document content, NFR-017). They never
   fail the extraction: the values a reviewer needs are still there,
   but the model's non-compliance is now visible in logs.

**New tradeoffs:** truncation discards extra cells (merged-cell
echoes) — logged, but lost; a model that omits provenance keys
entirely fails validation twice and dead-letters, which is deliberate
(the keys are cheap to emit and the retry at temperature 0 usually
supplies them); `confidence == 0.85` cannot distinguish a defaulted
score from a genuine one, so the warning is approximate by design.

## References

- Pydantic v2 `ValidationError.errors(include_input=…, include_context=…)`:
  https://pydantic.dev/docs/validation/dev/errors/validation_errors and
  https://github.com/fastapi/fastapi/discussions/15047
- Pydantic v2 validators (`model_validator(mode="after")`, ValueError):
  https://pydantic.dev/docs/validation/2.12/concepts/validators
- Markdown fence stripping patterns for LLM JSON output:
  https://aijsonmedic.com/blog/strip-markdown-from-json and
  https://www.codewithkarani.com/blog/structured-outputs-json-mode-constrained-decoding
- Structured output validation with Pydantic (tolerant unions, fallback
  parsing): https://dida.do/blog/structured-outputs-with-openai-and-pydantic
- Merged cells surface as ragged/duplicated rows (normalize, don't reject):
  https://medium.com/@av452000/a-practical-finding-why-llms-fail-to-reconstruct-tables-with-merged-cells-b4f553bb382a
- Per-field confidence with page citation as extraction-industry practice:
  https://www.unsiloed.ai/blog/are-llms-good-enough-for-document-extraction-in-2026
- ADR-005: capability negotiation (this ADR's foundation)
