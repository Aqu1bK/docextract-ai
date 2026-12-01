"""Config validation tests for the Phase 10 vision mode gate (Phase 10).

The fail-fast contract: ``Settings()`` must refuse to build when
``EXTRACTION_MODE=vision`` lacks ``OPENAI_API_KEY``, and must build
happily in mock and light_parser modes with no key at all. Without the
gate, a vision-mode deployment would boot, accept uploads, and fail on
the first extraction with a 401 the worker retries uselessly.
"""

import pytest
from pydantic import ValidationError

from app.config import Settings, get_settings


@pytest.fixture(autouse=True)
def clear_settings_cache() -> None:
    """Drop any cached Settings so each test builds from its own env.

    ``get_settings`` is lru_cached process-wide; without the clear, the
    first test's environment would answer every later test's questions.
    """
    get_settings.cache_clear()


class TestVisionModeRequiresKey:
    """vision without a key must fail at Settings construction."""

    def test_vision_mode_requires_key(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("EXTRACTION_MODE", "vision")
        monkeypatch.setenv("OPENAI_API_KEY", "")
        with pytest.raises(ValidationError, match="OPENAI_API_KEY"):
            Settings()

    def test_mock_mode_does_not_require_key(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("EXTRACTION_MODE", "mock")
        monkeypatch.setenv("OPENAI_API_KEY", "")
        settings = Settings()
        assert settings.EXTRACTION_MODE == "mock"
        assert settings.OPENAI_API_KEY == ""

    def test_light_parser_mode_does_not_require_key(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("EXTRACTION_MODE", "light_parser")
        monkeypatch.setenv("OPENAI_API_KEY", "")
        settings = Settings()
        assert settings.EXTRACTION_MODE == "light_parser"
