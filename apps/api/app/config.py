# docextract-ai/apps/api/app/config.py

"""Application settings loaded from environment variables.

Twelve-Factor app methodology stores configuration in the environment, never in
code or in the repository. That keeps the same build artifact deployable as the
public online demo (EXTRACTION_MODE=mock) and as Local Docker Mode (real
Vision LLM): only the environment changes.

``get_settings`` is cached with :func:`functools.lru_cache` so the environment
is parsed and validated once per process instead of on every request; reads
after the first are a dictionary lookup. The cached getter also means a test
that mutates the environment must clear the cache
(``get_settings.cache_clear()``) to see new values.
"""

from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment-driven application settings.

    Raises:
        ValidationError: If an environment value cannot be parsed into the
            declared field type (for example a non-integer where an integer
            is required).
    """

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    ENVIRONMENT: str = "development"
    APP_VERSION: str = "0.1.0"
    API_V1_STR: str = "/api/v1"
    ALLOWED_ORIGINS: list[str] = ["http://localhost:3000", "http://localhost:3001"]
    LOG_LEVEL: str = "INFO"

    # No default on purpose: a missing DATABASE_URL must fail at startup
    # (fail fast) instead of surfacing as a confusing connection error on
    # the first database-touching request. Alembic reads the same value in
    # alembic/env.py.
    DATABASE_URL: str

    DB_ECHO: bool = False

    # Storage backend selection and bucket names. The provider string is
    # what the factory reads: "supabase" on the hosted demo, "minio" in
    # Local Docker Mode — a configuration change, not a code change.
    STORAGE_PROVIDER: str = "supabase"
    STORAGE_BUCKET: str = "documents"
    MINIO_ENDPOINT: str = "localhost:9000"
    # MINIO_PUBLIC_ENDPOINT solves the Docker networking paradox: the
    # internal endpoint (s3:8333) is used for container-to-container
    # traffic, while the public endpoint (localhost:9000) is strictly
    # for generating browser-facing presigned URLs.
    MINIO_PUBLIC_ENDPOINT: str = "localhost:9000"
    MINIO_ACCESS_KEY: str = ""
    MINIO_SECRET_KEY: str = ""
    MINIO_BUCKET: str = "documents"

    # Upload intake limits (FR-005 to FR-010): size, pages, and the daily
    # quota that backstops the free tier. Defaults match .env.example.
    MAX_UPLOAD_MB: int = 10
    MAX_PAGES: int = 20
    RETENTION_DAYS: int = 7
    MAX_UPLOADS_PER_DAY: int = 10

    # Extraction backend selection. The string is what the extraction
    # factory reads: "mock" on the hosted demo, "light_parser" when cost
    # control matters, "vision" from Phase 10 — a configuration change,
    # not a code change (same seam as STORAGE_PROVIDER).
    EXTRACTION_MODE: str = "mock"

    # Vision LLM settings (Phase 10). Only required when EXTRACTION_MODE=vision.
    # OPENAI_API_KEY is intentionally empty-string default so mock/light_parser
    # modes never fail validation; the model_validator below fails fast when
    # vision mode is selected without a key.
    OPENAI_API_KEY: str = ""
    # OpenAI-compatible endpoint (ADR-005): OpenAI, Groq, OpenRouter, or any
    # other Chat Completions-compatible gateway. Declared explicitly rather
    # than relying on the SDK's implicit OPENAI_BASE_URL environment read,
    # so the value flows through this one reviewed configuration surface.
    OPENAI_BASE_URL: str = "https://api.openai.com/v1"
    OPENAI_VISION_MODEL: str = "gpt-4o"
    OPENAI_TIMEOUT_SECONDS: int = 60
    MAX_VISION_PAGES: int = 5
    VISION_DPI: int = 200

    # Confidence floor for review routing: a field scoring below this
    # value routes its document to needs_review (Phase 7 worker rule;
    # value mirrors .env.example).
    CONFIDENCE_THRESHOLD: float = 0.75

    # Worker runtime (Phase 7). WORKER_ENABLED is the kill switch the
    # runner loop reads; WORKER_POLL_SECONDS is the idle sleep between
    # claim attempts; MAX_JOB_ATTEMPTS caps retries before the job is
    # dead-lettered to FAILED; WORKER_ID stamps leased_by so operators
    # can see which process holds a job.
    WORKER_ENABLED: bool = True
    WORKER_POLL_SECONDS: int = 3
    MAX_JOB_ATTEMPTS: int = 3
    WORKER_ID: str = "worker-1"

    # Pipeline provenance stamped on every job row: what code version
    # produced a result, so a future schema change can tell old rows
    # from new ones (re-extraction decisions depend on it).
    PIPELINE_VERSION: str = "1.0.0"
    SCHEMA_VERSION: str = "1.0.0"

    # Supabase Auth is the hosted JWT issuer: these three fields are what
    # the server needs to verify the tokens it signs. The secret must come
    # from the environment (Supabase dashboard > Settings > API) — never
    # code, never the repository.
    SUPABASE_URL: str
    # Service role key: server-side storage administration (creating
    # signed URLs, reading object info). It bypasses row-level security
    # and must never ship to the frontend; only the API process reads it.
    SUPABASE_SERVICE_ROLE_KEY: str = ""
    SUPABASE_JWT_SECRET: str
    # If empty, the issuer defaults to SUPABASE_URL + "/auth/v1" (the
    # GoTrue endpoint Supabase puts in the token's iss claim).
    JWT_ISSUER: str = ""

    @model_validator(mode="after")
    def _check_vision_requires_key(self) -> "Settings":
        """Fail fast when vision mode lacks its OpenAI credential.

        A vision-mode process without a key would otherwise boot, accept
        uploads, and fail on the first extraction with a 401 the worker
        retries uselessly — worse than refusing to start. Mock and
        light_parser modes are unaffected (empty-key default).
        """
        if self.EXTRACTION_MODE == "vision" and not self.OPENAI_API_KEY:
            raise ValueError(
                "OPENAI_API_KEY is required when EXTRACTION_MODE=vision. "
                "Set it in your environment or .env file."
            )
        return self

    @property
    def jwt_issuer(self) -> str:
        """Return the JWT issuer URL, defaulting to SUPABASE_URL + /auth/v1."""
        return self.JWT_ISSUER or f"{self.SUPABASE_URL}/auth/v1"

    @property
    def jwt_jwks_url(self) -> str:
        """Return the JWKS endpoint URL, defaulting to SUPABASE_URL + /.well-known/jwks.json."""
        return f"{self.SUPABASE_URL}/auth/v1/.well-known/jwks.json"

    @property
    def is_production(self) -> bool:
        """Return True when the app runs with production settings applied."""
        return self.ENVIRONMENT == "production"


@lru_cache
def get_settings() -> Settings:
    """Return the process-wide cached Settings instance."""
    return Settings()
