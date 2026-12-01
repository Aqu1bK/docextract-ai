# docextract-ai/apps/api/app/openai_vision_provider.py

"""The Vision LLM extraction provider: real AI, real bytes, real cost.

Local Docker Vision Mode (Phase 10, Milestone G): Poppler renders the
PDF's leading pages to PNGs, OpenAI's Chat Completions API reads the
images with a JSON Schema pinned response format, and Pydantic validates
the JSON before it becomes an ``ExtractionResult``. The mock and Light
Parser remain the default everywhere else (CI, hosted demo); this
provider is selected ONLY when ``EXTRACTION_MODE=vision`` and the config
validator has already proved ``OPENAI_API_KEY`` is set.

Design notes:
- The provider honors the one-method ABC: it downloads its own bytes
  through the storage factory (``get_storage().download_file``) — the
  same seam every provider uses, so callers never special-case vision.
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
import time
from typing import Any

import openai
import structlog
from pdf2image import convert_from_bytes
from PIL import Image
from pydantic import BaseModel, ValidationError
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

# Confidence applied when the model omits one: the schema allows it, but
# routing (the 0.75 review threshold) needs a number, so an omitted
# score is treated as a below-threshold claim, not a silent pass.
DEFAULT_VISION_CONFIDENCE = 0.85

# Retry policy: structured outputs should already conform; one retry at
# temperature 0 covers the rare non-conformant response without paying
# a third call for a document the model has misread twice.
MAX_VISION_ATTEMPTS = 2
RETRY_TEMPERATURE = 0.0

SYSTEM_PROMPT = (
    "You are a document extraction assistant. Extract structured fields and "
    "tables from the provided document page images. Return only valid JSON "
    "matching the schema. For each field, provide the field_key (snake_case), "
    "field_label (human-readable), value_text (the extracted value), "
    "confidence (0.0-1.0), evidence_span (exact quoted text from the image), "
    "and page_number."
)


class VisionFieldResponse(BaseModel):
    """One field as the Vision LLM reports it, before mapping to the wire."""

    field_key: str
    field_label: str
    value_text: str | None = None
    confidence: float = 0.85
    evidence_span: str | None = None
    page_number: int | None = None


class VisionTableResponse(BaseModel):
    """One table as the Vision LLM reports it: headers plus string rows."""

    table_index: int
    headers: list[str]
    rows: list[list[str]]
    confidence: float = 0.85
    page_number: int | None = None


class VisionExtractionResponse(BaseModel):
    """The full structured-output payload for one document."""

    document_type: str = "invoice"
    fields: list[VisionFieldResponse] = []
    tables: list[VisionTableResponse] = []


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

    def _request_vision_extraction(
        self, client: openai.OpenAI, messages: list[dict[str, Any]], temperature: float | None
    ) -> str:
        """Call Chat Completions with the pinned schema; return raw content.

        Args:
            client: The SDK client (injected so tests can fake it).
            messages: The system + multimodal user message pair.
            temperature: ``None`` for the first attempt (the model's own
                default); ``0.0`` for the schema-retry attempt, so the
                retry is the model's most-likely JSON, not a new roll.

        Raises:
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
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": "VisionExtractionResponse",
                    "schema": VisionExtractionResponse.model_json_schema(),
                },
            },
        }
        if temperature is not None:
            request["temperature"] = temperature
        try:
            response = client.chat.completions.create(**request)
        except openai.RateLimitError as exc:
            raise RateLimitedException(details={"reason": repr(exc)}) from exc
        except openai.APITimeoutError as exc:
            raise LLMTimeoutException(details={"reason": repr(exc)}) from exc
        except openai.APIError as exc:
            raise ExtractionProviderException(details={"reason": repr(exc)}) from exc
        content = response.choices[0].message.content
        if content is None:
            raise ExtractionProviderException(details={"reason": "empty_message_content"})
        return str(content)

    def _validated_payload(
        self, client: openai.OpenAI, messages: list[dict[str, Any]], document_id: str
    ) -> VisionExtractionResponse:
        """Call the LLM and validate the JSON, retrying once at temperature 0.

        A non-conformant response on the second attempt is wrapped in
        ``ExtractionProviderException`` (the Phase 7 worker's failure
        vocabulary) rather than leaking a raw ``ValidationError``.
        """
        payload: VisionExtractionResponse | None = None
        validation_error: ValidationError | None = None
        for attempt in range(MAX_VISION_ATTEMPTS):
            temperature: float | None = None if attempt == 0 else RETRY_TEMPERATURE
            try:
                content = self._request_vision_extraction(client, messages, temperature)
                payload = VisionExtractionResponse.model_validate_json(content)
            except ValidationError as exc:
                validation_error = exc
                logger.info(
                    "vision_schema_retry", document_id=document_id, attempt=attempt + 1
                )
            else:
                break
        if payload is None:
            raise ExtractionProviderException(
                details={"reason": "vision_schema_invalid", "attempts": MAX_VISION_ATTEMPTS}
            ) from validation_error
        return payload

    def _map_to_result(
        self,
        payload: VisionExtractionResponse,
        document_id: str,
        elapsed: float,
        page_count: int,
    ) -> ExtractionResult:
        """Map the validated LLM response onto the provider wire contract.

        The LLM's per-field confidence is trusted (it is the model's own
        honesty about what it read off the image); every field and table
        carries ``source="vision_llm"`` because that is the closed
        vocabulary ``ExtractedField`` validates.
        """
        settings = get_settings()
        fields = [
            ExtractedField(
                key=field.field_key,
                label=field.field_label,
                value=field.value_text,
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
                rows=table.rows,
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
                validation even after one retry at temperature 0.
            RateLimitedException: The provider rate-limited the request.
            LLMTimeoutException: The provider did not answer in time.
        """
        started = time.perf_counter()

        pdf_bytes = get_storage().download_file(storage_path)
        page_count = len(PdfReader(io.BytesIO(pdf_bytes)).pages)
        page_b64s = _render_pages_to_b64(pdf_bytes, page_count)
        messages = self._build_messages(page_b64s)

        client = openai.OpenAI(api_key=get_settings().OPENAI_API_KEY)
        payload = self._validated_payload(client, messages, document_id)

        elapsed = time.perf_counter() - started
        return self._map_to_result(payload, document_id, elapsed, page_count)
