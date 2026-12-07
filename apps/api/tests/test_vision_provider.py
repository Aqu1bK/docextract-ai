# docextract-ai/apps/api/tests/test_vision_provider.py

"""Unit tests for the OpenAI Vision extraction provider (Phase 10).

Everything here is mocked — no real OpenAI call, no real Poppler run:
``openai.OpenAI`` is replaced by a fake client whose one completion
returns a canned response, ``convert_from_bytes`` returns a real PIL
image so the base64 path is exercised, and ``get_storage`` returns an
in-memory stub. The assertions pin the contract that matters: the
result shape, the one-retry policy, the error mapping, and the two
cost controls (page cap, DPI) that keep a scanned document's bill
bounded.
"""

import asyncio
import base64
import io
import json
from collections.abc import Iterator
from typing import Any
from unittest.mock import MagicMock, patch

import httpx
import openai
import pytest
from PIL import Image
from structlog.testing import capture_logs

from app.config import get_settings
from app.errors import ExtractionProviderException, LLMTimeoutException, RateLimitedException
from app.extraction.factory import get_extraction_provider
from app.extraction.openai_vision_provider import (
    SYSTEM_PROMPT,
    OpenAIVisionProvider,
    VisionFieldResponse,
    VisionTableResponse,
    _strip_markdown_fences,
)

DOCUMENT_ID = "doc-vision-0001"
STORAGE_PATH = "org/doc.pdf"


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Keep this module's env mutations from leaking into other tests.

    The lru_cache means a Settings() built under a monkeypatched env
    survives the monkeypatch's own restore; clearing the cache on both
    entry and exit guarantees every test in this file sees its own env
    and leaves the process's cache empty for whichever module runs next.
    """
    monkeypatch.setenv("EXTRACTION_MODE", "vision")
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


VALID_RESPONSE = {
    "document_type": "invoice",
    "fields": [
        {
            "field_key": "invoice_number",
            "field_label": "Invoice Number",
            "value_text": "INV-2026-001",
            "confidence": 0.93,
            "evidence_span": "Invoice #: INV-2026-001",
            "page_number": 1,
        }
    ],
    "tables": [
        {
            "table_index": 0,
            "headers": ["SKU", "Price"],
            "rows": [["SKU-1", "10.00"]],
            "confidence": 0.9,
            "page_number": 1,
        }
    ],
}


class FakeStorage:
    """In-memory storage stub: hands back the PDF bytes it was given."""

    def __init__(self, pdf_bytes: bytes) -> None:
        self._pdf_bytes = pdf_bytes

    def download_file(self, storage_path: str) -> bytes:
        return self._pdf_bytes


def run(coro):
    """Drive one coroutine to completion on a fresh loop."""
    return asyncio.run(coro)


def one_page_image() -> Image.Image:
    """A minimal real PIL image — the base64 encoding path stays honest."""
    return Image.new("RGB", (4, 4), color=(255, 255, 255))


def make_rate_limit_error() -> openai.RateLimitError:
    """Build a real RateLimitError the way the SDK's transport layer does.

    The constructor requires ``response`` and ``body``; a 429-shaped
    httpx response plus a JSON body reproduces what the SDK raises when
    OpenAI answers 429, without any network.
    """
    response = httpx.Response(
        status_code=429,
        request=httpx.Request("POST", "https://api.openai.com/v1/chat/completions"),
        headers={"retry-after": "1"},
    )
    return openai.RateLimitError(
        message="rate limited", response=response, body={"error": {"message": "rate limited"}}
    )


def make_bad_request_error() -> openai.BadRequestError:
    """Build a real BadRequestError the way the SDK's transport layer does.

    Mirrors ``make_rate_limit_error``: a 400-shaped httpx response plus a
    JSON body reproduces what the SDK raises when an OpenAI-compatible
    provider (Groq, OpenRouter) rejects a request — for example a vision
    model that does not support strict json_schema response formats.
    """
    response = httpx.Response(
        status_code=400,
        request=httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions"),
    )
    return openai.BadRequestError(
        message="response_format of type 'json_schema' is not supported with this model",
        response=response,
        body={"error": {"message": "response_format type is not supported"}},
    )


def fake_openai_client(responses: list[Any]) -> MagicMock:
    """Build a fake ``openai.OpenAI`` whose completions.create pops responses.

    Each entry is either a JSON ``str`` (a successful completion) or an
    ``Exception`` instance to raise, so tests script first-call/second-call
    sequences with one helper.
    """
    client = MagicMock()
    completions = MagicMock()
    client.chat.completions = completions
    queue = list(responses)

    def _create(**kwargs: Any) -> MagicMock:
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        message = MagicMock()
        message.content = item
        choice = MagicMock()
        choice.message = message
        response = MagicMock()
        response.choices = [choice]
        return response

    completions.create = MagicMock(side_effect=_create)
    return client


@pytest.fixture
def pdf_bytes() -> bytes:
    """A one-page PDF built with Pillow — enough structure for pypdf."""
    image = one_page_image()
    buffer = io.BytesIO()
    image.save(buffer, format="PDF")
    return buffer.getvalue()


class TestExtractReturnsExtractionResult:
    """The happy path: canned JSON in, ExtractionResult out."""

    def test_extract_returns_extraction_result(self, pdf_bytes: bytes) -> None:
        """Fields, tables, provenance, and metadata all map correctly."""
        client = fake_openai_client([json.dumps(VALID_RESPONSE)])
        provider = OpenAIVisionProvider()
        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes") as convert,
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            convert.return_value = [one_page_image()]
            openai_cls.return_value = client

            result = run(provider.extract(DOCUMENT_ID, STORAGE_PATH))

        assert result.document_id == DOCUMENT_ID
        assert len(result.fields) == 1
        field = result.fields[0]
        assert field.key == "invoice_number"
        assert field.value == "INV-2026-001"
        assert field.confidence == 0.93
        assert field.evidence_span == "Invoice #: INV-2026-001"
        assert field.source == "vision_llm"
        assert result.metadata["provider"] == "vision"
        assert len(result.tables) == 1
        assert result.tables[0].headers == ["SKU", "Price"]
        assert result.tables[0].source == "vision_llm"
        assert result.document_type_prediction is not None
        assert result.document_type_prediction.type == "invoice"
        convert.assert_called_once()
        # The image sent to the API must decode back to a real PNG.
        messages = client.chat.completions.create.call_args.kwargs["messages"]
        image_part = messages[1]["content"][1]
        payload = image_part["image_url"]["url"]
        assert payload.startswith("data:image/png;base64,")
        assert base64.b64decode(payload.split(",", 1)[1])[:4] == b"\x89PNG"


class TestRetryOnInvalidSchema:
    """One retry at temperature=0, then failure if still non-conformant."""

    def test_retry_on_invalid_schema(self, pdf_bytes: bytes) -> None:
        """First call returns invalid JSON, second returns valid → success."""
        client = fake_openai_client(
            [
                '{"document_type": "invoice", "fields": "not-a-list"}',  # ValidationError
                json.dumps(VALID_RESPONSE),
            ]
        )
        provider = OpenAIVisionProvider()
        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes") as convert,
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            convert.return_value = [one_page_image()]
            openai_cls.return_value = client

            result = run(provider.extract(DOCUMENT_ID, STORAGE_PATH))

        assert client.chat.completions.create.call_count == 2
        first_kwargs = client.chat.completions.create.call_args_list[0].kwargs
        second_kwargs = client.chat.completions.create.call_args_list[1].kwargs
        assert "temperature" not in first_kwargs
        assert second_kwargs["temperature"] == 0.0
        assert len(result.fields) == 1

    def test_retry_exhausted_raises_provider_exception(self, pdf_bytes: bytes) -> None:
        """Both calls non-conformant → ExtractionProviderException."""
        client = fake_openai_client(
            [
                '{"document_type": "invoice", "fields": "not-a-list"}',
                '{"document_type": "invoice", "fields": "still-not-a-list"}',
            ]
        )
        provider = OpenAIVisionProvider()
        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes") as convert,
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            convert.return_value = [one_page_image()]
            openai_cls.return_value = client

            with pytest.raises(ExtractionProviderException):
                run(provider.extract(DOCUMENT_ID, STORAGE_PATH))
        assert client.chat.completions.create.call_count == 2


class TestErrorMapping:
    """Transport failures become the app's error vocabulary."""

    def test_rate_limit_raises(self, pdf_bytes: bytes) -> None:
        """openai.RateLimitError → RateLimitedException (429 envelope)."""
        client = fake_openai_client([make_rate_limit_error()])
        provider = OpenAIVisionProvider()
        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes") as convert,
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            convert.return_value = [one_page_image()]
            openai_cls.return_value = client

            with pytest.raises(RateLimitedException):
                run(provider.extract(DOCUMENT_ID, STORAGE_PATH))

    def test_timeout_raises(self, pdf_bytes: bytes) -> None:
        """openai.APITimeoutError → LLMTimeoutException (504 envelope)."""
        request = MagicMock()
        request._request = MagicMock()
        client = fake_openai_client([openai.APITimeoutError(request=request)])
        provider = OpenAIVisionProvider()
        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes") as convert,
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            convert.return_value = [one_page_image()]
            openai_cls.return_value = client

            with pytest.raises(LLMTimeoutException):
                run(provider.extract(DOCUMENT_ID, STORAGE_PATH))


class TestCostControls:
    """The two knobs that bound a vision run's bill: page cap and DPI."""

    def test_page_cap_respected(self, pdf_bytes: bytes, monkeypatch: pytest.MonkeyPatch) -> None:
        """A 10-page document renders at most MAX_VISION_PAGES pages.

        ``convert_from_bytes`` is patched to record the real kwargs it
        received (and return 3 images for the cap=3 case); the fake PDF's
        PdfReader page count is forced to 10 via the recorded call's
        ``first_page/last_page`` contract — here we assert those kwargs
        directly.
        """
        # MAX_VISION_PAGES pinned per-test; the autouse fixture holds mode/key.
        monkeypatch.setenv("MAX_VISION_PAGES", "3")
        get_settings.cache_clear()

        client = fake_openai_client([json.dumps(VALID_RESPONSE)])
        provider = OpenAIVisionProvider()
        recorded: dict[str, Any] = {}

        def _fake_convert(data: bytes, **kwargs: Any) -> list[Image.Image]:
            recorded.update(kwargs)
            return [one_page_image() for _ in range(kwargs["last_page"])]

        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes", _fake_convert),
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
            patch("app.extraction.openai_vision_provider.PdfReader") as pdf_reader_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            openai_cls.return_value = client
            reader = MagicMock()
            reader.pages = [object()] * 10  # a 10-page document
            pdf_reader_cls.return_value = reader

            run(provider.extract(DOCUMENT_ID, STORAGE_PATH))

        assert recorded["first_page"] == 1
        assert recorded["last_page"] == 3
        get_settings.cache_clear()

    def test_dpi_passed(self, pdf_bytes: bytes, monkeypatch: pytest.MonkeyPatch) -> None:
        """settings.VISION_DPI is what convert_from_bytes receives."""
        client = fake_openai_client([json.dumps(VALID_RESPONSE)])
        provider = OpenAIVisionProvider()
        recorded: dict[str, Any] = {}

        def _fake_convert(data: bytes, **kwargs: Any) -> list[Image.Image]:
            recorded.update(kwargs)
            return [one_page_image()]

        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes", _fake_convert),
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
            patch("app.extraction.openai_vision_provider.PdfReader") as pdf_reader_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            openai_cls.return_value = client
            reader = MagicMock()
            reader.pages = [object()]
            pdf_reader_cls.return_value = reader

            run(provider.extract(DOCUMENT_ID, STORAGE_PATH))

        assert recorded["dpi"] == 200


class TestFactoryRouting:
    """The env-var seam: EXTRACTION_MODE=vision picks the vision provider."""

    def test_factory_routes_vision(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """vision + a key → OpenAIVisionProvider instance."""
        provider = get_extraction_provider()
        assert isinstance(provider, OpenAIVisionProvider)

    def test_factory_rejects_vision_without_key(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """vision + empty key → Settings() raises ValueError (fail fast)."""
        monkeypatch.setenv("OPENAI_API_KEY", "")
        get_settings.cache_clear()
        with pytest.raises(Exception, match="OPENAI_API_KEY"):
            get_extraction_provider()


class TestCapabilityNegotiation:
    """ADR-005: json_schema -> json_object -> plain JSON, driven by 400s."""

    def test_strict_json_schema_succeeds_without_downgrade(self, pdf_bytes: bytes) -> None:
        """OpenAI path: the first strategy wins with exactly one API call."""
        client = fake_openai_client([json.dumps(VALID_RESPONSE)])
        provider = OpenAIVisionProvider()
        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes") as convert,
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            convert.return_value = [one_page_image()]
            openai_cls.return_value = client

            result = run(provider.extract(DOCUMENT_ID, STORAGE_PATH))

        assert client.chat.completions.create.call_count == 1
        response_format = client.chat.completions.create.call_args.kwargs["response_format"]
        assert response_format["type"] == "json_schema"
        assert response_format["json_schema"]["name"] == "VisionExtractionResponse"
        assert len(result.fields) == 1

    def test_downgrades_to_json_object_on_bad_request(self, pdf_bytes: bytes) -> None:
        """A 400 on json_schema retries once with json_object, then succeeds."""
        client = fake_openai_client([make_bad_request_error(), json.dumps(VALID_RESPONSE)])
        provider = OpenAIVisionProvider()
        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes") as convert,
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            convert.return_value = [one_page_image()]
            openai_cls.return_value = client

            with capture_logs() as logs:
                result = run(provider.extract(DOCUMENT_ID, STORAGE_PATH))

        assert client.chat.completions.create.call_count == 2
        first_kwargs = client.chat.completions.create.call_args_list[0].kwargs
        second_kwargs = client.chat.completions.create.call_args_list[1].kwargs
        assert first_kwargs["response_format"]["type"] == "json_schema"
        assert second_kwargs["response_format"] == {"type": "json_object"}
        assert len(result.fields) == 1
        downgrades = [
            entry for entry in logs if entry["event"] == "vision_response_format_downgraded"
        ]
        assert len(downgrades) == 1
        assert downgrades[0]["from_strategy"] == "json_schema"
        assert downgrades[0]["to_strategy"] == "json_object"

    def test_downgrades_to_plain_prompt_when_both_formats_rejected(self, pdf_bytes: bytes) -> None:
        """json_schema and json_object both 400 → third call sends no response_format."""
        client = fake_openai_client(
            [make_bad_request_error(), make_bad_request_error(), json.dumps(VALID_RESPONSE)]
        )
        provider = OpenAIVisionProvider()
        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes") as convert,
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            convert.return_value = [one_page_image()]
            openai_cls.return_value = client

            result = run(provider.extract(DOCUMENT_ID, STORAGE_PATH))

        assert client.chat.completions.create.call_count == 3
        third_kwargs = client.chat.completions.create.call_args_list[2].kwargs
        assert "response_format" not in third_kwargs
        assert len(result.fields) == 1

    def test_all_strategies_rejected_raises_provider_exception(self, pdf_bytes: bytes) -> None:
        """Three 400s → ExtractionProviderException, never a raw SDK error."""
        client = fake_openai_client(
            [make_bad_request_error(), make_bad_request_error(), make_bad_request_error()]
        )
        provider = OpenAIVisionProvider()
        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes") as convert,
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            convert.return_value = [one_page_image()]
            openai_cls.return_value = client

            with pytest.raises(ExtractionProviderException):
                run(provider.extract(DOCUMENT_ID, STORAGE_PATH))

        assert client.chat.completions.create.call_count == 3

    def test_system_prompt_embeds_the_schema_skeleton(self, pdf_bytes: bytes) -> None:
        """Downgraded modes have no server-side schema, so the prompt must carry it."""
        client = fake_openai_client([json.dumps(VALID_RESPONSE)])
        provider = OpenAIVisionProvider()
        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes") as convert,
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            convert.return_value = [one_page_image()]
            openai_cls.return_value = client

            run(provider.extract(DOCUMENT_ID, STORAGE_PATH))

        messages = client.chat.completions.create.call_args.kwargs["messages"]
        system_content = messages[0]["content"]
        assert system_content == SYSTEM_PROMPT
        assert '"document_type"' in system_content
        assert '"fields"' in system_content
        # JSON mode (json_object) requires the messages to mention JSON.
        assert "JSON" in system_content


class TestBaseUrlConfiguration:
    """ADR-005: the SDK client is pointed at the configured endpoint."""

    def test_client_uses_configured_base_url(
        self, pdf_bytes: bytes, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A custom OPENAI_BASE_URL is passed to openai.OpenAI verbatim."""
        monkeypatch.setenv("OPENAI_BASE_URL", "https://api.groq.com/openai/v1")
        get_settings.cache_clear()

        client = fake_openai_client([json.dumps(VALID_RESPONSE)])
        provider = OpenAIVisionProvider()
        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes") as convert,
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            convert.return_value = [one_page_image()]
            openai_cls.return_value = client

            run(provider.extract(DOCUMENT_ID, STORAGE_PATH))

        openai_cls.assert_called_once_with(
            api_key="test-key", base_url="https://api.groq.com/openai/v1"
        )
        get_settings.cache_clear()

    def test_client_defaults_to_openai_base_url(
        self, pdf_bytes: bytes, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """An unset OPENAI_BASE_URL falls back to the OpenAI default."""
        monkeypatch.delenv("OPENAI_BASE_URL", raising=False)
        get_settings.cache_clear()

        client = fake_openai_client([json.dumps(VALID_RESPONSE)])
        provider = OpenAIVisionProvider()
        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes") as convert,
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            convert.return_value = [one_page_image()]
            openai_cls.return_value = client

            run(provider.extract(DOCUMENT_ID, STORAGE_PATH))

        openai_cls.assert_called_once_with(api_key="test-key", base_url="https://api.openai.com/v1")
        get_settings.cache_clear()


class TestPromptDemands:
    """ADR-006 Task 1: the prompt demands — not merely mentions — the gaps."""

    def test_system_prompt_demands_the_omitted_fields(self) -> None:
        """confidence, page_number, and evidence_span are mandatory rules."""
        for phrase in ("confidence", "page_number", "evidence_span"):
            assert phrase in SYSTEM_PROMPT
        assert "MUST" in SYSTEM_PROMPT

    def test_system_prompt_allows_multi_word_values(self) -> None:
        """The atomic-value rule is gone — it dropped multi-word values.

        The old rule made the model read an address or a document type
        as "multi-part" and drop it (the Phase 10.5 regression: 21 → 19
        fields). The replacement demands one value as printed, whole.
        """
        assert "atomic" not in SYSTEM_PROMPT
        assert "multi-word" in SYSTEM_PROMPT

    def test_system_prompt_no_longer_demands_row_shape(self) -> None:
        """The row-per-header rule is gone — the normalizer owns row shape.

        Prompt rule 5 made a weak model self-censor the whole table on
        the retry; the normalizer repairs rows instead.
        """
        assert "one cell per column header" not in SYSTEM_PROMPT


class TestTolerantResponseModel:
    """ADR-006 Task 2: mixed-type values validate, then coerce to wire strings."""

    def test_numeric_field_value_is_coerced_to_str(self, pdf_bytes: bytes) -> None:
        """A JSON number in value_text maps onto the wire value as a string."""
        response = {
            **VALID_RESPONSE,
            "fields": [{**VALID_RESPONSE["fields"][0], "value_text": 1086}],
        }
        client = fake_openai_client([json.dumps(response)])
        provider = OpenAIVisionProvider()
        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes") as convert,
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            convert.return_value = [one_page_image()]
            openai_cls.return_value = client

            result = run(provider.extract(DOCUMENT_ID, STORAGE_PATH))

        assert result.fields[0].value == "1086"

    def test_float_field_value_is_coerced_to_str(self, pdf_bytes: bytes) -> None:
        """A JSON float in value_text maps onto the wire value as a string."""
        response = {
            **VALID_RESPONSE,
            "fields": [{**VALID_RESPONSE["fields"][0], "value_text": 17.4}],
        }
        client = fake_openai_client([json.dumps(response)])
        provider = OpenAIVisionProvider()
        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes") as convert,
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            convert.return_value = [one_page_image()]
            openai_cls.return_value = client

            result = run(provider.extract(DOCUMENT_ID, STORAGE_PATH))

        assert result.fields[0].value == "17.4"

    def test_table_cells_are_coerced_to_str(self, pdf_bytes: bytes) -> None:
        """Numeric and null cells map onto the wire rows as strings."""
        response = {
            **VALID_RESPONSE,
            "tables": [
                {
                    **VALID_RESPONSE["tables"][0],
                    "headers": ["SKU", "Price", "Note"],
                    "rows": [[1086, 17.4, None]],
                }
            ],
        }
        client = fake_openai_client([json.dumps(response)])
        provider = OpenAIVisionProvider()
        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes") as convert,
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            convert.return_value = [one_page_image()]
            openai_cls.return_value = client

            result = run(provider.extract(DOCUMENT_ID, STORAGE_PATH))

        assert result.tables[0].rows == [["1086", "17.4", ""]]

    def test_ragged_rows_are_truncated_without_retry(self, pdf_bytes: bytes) -> None:
        """A 3-cell row vs 2 headers is truncated — the table survives, no retry."""
        ragged = {
            **VALID_RESPONSE,
            "tables": [{**VALID_RESPONSE["tables"][0], "rows": [["SKU-1", "10.00", "extra"]]}],
        }
        client = fake_openai_client([json.dumps(ragged)])
        provider = OpenAIVisionProvider()
        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes") as convert,
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            convert.return_value = [one_page_image()]
            openai_cls.return_value = client

            result = run(provider.extract(DOCUMENT_ID, STORAGE_PATH))

        assert client.chat.completions.create.call_count == 1
        assert len(result.tables) == 1
        assert result.tables[0].rows == [["SKU-1", "10.00"]]

    def test_short_rows_are_padded_without_retry(self, pdf_bytes: bytes) -> None:
        """A 1-cell row vs 2 headers is padded — the wire shows the unread cell as ""."""
        short = {
            **VALID_RESPONSE,
            "tables": [{**VALID_RESPONSE["tables"][0], "rows": [["SKU-1"]]}],
        }
        client = fake_openai_client([json.dumps(short)])
        provider = OpenAIVisionProvider()
        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes") as convert,
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            convert.return_value = [one_page_image()]
            openai_cls.return_value = client

            result = run(provider.extract(DOCUMENT_ID, STORAGE_PATH))

        assert client.chat.completions.create.call_count == 1
        assert result.tables[0].rows == [["SKU-1", ""]]


class TestMarkdownFenceStripping:
    """ADR-006 Task 3: fences are markdown chrome, not JSON."""

    def test_strips_json_fence_pair(self) -> None:
        assert _strip_markdown_fences('```json\n{"a": 1}\n```') == '{"a": 1}'

    def test_strips_plain_fence_pair(self) -> None:
        assert _strip_markdown_fences('```\n{"a": 1}\n```') == '{"a": 1}'

    def test_strips_fences_with_surrounding_whitespace(self) -> None:
        assert _strip_markdown_fences('  ```json \n {"a": 1} \n ```  \n') == ' {"a": 1} '

    def test_fence_free_content_is_unchanged(self) -> None:
        assert _strip_markdown_fences('{"a": 1}') == '{"a": 1}'

    def test_fenced_response_succeeds_without_retry(self, pdf_bytes: bytes) -> None:
        """A fenced response validates on the first call — no retry spent."""
        client = fake_openai_client([f"```json\n{json.dumps(VALID_RESPONSE)}\n```"])
        provider = OpenAIVisionProvider()
        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes") as convert,
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            convert.return_value = [one_page_image()]
            openai_cls.return_value = client

            result = run(provider.extract(DOCUMENT_ID, STORAGE_PATH))

        assert client.chat.completions.create.call_count == 1
        assert len(result.fields) == 1


class TestResultMetadataObservability:
    """ADR-006 Task 5: the strategy and retry diagnostics travel with the result."""

    def test_response_format_used_stamped_on_strict_success(self, pdf_bytes: bytes) -> None:
        """The OpenAI path reports the strategy that won: json_schema."""
        client = fake_openai_client([json.dumps(VALID_RESPONSE)])
        provider = OpenAIVisionProvider()
        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes") as convert,
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            convert.return_value = [one_page_image()]
            openai_cls.return_value = client

            result = run(provider.extract(DOCUMENT_ID, STORAGE_PATH))

        assert result.metadata["response_format_used"] == "json_schema"

    def test_response_format_used_stamped_on_plain_strategy(self, pdf_bytes: bytes) -> None:
        """After two 400s the plain-prompt strategy is reported as 'none'."""
        client = fake_openai_client(
            [make_bad_request_error(), make_bad_request_error(), json.dumps(VALID_RESPONSE)]
        )
        provider = OpenAIVisionProvider()
        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes") as convert,
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            convert.return_value = [one_page_image()]
            openai_cls.return_value = client

            result = run(provider.extract(DOCUMENT_ID, STORAGE_PATH))

        assert result.metadata["response_format_used"] == "none"

    def test_retry_diagnostics_stamped_after_successful_retry(self, pdf_bytes: bytes) -> None:
        """A recovered response carries the retry count and sanitized errors."""
        client = fake_openai_client(
            ['{"document_type": "invoice", "fields": "not-a-list"}', json.dumps(VALID_RESPONSE)]
        )
        provider = OpenAIVisionProvider()
        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes") as convert,
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            convert.return_value = [one_page_image()]
            openai_cls.return_value = client

            result = run(provider.extract(DOCUMENT_ID, STORAGE_PATH))

        assert result.metadata["schema_retry_count"] == 1
        errors = result.metadata["last_validation_errors"]
        assert errors[0]["loc"] == ["fields"]
        assert errors[0]["type"] == "list_type"
        assert "msg" in errors[0]

    def test_clean_first_attempt_carries_no_retry_keys(self, pdf_bytes: bytes) -> None:
        """A clean run stamps the strategy but no retry noise."""
        client = fake_openai_client([json.dumps(VALID_RESPONSE)])
        provider = OpenAIVisionProvider()
        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes") as convert,
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            convert.return_value = [one_page_image()]
            openai_cls.return_value = client

            result = run(provider.extract(DOCUMENT_ID, STORAGE_PATH))

        assert result.metadata["response_format_used"] == "json_schema"
        assert "schema_retry_count" not in result.metadata
        assert "last_validation_errors" not in result.metadata


class TestValidationFailureLogging:
    """ADR-006 Task 5: field-level failures logged without document content."""

    def test_validation_failure_logged_with_sanitized_errors(self, pdf_bytes: bytes) -> None:
        """The log carries loc/type/msg — and never the rejected content."""
        client = fake_openai_client(
            ['{"document_type": "invoice", "fields": "not-a-list"}', json.dumps(VALID_RESPONSE)]
        )
        provider = OpenAIVisionProvider()
        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes") as convert,
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            convert.return_value = [one_page_image()]
            openai_cls.return_value = client

            with capture_logs() as logs:
                run(provider.extract(DOCUMENT_ID, STORAGE_PATH))

        failures = [entry for entry in logs if entry["event"] == "vision_schema_validation_failed"]
        assert len(failures) == 1
        assert failures[0]["document_id"] == DOCUMENT_ID
        assert failures[0]["errors"][0]["loc"] == ["fields"]
        assert failures[0]["errors"][0]["type"] == "list_type"
        # NFR-017: the rejected document content must not leak into logs.
        assert "not-a-list" not in json.dumps(logs)


class TestErrorEnvelope:
    """ADR-006 Task 6: exhausted retries raise a structured, sanitized envelope."""

    def test_exhausted_details_carry_validation_samples(self, pdf_bytes: bytes) -> None:
        """The envelope carries count plus the first error's loc/type/msg."""
        client = fake_openai_client(
            [
                '{"document_type": "invoice", "fields": "not-a-list"}',
                '{"document_type": "invoice", "fields": "still-not-a-list"}',
            ]
        )
        provider = OpenAIVisionProvider()
        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes") as convert,
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            convert.return_value = [one_page_image()]
            openai_cls.return_value = client

            with pytest.raises(ExtractionProviderException) as exc_info:
                run(provider.extract(DOCUMENT_ID, STORAGE_PATH))

        details = exc_info.value.details
        assert details["reason"] == "vision_schema_invalid"
        assert details["attempts"] == 2
        assert details["validation_error_count"] == 1
        assert details["sample_error_loc"] == "fields"
        assert details["sample_error_type"] == "list_type"
        assert details["sample_error_msg"]


class TestTableRowNormalization:
    """ADR-006 Amendment A1: ragged rows are repaired, not rejected."""

    def test_normalizer_pads_truncates_and_logs(self) -> None:
        """Direct: ragged rows become rectangular and the mutation is logged."""
        with capture_logs() as logs:
            table = VisionTableResponse(
                table_index=0,
                headers=["A", "B"],
                rows=[["1"], ["1", "2", "3"], ["x", "y"]],
            )

        assert table.rows == [["1", None], ["1", "2"], ["x", "y"]]
        events = [entry for entry in logs if entry["event"] == "vision_table_rows_normalized"]
        assert len(events) == 1
        assert events[0]["table_index"] == 0
        assert events[0]["padded_row_count"] == 1
        assert events[0]["truncated_row_count"] == 1

    def test_rectangular_rows_are_not_logged(self) -> None:
        """Nothing to repair — the normalizer stays silent."""
        with capture_logs() as logs:
            VisionTableResponse(table_index=0, headers=["A", "B"], rows=[["x", "y"]])

        assert not [entry for entry in logs if entry["event"] == "vision_table_rows_normalized"]

    def test_headerless_table_leaves_rows_untouched(self) -> None:
        """No headers → no shape to enforce, and no event."""
        with capture_logs() as logs:
            table = VisionTableResponse(table_index=0, headers=[], rows=[["x", "y"]])

        assert table.rows == [["x", "y"]]
        assert not [entry for entry in logs if entry["event"] == "vision_table_rows_normalized"]


class TestProvenanceEnforcement:
    """ADR-006 Amendment A1: provenance is demanded, not hoped for."""

    def test_provenance_is_required_in_the_json_schema(self) -> None:
        """The schema — embedded in the prompt and sent to strict APIs — demands provenance."""
        schema = VisionFieldResponse.model_json_schema()
        for key in ("confidence", "evidence_span", "page_number"):
            assert key in schema["required"]
        assert schema["properties"]["confidence"]["anyOf"][0]["minimum"] == 0.0
        assert schema["properties"]["confidence"]["anyOf"][0]["maximum"] == 1.0
        assert schema["properties"]["page_number"]["anyOf"][0]["minimum"] == 1

    def test_missing_provenance_keys_fail_validation_then_retry(self, pdf_bytes: bytes) -> None:
        """Omitted keys (not null) are a schema violation: one retry, then success."""
        incomplete_field = {
            key: value
            for key, value in VALID_RESPONSE["fields"][0].items()
            if key not in ("confidence", "evidence_span", "page_number")
        }
        incomplete = {**VALID_RESPONSE, "fields": [incomplete_field]}
        client = fake_openai_client([json.dumps(incomplete), json.dumps(VALID_RESPONSE)])
        provider = OpenAIVisionProvider()
        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes") as convert,
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            convert.return_value = [one_page_image()]
            openai_cls.return_value = client

            result = run(provider.extract(DOCUMENT_ID, STORAGE_PATH))

        assert client.chat.completions.create.call_count == 2
        assert len(result.fields) == 1

    def test_null_provenance_backfills_confidence(self, pdf_bytes: bytes) -> None:
        """Honest nulls parse; a null confidence becomes the routing default."""
        response = {
            **VALID_RESPONSE,
            "fields": [{**VALID_RESPONSE["fields"][0], "confidence": None}],
        }
        client = fake_openai_client([json.dumps(response)])
        provider = OpenAIVisionProvider()
        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes") as convert,
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            convert.return_value = [one_page_image()]
            openai_cls.return_value = client

            result = run(provider.extract(DOCUMENT_ID, STORAGE_PATH))

        assert result.fields[0].confidence == 0.85


class TestQualityGapLogging:
    """ADR-006 Amendment A1: provenance gaps are visible in logs, never fatal."""

    def test_all_default_confidences_log_warning(self, pdf_bytes: bytes) -> None:
        """Every field at the default confidence → one warning, extraction still succeeds."""
        response = {
            **VALID_RESPONSE,
            "fields": [
                {**VALID_RESPONSE["fields"][0], "confidence": 0.85},
                {
                    **VALID_RESPONSE["fields"][0],
                    "field_key": "total_amount",
                    "confidence": 0.85,
                },
            ],
        }
        client = fake_openai_client([json.dumps(response)])
        provider = OpenAIVisionProvider()
        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes") as convert,
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            convert.return_value = [one_page_image()]
            openai_cls.return_value = client

            with capture_logs() as logs:
                result = run(provider.extract(DOCUMENT_ID, STORAGE_PATH))

        assert len(result.fields) == 2
        events = [entry for entry in logs if entry["event"] == "vision_confidence_default_used"]
        assert len(events) == 1
        assert events[0]["document_id"] == DOCUMENT_ID
        assert events[0]["count"] == 2
        assert events[0]["field_keys"] == ["invoice_number", "total_amount"]

    def test_null_page_number_and_evidence_log_warnings(self, pdf_bytes: bytes) -> None:
        """Null page/evidence each log their own warning — the gap is visible."""
        response = {
            **VALID_RESPONSE,
            "fields": [{**VALID_RESPONSE["fields"][0], "page_number": None, "evidence_span": None}],
        }
        client = fake_openai_client([json.dumps(response)])
        provider = OpenAIVisionProvider()
        with (
            patch("app.extraction.openai_vision_provider.get_storage") as get_storage,
            patch("app.extraction.openai_vision_provider.convert_from_bytes") as convert,
            patch("app.extraction.openai_vision_provider.openai.OpenAI") as openai_cls,
        ):
            get_storage.return_value = FakeStorage(pdf_bytes)
            convert.return_value = [one_page_image()]
            openai_cls.return_value = client

            with capture_logs() as logs:
                result = run(provider.extract(DOCUMENT_ID, STORAGE_PATH))

        assert len(result.fields) == 1
        missing_page = [entry for entry in logs if entry["event"] == "vision_page_number_missing"]
        assert len(missing_page) == 1
        assert missing_page[0]["count"] == 1
        missing_evidence = [
            entry for entry in logs if entry["event"] == "vision_evidence_span_missing"
        ]
        assert len(missing_evidence) == 1
        assert missing_evidence[0]["field_keys"] == ["invoice_number"]
