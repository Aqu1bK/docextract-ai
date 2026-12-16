# docextract-ai/apps/api/app/extraction/openai_vision_provider.py

"""The Vision LLM extraction provider: real AI, real bytes, real cost.

Local Docker Vision Mode (Phase 10, Milestone G): Poppler renders the
PDF's leading pages to PNGs, an OpenAI-compatible Chat Completions API
reads the images, and Pydantic validates the JSON before it becomes an
``ExtractionResult``. The mock and Light Parser remain the default
everywhere else (CI, hosted demo); this provider is selected ONLY when
``EXTRACTION_MODE=vision`` and the config validator has already proved
``OPENAI_API_KEY`` is set.

Design notes:
- The provider honors the one-method ABC: it downloads its own bytes
  through the storage factory (``get_storage().download_file``) — the
  same seam every provider uses, so callers never special-case vision.
- Capability negotiation (ADR-005): ``OPENAI_BASE_URL`` can point at
  any OpenAI-compatible provider (Groq, OpenRouter, ...), and several
  of their vision models reject strict ``json_schema`` response formats
  with an HTTP 400. The provider negotiates ``json_schema ->
  json_object -> no response_format``, downgrading one step per 400;
  Pydantic validation stays exactly the same regardless of which
  strategy produced the JSON — the trust boundary never moves.
- Output hardening (ADR-006, amended): weak vision models return numbers as
  JSON numbers, wrap JSON in markdown fences, and omit provenance the
  prompt merely mentions. The response models therefore tolerate mixed
  value types (coerced to strings at the wire mapping), require the
  provenance keys (required-but-nullable: an omitted key fails validation
  and retries, a null backfills the confidence default and logs the gap),
  normalize ragged table rows to the header count instead of rejecting
  them (rejection made weak models drop whole tables — the Phase 10.5
  regression), strip fences before parsing, and prompt for multi-word
  values to be extracted whole, never split or dropped.
- Observability (ADR-006): validation failures log ``loc``/``type``/
  ``msg`` without the offending input (NFR-017: logs never carry
  document contents), and the result metadata records which
  ``response_format`` strategy succeeded plus, when a retry was
  needed, the sanitized errors that caused it. Provenance gaps
  (default confidence, missing page/evidence) log warnings after
  validation — visible, never fatal.
- Structured outputs make the response schema-conformant, but we parse
  into ``VisionExtractionResponse`` anyway and retry once at
  ``temperature=0``: the network is the boundary where trust ends, and
  a defensive parse converts "mostly right" into "validated or retried".
- The page cap (``MAX_VISION_PAGES``) is applied before any rendering,
  so a 40-page document costs at most ``MAX_VISION_PAGES`` images; the
  page range is stamped into result metadata for operators to audit.
- ``source`` is "vision_llm" — the closed vocabulary ``ExtractedField``
  already validates (a literal "vision" would fail its pattern); the
  mode is still visible as ``metadata["provider"] == "vision"``.
- The classifier's type string is normalized against the closed
  ``DOCUMENT_TYPES`` vocabulary (an LLM's "Invoice" or "receipt" becomes
  "invoice" or "unknown") so mapping can never raise a ValidationError
  the retry loop cannot fix.
"""

import base64
import io
import json
import re
import time
from typing import Any

import openai
import structlog
from pdf2image import convert_from_bytes
from PIL import Image
from pydantic import BaseModel, Field, ValidationError, model_validator
from pypdf import PdfReader

from app.config import get_settings
from app.errors import ExtractionProviderException, LLMTimeoutException, RateLimitedException
from app.extraction.base import ExtractionProvider
from app.schemas.extraction import (
    DOCUMENT_TYPES,
    DocumentTypePrediction,
    ExtractedField,
    ExtractedTable,
    ExtractionResult,
)
from app.storage.factory import get_storage

logger = structlog.get_logger(__name__)

# Confidence backfilled when the model returns null: the key is required
# (an omitted key fails validation and retries), but a model that declines
# to estimate still parses — routing needs a number, and the
# vision_confidence_default_used warning makes the substitution visible.
DEFAULT_VISION_CONFIDENCE = 0.85

# Retry policy: structured outputs should already conform; one retry at
# temperature 0 covers the rare non-conformant response without paying
# a third call for a document the model has misread twice.
MAX_VISION_ATTEMPTS = 2
RETRY_TEMPERATURE = 0.0

# Capability negotiation ladder (ADR-005), strictest first: strict
# structured outputs, JSON mode, then plain prompt-guided JSON. A step is
# tried only after the provider rejected the previous one with an HTTP
# 400, so providers with full structured-output support (OpenAI) never
# pay an extra round trip — the first strategy wins.
RESPONSE_FORMAT_STRATEGIES: tuple[str | None, ...] = ("json_schema", "json_object", None)

# Markdown fences weak models wrap JSON in (```json ... ```). Each side is
# matched independently so a leading-only or trailing-only fence is still
# stripped, and fence-free content is left untouched.
_LEADING_FENCE_PATTERN = re.compile(r"^\s*```(?:json)?[ \t]*\r?\n?")
_TRAILING_FENCE_PATTERN = re.compile(r"\r?\n?[ \t]*```\s*$")


class VisionFieldResponse(BaseModel):
    """One field as the Vision LLM reports it, before mapping to the wire.

    ``value_text`` is deliberately tolerant (string, int, float, or None):
    weak vision models return numbers as JSON numbers, and rejecting a
    representable value would fail the whole document.
    ``_map_to_result`` coerces whatever arrives to a string for the wire.

    Provenance (``confidence``, ``page_number``, ``evidence_span``) is
    required-but-nullable (ADR-006 Amendment A1): the keys are required in
    the JSON schema — with ``minimum`` constraints, so strict
    ``json_schema`` providers enforce them server-side — while an honest
    ``null`` still parses. The after-validator backfills a null confidence
    only after validation: the model must attempt to provide it, and the
    quality-gap warnings downstream make the substitution visible.
    """

    field_key: str
    field_label: str
    value_text: str | float | int | None = None
    confidence: float | None = Field(ge=0.0, le=1.0)
    evidence_span: str | None
    page_number: int | None = Field(ge=1)

    @model_validator(mode="after")
    def _backfill_provenance_defaults(self) -> "VisionFieldResponse":
        """Apply provenance defaults only after the model had to provide them.

        A null confidence means the model declined to estimate; routing
        needs a number, so the default stands in — and the quality-gap
        warning makes the substitution visible. page_number and
        evidence_span have no safe default: null is their honest unknown,
        mapped and logged as-is.
        """
        if self.confidence is None:
            self.confidence = DEFAULT_VISION_CONFIDENCE
        return self


class VisionTableResponse(BaseModel):
    """One table as the Vision LLM reports it: headers plus tolerant rows.

    Cells arrive as mixed types from weak providers (numbers, strings,
    nulls); ``_map_to_result`` coerces them to strings for the wire.
    Ragged rows (merged-cell artifacts) are normalized to the header
    count — padded with nulls or truncated — instead of rejected:
    rejection made a weak model drop the whole table on the retry (the
    Phase 10.5 regression), losing every row to save one malformed one.
    """

    table_index: int
    headers: list[str]
    rows: list[list[str | float | int | None]]
    confidence: float = 0.85
    page_number: int | None = None

    @model_validator(mode="after")
    def _normalize_rows_to_header_count(self) -> "VisionTableResponse":
        """Pad or truncate every row to exactly one cell per header.

        Short rows are padded with None (an unread cell a reviewer fills
        in); long rows are truncated (the extra cells are usually
        merged-cell echoes). The normalization is logged — it reshapes
        extracted data, and a silent mutation would be invisible.
        """
        header_count = len(self.headers)
        if header_count == 0:
            return self
        normalized: list[list[str | float | int | None]] = []
        padded_row_count = 0
        truncated_row_count = 0
        for row in self.rows:
            if len(row) < header_count:
                row = list(row) + [None] * (header_count - len(row))
                padded_row_count += 1
            elif len(row) > header_count:
                row = row[:header_count]
                truncated_row_count += 1
            normalized.append(row)
        if padded_row_count or truncated_row_count:
            logger.warning(
                "vision_table_rows_normalized",
                table_index=self.table_index,
                padded_row_count=padded_row_count,
                truncated_row_count=truncated_row_count,
            )
        self.rows = normalized
        return self


class VisionExtractionResponse(BaseModel):
    """The full structured-output payload for one document."""

    document_type: str = "invoice"
    fields: list[VisionFieldResponse] = []
    tables: list[VisionTableResponse] = []


# The schema skeleton rides in the system prompt: strict ``json_schema``
# mode ignores it (the API enforces the real schema server-side), but the
# downgraded strategies have no schema enforcement at all, so the prompt
# is their only contract. The literal word "JSON" also satisfies JSON
# mode's requirement that the messages mention JSON.
SYSTEM_PROMPT = (
    "You are a document extraction assistant. Extract structured fields and "
    "tables from the provided document page images. Return only valid JSON "
    "matching the schema.\n\n"
    "MANDATORY output rules — a response that breaks any rule is invalid:\n"
    "1. Every field MUST include its own confidence: a number between 0.0 "
    "and 1.0, your honest estimate that this field's value_text was read "
    "correctly. Never omit confidence and never reuse one score for every "
    "field.\n"
    "2. Every field MUST include page_number: the number of the page image "
    "the value was found on, counting from 1.\n"
    "3. Every field MUST include evidence_span: the exact text as it "
    "appears on the page image that supports value_text.\n"
    "4. Each field value must be one value as printed on the page, even "
    'when that value is multi-word: an address like "Gaur City 2, '
    'Ghaziabaad, UP", a company name, or a document type like "INVOICE" '
    "is one value — extract it whole, never split it into separate "
    "fields, never drop it because it contains several words or commas. "
    "Only a long prose paragraph is not a field value: leave prose out "
    "of value_text.\n\n"
    "For each field, provide field_key (snake_case), field_label "
    "(human-readable), value_text (the extracted value), confidence, "
    "evidence_span, and page_number.\n\n"
    "The JSON must match this JSON Schema exactly:\n"
    f"{json.dumps(VisionExtractionResponse.model_json_schema(), indent=2)}"
)


def _strip_markdown_fences(content: str) -> str:
    """Return the JSON inside markdown fences, or the content unchanged.

    Downgraded strategies (json_object, plain) sometimes wrap the JSON
    in `` ```json ... ``` ``; the fence is markdown chrome, not JSON,
    and ``model_validate_json`` would reject it. Each fence side is
    stripped independently, so a stray single fence is handled too and
    fence-free content is a no-op.
    """
    stripped = _LEADING_FENCE_PATTERN.sub("", content, count=1)
    return _TRAILING_FENCE_PATTERN.sub("", stripped, count=1)


def _sanitize_validation_errors(exc: ValidationError) -> list[dict[str, Any]]:
    """Return each error's loc/type/msg, never the offending input.

    ``include_input=False`` keeps document content out of logs and the
    job row (NFR-017: logs shall not contain document contents);
    ``include_context=False`` drops the non-serializable context objects
    some error types carry. The pydantic docs URL is left out too —
    loc/type/msg are the durable, searchable facts.
    """
    return [
        {"loc": list(error["loc"]), "type": error["type"], "msg": error["msg"]}
        for error in exc.errors(include_input=False, include_context=False)
    ]


def _log_quality_gaps(payload: VisionExtractionResponse, document_id: str) -> None:
    """Warn when the model ignored the mandatory provenance rules.

    A gap never fails the extraction — the values a reviewer needs are
    still there — but it must be visible in logs, so an operator can
    tell "the model is not following the prompt" from "it is"
    (ADR-006 Amendment A1). A confidence equal to the default is the
    tell: the model either reused one score for everything or declined
    to estimate at all. field_keys are the model's own key names, never
    document content (NFR-017).
    """
    defaulted_keys = [
        field.field_key for field in payload.fields if field.confidence == DEFAULT_VISION_CONFIDENCE
    ]
    if defaulted_keys:
        logger.warning(
            "vision_confidence_default_used",
            document_id=document_id,
            count=len(defaulted_keys),
            field_keys=defaulted_keys,
        )
    missing_page_keys = [field.field_key for field in payload.fields if field.page_number is None]
    if missing_page_keys:
        logger.warning(
            "vision_page_number_missing",
            document_id=document_id,
            count=len(missing_page_keys),
            field_keys=missing_page_keys,
        )
    missing_evidence_keys = [
        field.field_key for field in payload.fields if field.evidence_span is None
    ]
    if missing_evidence_keys:
        logger.warning(
            "vision_evidence_span_missing",
            document_id=document_id,
            count=len(missing_evidence_keys),
            field_keys=missing_evidence_keys,
        )


def _render_pages_to_b64(pdf_bytes: bytes, page_count: int) -> list[str]:
    """Return base64 PNGs for the PDF's leading pages, within the cap.

    Poppler does the rendering (``pdftoppm`` under the hood — the reason
    the Docker image installs ``poppler-utils``); the cap
    (``min(page_count, MAX_VISION_PAGES)``) is applied here, before any
    rendering, so a 40-page document costs at most ``MAX_VISION_PAGES``
    images.
    """
    settings = get_settings()
    max_page = min(page_count, settings.MAX_VISION_PAGES)
    images: list[Image.Image] = convert_from_bytes(
        pdf_bytes, dpi=settings.VISION_DPI, first_page=1, last_page=max_page, fmt="png"
    )
    encoded: list[str] = []
    for image in images:
        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        encoded.append(base64.b64encode(buffer.getvalue()).decode("utf-8"))
    return encoded


class OpenAIVisionProvider(ExtractionProvider):
    """GPT-4o Vision extractor for Local Docker Vision Mode."""

    def _build_messages(self, page_b64s: list[str]) -> list[dict[str, Any]]:
        """Return the system prompt plus the multimodal user message."""
        content: list[dict[str, Any]] = [
            {"type": "text", "text": "Extract all fields and tables from this document."}
        ]
        for b64 in page_b64s:
            content.append(
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}}
            )
        return [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": content},
        ]

    def _response_format(self, strategy: str | None) -> dict[str, Any] | None:
        """Return the response_format request value for one strategy.

        Args:
            strategy: One of ``RESPONSE_FORMAT_STRATEGIES`` — "json_schema"
                (strict structured outputs), "json_object" (JSON mode,
                where the schema embedded in the system prompt is the
                contract), or ``None`` (no response_format at all, for
                providers that reject both formats).

        Returns:
            The ``response_format`` value, or ``None`` when the request
            must omit the parameter entirely.
        """
        if strategy == "json_schema":
            return {
                "type": "json_schema",
                "json_schema": {
                    "name": "VisionExtractionResponse",
                    "schema": VisionExtractionResponse.model_json_schema(),
                },
            }
        if strategy == "json_object":
            return {"type": "json_object"}
        return None

    def _request_vision_extraction(
        self,
        client: openai.OpenAI,
        messages: list[dict[str, Any]],
        temperature: float | None,
        response_format: dict[str, Any] | None,
    ) -> str:
        """Call Chat Completions with the negotiated format; return raw content.

        Args:
            client: The SDK client (injected so tests can fake it).
            messages: The system + multimodal user message pair.
            temperature: ``None`` for the first attempt (the model's own
                default); ``0.0`` for the schema-retry attempt, so the
                retry is the model's most-likely JSON, not a new roll.
            response_format: The negotiated strategy's value; ``None``
                omits the parameter, for providers that reject any
                response_format at all.

        Raises:
            openai.BadRequestError: The provider rejected the request —
                raised on purpose so the capability-negotiation loop can
                downgrade the strategy instead of failing the job.
            RateLimitedException: OpenAI answered 429 — retrying the same
                document immediately would burn quota without progress.
            LLMTimeoutException: OpenAI did not answer within
                ``OPENAI_TIMEOUT_SECONDS``.
            ExtractionProviderException: Any other API-level failure.
        """
        settings = get_settings()
        request: dict[str, Any] = {
            "model": settings.OPENAI_VISION_MODEL,
            "messages": messages,
            "timeout": settings.OPENAI_TIMEOUT_SECONDS,
        }
        if response_format is not None:
            request["response_format"] = response_format
        if temperature is not None:
            request["temperature"] = temperature
        try:
            response = client.chat.completions.create(**request)
        except openai.BadRequestError:
            # A 400 is a capability signal (strict json_schema is often
            # unsupported on OpenAI-compatible vision models), not a
            # transport failure — the negotiation loop decides what it
            # means. Must precede the APIError clause: BadRequestError
            # is an APIError subclass.
            raise
        except openai.RateLimitError as exc:
            retry_after = None
            if exc.response is not None:
                try:
                    retry_after = float(exc.response.headers.get("retry-after", ""))
                except (TypeError, ValueError):
                    retry_after = None
            raise RateLimitedException(
                details={"reason": repr(exc), "retry_after_seconds": retry_after}
            ) from exc
        except openai.APITimeoutError as exc:
            raise LLMTimeoutException(details={"reason": repr(exc)}) from exc
        except openai.APIError as exc:
            raise ExtractionProviderException(details={"reason": repr(exc)}) from exc
        content = response.choices[0].message.content
        if content is None:
            raise ExtractionProviderException(details={"reason": "empty_message_content"})
        return str(content)

    def _request_with_capability_fallback(
        self, client: openai.OpenAI, messages: list[dict[str, Any]], temperature: float | None
    ) -> tuple[str, str]:
        """Run one completion attempt, downgrading the format on each 400.

        Groq, OpenRouter, and other OpenAI-compatible providers differ
        in what their vision models accept; many answer HTTP 400 for
        strict ``json_schema``, and some for any ``response_format`` at
        all. Each ``BadRequestError`` steps down one rung of
        ``RESPONSE_FORMAT_STRATEGIES``. Validation downstream is
        identical for every strategy — the Pydantic trust boundary never
        moves.

        Args:
            client: The SDK client (injected so tests can fake it).
            messages: The system + multimodal user message pair.
            temperature: The attempt's temperature (``None`` first,
                ``0.0`` on the schema-retry attempt).

        Returns:
            The raw completion content and the name of the strategy that
            produced it ("none" for the plain-prompt strategy) — the
            observability signal that travels into result metadata
            (ADR-006).

        Raises:
            ExtractionProviderException: Every strategy was rejected.
            RateLimitedException: Propagated as-is — not a capability
                signal, and the negotiation loop must not swallow it.
            LLMTimeoutException: Propagated as-is — same reasoning.
        """
        last_error: openai.BadRequestError | None = None
        for index, strategy in enumerate(RESPONSE_FORMAT_STRATEGIES):
            try:
                content = self._request_vision_extraction(
                    client, messages, temperature, self._response_format(strategy)
                )
                return content, strategy or "none"
            except openai.BadRequestError as exc:
                last_error = exc
                has_next_strategy = index + 1 < len(RESPONSE_FORMAT_STRATEGIES)
                if has_next_strategy:
                    logger.warning(
                        "vision_response_format_downgraded",
                        from_strategy=strategy,
                        to_strategy=RESPONSE_FORMAT_STRATEGIES[index + 1],
                        reason=repr(exc),
                    )
        raise ExtractionProviderException(
            details={
                "reason": "vision_response_format_invalid",
                "last_error": repr(last_error),
            }
        ) from last_error

    def _validated_payload(
        self, client: openai.OpenAI, messages: list[dict[str, Any]], document_id: str
    ) -> tuple[VisionExtractionResponse, dict[str, Any]]:
        """Call the LLM and validate the JSON, retrying once at temperature 0.

        Returns the payload plus its observability diagnostics (ADR-006):
        which response_format strategy succeeded, and — when validation
        failed at least once — the retry count and the sanitized errors
        that caused it. A non-conformant response on the second attempt
        is wrapped in ``ExtractionProviderException`` (the Phase 7
        worker's failure vocabulary) rather than leaking a raw
        ``ValidationError``. A payload that validates but skips the
        mandatory provenance rules triggers quality-gap warnings —
        visible, never fatal (Amendment A1).
        """
        payload: VisionExtractionResponse | None = None
        validation_error: ValidationError | None = None
        last_validation_errors: list[dict[str, Any]] = []
        strategy_used = ""
        retry_count = 0
        for attempt in range(MAX_VISION_ATTEMPTS):
            temperature: float | None = None if attempt == 0 else RETRY_TEMPERATURE
            try:
                content, strategy_used = self._request_with_capability_fallback(
                    client, messages, temperature
                )
                payload = VisionExtractionResponse.model_validate_json(
                    _strip_markdown_fences(content)
                )
            except ValidationError as exc:
                validation_error = exc
                retry_count += 1
                last_validation_errors = _sanitize_validation_errors(exc)
                logger.info("vision_schema_retry", document_id=document_id, attempt=attempt + 1)
                logger.warning(
                    "vision_schema_validation_failed",
                    document_id=document_id,
                    attempt=attempt + 1,
                    errors=last_validation_errors,
                )
            else:
                break
        if payload is None:
            first = last_validation_errors[0] if last_validation_errors else None
            raise ExtractionProviderException(
                details={
                    "reason": "vision_schema_invalid",
                    "attempts": MAX_VISION_ATTEMPTS,
                    "validation_error_count": len(last_validation_errors),
                    "sample_error_loc": (
                        ".".join(str(part) for part in first["loc"]) if first else ""
                    ),
                    "sample_error_type": first["type"] if first else "",
                    "sample_error_msg": first["msg"] if first else "",
                }
            ) from validation_error
        _log_quality_gaps(payload, document_id)
        diagnostics: dict[str, Any] = {"response_format_used": strategy_used}
        if retry_count:
            # Only stamped when a retry actually happened: absent keys are
            # the clean first-attempt signal an operator filters on.
            diagnostics["schema_retry_count"] = retry_count
            diagnostics["last_validation_errors"] = last_validation_errors
        return payload, diagnostics

    def _map_to_result(
        self,
        payload: VisionExtractionResponse,
        document_id: str,
        elapsed: float,
        page_count: int,
        diagnostics: dict[str, Any],
    ) -> ExtractionResult:
        """Map the validated LLM response onto the provider wire contract.

        The LLM's per-field confidence is trusted (it is the model's own
        honesty about what it read off the image); every field and table
        carries ``source="vision_llm"`` because that is the closed
        vocabulary ``ExtractedField`` validates. Tolerant values (ints,
        floats) are coerced to strings here — the wire contract is a
        string, and typed routing happens later at the persistence seam.
        """
        settings = get_settings()
        fields = [
            ExtractedField(
                key=field.field_key,
                label=field.field_label,
                value=None if field.value_text is None else str(field.value_text),
                confidence=field.confidence,
                page_number=field.page_number,
                evidence_span=field.evidence_span,
                source="vision_llm",
            )
            for field in payload.fields
        ]
        tables = [
            ExtractedTable(
                headers=table.headers,
                # A null cell is an unread cell: the wire contract is
                # strings-only, and "" is the value a reviewer fills in.
                rows=[["" if cell is None else str(cell) for cell in row] for row in table.rows],
                confidence=table.confidence,
                page_number=table.page_number,
                source="vision_llm",
            )
            for table in payload.tables
        ]
        doc_type = payload.document_type.strip().lower().replace(" ", "_")
        if doc_type not in DOCUMENT_TYPES:
            doc_type = "unknown"
        metadata: dict[str, Any] = {
            "provider": "vision",
            "model": settings.OPENAI_VISION_MODEL,
            "page_count": page_count,
            "pages_sent": min(page_count, settings.MAX_VISION_PAGES),
            "field_count": len(fields),
            "table_count": len(tables),
        }
        # The ADR-006 observability stamp: which strategy the provider
        # accepted, and — when a retry was needed — the sanitized errors
        # that caused it, so the reason travels with the job row.
        metadata.update(diagnostics)
        return ExtractionResult(
            document_id=document_id,
            fields=fields,
            tables=tables,
            document_type_prediction=DocumentTypePrediction(
                type=doc_type, confidence=DEFAULT_VISION_CONFIDENCE
            ),
            processing_time_seconds=round(elapsed, 3),
            metadata=metadata,
        )

    async def extract(self, document_id: str, storage_path: str) -> ExtractionResult:
        """Run Vision LLM extraction for one stored document.

        Args:
            document_id: The document's identity, stamped on the result.
            storage_path: The object path whose bytes are downloaded,
                rendered, and sent to the Vision LLM page images.

        Returns:
            The validated ``ExtractionResult`` with vision provenance.

        Raises:
            ExtractionProviderException: The LLM response failed schema
                validation even after one retry at temperature 0, or the
                provider rejected every response_format strategy.
            RateLimitedException: The provider rate-limited the request.
            LLMTimeoutException: The provider did not answer in time.
        """
        started = time.perf_counter()

        pdf_bytes = get_storage().download_file(storage_path)
        page_count = len(PdfReader(io.BytesIO(pdf_bytes)).pages)
        page_b64s = _render_pages_to_b64(pdf_bytes, page_count)
        messages = self._build_messages(page_b64s)

        settings = get_settings()
        client = openai.OpenAI(
            api_key=settings.OPENAI_API_KEY,
            # Explicit base URL (ADR-005): the same client serves OpenAI,
            # Groq, OpenRouter — any OpenAI-compatible endpoint. Reading
            # it only through the SDK's implicit OPENAI_BASE_URL env var
            # kept the setting invisible to config validation and docs.
            base_url=settings.OPENAI_BASE_URL,
        )
        payload, diagnostics = self._validated_payload(client, messages, document_id)

        elapsed = time.perf_counter() - started
        return self._map_to_result(payload, document_id, elapsed, page_count, diagnostics)
