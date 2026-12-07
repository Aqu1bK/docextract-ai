# ADR-005: OpenAI-Compatible Provider Capability Negotiation

- **Status:** Accepted
- **Date:** 2026-12-05
- **Phase:** 10 — Local Docker Real Vision Mode

## Context

The Phase 10 vision extraction provider was originally pinned to OpenAI
behavior end to end: it always sent
`response_format={"type": "json_schema", ...}` (strict structured
outputs) and let the SDK read the `OPENAI_BASE_URL` environment variable
implicitly. Making the base URL an explicit setting surfaced the
compatibility problem that implicit read had hidden: **strict
`json_schema` structured outputs are an OpenAI product feature, not a
guarantee of the OpenAI-compatible contract.**

R&D findings that motivated this decision (verified 2026-12-05):

1. **OpenAI Python SDK** (current stable 3.65.0; this project pins
   `openai>=1.50`): `base_url` is a first-class `OpenAI(...)` client
   argument, and HTTP 400 raises `openai.BadRequestError`, a subclass of
   `APIStatusError` -> `APIError` (verified against the installed SDK:
   the 400 clause must precede the generic `APIError` clause to fire).
2. **Groq** (`https://api.groq.com/openai/v1`): the API reference states
   the `json_schema` response format is "only available on supported
   models"; unsupported values fail with HTTP 400. Vision-capable models
   such as `meta-llama/llama-4-scout-17b-16e-instruct` are exactly where
   support is not guaranteed.
3. **OpenRouter** (`https://openrouter.ai/api/v1`): a router over
   heterogeneous upstream providers. Structured outputs are "supported
   by select models"; when the routed provider cannot honor them, "the
   request will fail with an error indicating lack of support"
   (400-class `invalid_request`). Even when accepted, exact schema
   compliance "is not guaranteed on every endpoint."
4. Cross-provider testing (244 models, requesty.ai) shows 400-style
   rejections of `json_schema` are common — not a single-vendor quirk —
   and that some models accept the format yet return non-conforming
   JSON. Response validation must therefore never depend on the
   response format alone.
5. OpenAI's JSON mode (`{"type": "json_object"}`) requires the word
   "JSON" to appear somewhere in the messages.

Before this ADR, an operator pointing `OPENAI_BASE_URL` at such a
provider got an HTTP 400 on every vision job. The provider's generic
`except openai.APIError` mapped it to `ExtractionProviderException`, the
Phase 7 retry policy classified that as retryable, and the worker
retried a deterministic capability failure `MAX_JOB_ATTEMPTS` times
before dead-lettering — wasted quota, wasted time, no diagnostics.

## Decision

1. **Capability negotiation ladder.** The provider tries
   `RESPONSE_FORMAT_STRATEGIES = ("json_schema", "json_object", None)`
   strictest-first. A step is tried only after the provider rejected the
   previous one with `openai.BadRequestError` (HTTP 400), so providers
   with full structured-output support (OpenAI) still pay exactly one
   API call per attempt — the first strategy wins and the primary path
   is unchanged.
2. **Pydantic remains the single trust boundary.** Whatever strategy
   produced the JSON, it is validated into `VisionExtractionResponse`
   exactly as before, including the one retry at `temperature=0` on
   `ValidationError`. Negotiation only changes how hard we *ask* for
   schema conformance, never how much we *trust* the answer.
3. **The JSON schema skeleton rides in the system prompt.** The
   downgraded strategies have no server-side schema enforcement, so the
   prompt is their only contract. Strict `json_schema` mode ignores it
   (the API enforces the real schema), and the literal word "JSON"
   satisfies JSON mode's own requirement that the messages mention JSON.
4. **`OPENAI_BASE_URL` is an explicit `Settings` field** (default
   `https://api.openai.com/v1`), passed to `openai.OpenAI(base_url=...)`
   in `extract`, mirrored into `docker-compose.yml` for the api and
   worker services, and documented with provider recipes in
   `.env.example`. The SDK's implicit environment read stays unused:
   configuration flows through one reviewed surface.
5. **Error semantics.** `_request_vision_extraction` deliberately lets
   `BadRequestError` escape the transport-error mapping — a 400 is a
   capability signal, not a transport failure. When the whole ladder is
   exhausted, the provider raises
   `ExtractionProviderException(reason="vision_response_format_invalid")`,
   a stable machine-readable reason. Verified against the existing
   `app/workers/retry.py` classifier: the "invalid" keyword makes it
   **permanent**, so an exhausted ladder dead-letters the job on its
   first attempt instead of burning retries on a deterministic failure.
   (The old repr-based reason was classified retryable.)

## Alternatives considered

- **Per-provider adapters (GroqProvider, OpenRouterProvider).** Rejected:
  N clients to maintain, and the OpenAI-compatible surface is the entire
  point of using the SDK. The difference lives in one parameter, not in
  the request shape.
- **Cache the negotiated strategy after the first success.** Rejected for
  now: it adds mutable state to a stateless provider and raises
  invalidation questions across model changes. Each 400 is a fast, cheap
  rejection; the worst case stays bounded at strategies x attempts
  (3 x 2) requests per document, and only in a rare double-fault case.
- **Probe the provider at startup.** Rejected: a probe costs a real
  billed request, cannot see per-model differences, and adds a new
  boot-time failure mode.
- **Always use `json_object` (skip strict mode).** Rejected: it forfeits
  OpenAI's guaranteed conformance on the primary path and would raise
  invalid-JSON retry rates there. Negotiation keeps the strongest
  guarantee available wherever it is supported.

## Consequences

**Positive**

- Vision mode works unmodified against OpenAI, Groq, OpenRouter, and any
  other OpenAI-compatible endpoint that accepts at least one strategy.
- No behavior change on the OpenAI path: one call, strict schema, same
  validation.
- Every downgrade emits a structured `vision_response_format_downgraded`
  warning (`from_strategy`, `to_strategy`, `reason`), so operators can
  see exactly what a provider accepted.
- An exhausted ladder fails fast and dead-letters deterministically
  instead of burning worker retries.

**Negative / accepted costs**

- The schema skeleton adds prompt tokens to every request, including
  strict mode where it is redundant. Accepted: the schema is small
  relative to the page images, and one shared prompt keeps all
  strategies honest.
- If a downgraded strategy's JSON fails Pydantic validation, the
  temperature-0 retry restarts the ladder from `json_schema`, repeating
  a deterministic 400 once. Accepted: bounded, rare, and the alternative
  (per-document strategy state) is not worth the complexity.
- A 400 unrelated to response_format (e.g. a malformed image payload)
  also walks the full ladder before failing. Accepted: three fast
  rejections is a cheap, self-describing diagnosis, and the terminal
  `last_error` detail carries the provider's own error text.

## References

- OpenAI Python SDK, current stable 3.65.0 (`base_url` argument, typed
  errors): https://pypi.org/project/openai/
- OpenRouter Structured Outputs (select models; failure on lack of
  support; `require_parameters` routing):
  https://openrouter.ai/docs/guides/features/structured-outputs
- OpenRouter error catalog (400 = invalid/missing params):
  https://openrouter.ai/docs/api-reference/errors
- Groq OpenAI compatibility, base URL `https://api.groq.com/openai/v1`:
  https://console.groq.com/docs/openai
- Groq API reference (`json_schema` "only available on supported
  models"): https://console.groq.com/docs/api-reference
- Cross-provider structured-output compatibility tests (244 models):
  https://www.requesty.ai/blog/structured-outputs-across-llm-providers-the-compatibility-mess
- OpenAI JSON-mode requirement that messages mention JSON:
  https://portkey.ai/error-library/response-format-error-10006
