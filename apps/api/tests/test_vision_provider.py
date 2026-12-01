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

from app.config import get_settings
from app.errors import ExtractionProviderException, LLMTimeoutException, RateLimitedException
from app.extraction.factory import get_extraction_provider
# from app.extraction.openai_vision_provider import OpenAIVisionProvider
from app.extraction.openai_vision_provider import OpenAIVisionProvider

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
        client = fake_openai_client(
            [make_rate_limit_error()]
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
