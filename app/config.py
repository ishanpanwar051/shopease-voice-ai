"""Application configuration loaded safely from environment variables."""

import secrets
from functools import lru_cache
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Settings loaded from .env file and environment variables."""

    # Core application
    app_name: str = "ShopEase AI Voice Agent"
    app_env: str = "development"
    host: str = "0.0.0.0"
    port: int = 8000
    log_level: str = "INFO"

    # Public HTTPS tunnel URL (ngrok / Cloudflare Tunnel) without trailing slash
    public_base_url: str = ""

    # Phase 1 & 2: Twilio Telephony
    twilio_account_sid: str = ""
    twilio_auth_token: str = ""
    twilio_phone_number: str = ""
    human_support_phone_number: str = ""
    twilio_validate_signature: bool = False
    allow_unsigned_webhooks: bool = False
    use_media_streams: bool = False
    trusted_proxy_cidrs: str = "127.0.0.1,::1"

    # Phase 2: Speech-to-Text & Text-to-Speech
    stt_provider: str = "deepgram"
    deepgram_api_key: str = ""
    elevenlabs_api_key: str = ""
    elevenlabs_voice_id: str = "EXAVITQu4vr4xnSDxMaL"
    elevenlabs_model_id: str = "eleven_multilingual_v2"
    max_silence_retries: int = 2
    speech_confidence_threshold: float = 0.45

    # Phase 3: LLM Integration
    llm_provider: str = "gemini"
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.1-flash-lite"
    openai_api_key: str = ""
    openai_model: str = "gpt-4o-mini"

    # Phase 4 & 5: Database, PgBouncer, Read Replicas, Redis & Enterprise Auth
    database_url: str = "sqlite+aiosqlite:///./shopease.db"
    database_read_url: str = ""
    use_pgbouncer: bool = False
    db_pool_size: int = 20
    db_max_overflow: int = 30
    db_statement_timeout_ms: int = 5000
    slow_query_threshold_ms: float = 250.0
    redis_url: str = "redis://localhost:6379/0"
    jwt_secret_key: str = ""
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 15
    access_token_expire_minutes: int = 15
    refresh_token_expire_days: int = 7
    cookie_secure: bool = False
    cookie_samesite: str = "lax"
    google_client_id: str = ""
    google_client_secret: str = ""
    max_failed_logins: int = 5
    lockout_minutes: int = 15
    admin_default_username: str = ""
    admin_default_password: str = ""

    # Phase 6 & 7: CORS, Vector DB, Real-Time Voice & Background Workers
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000"
    rate_limit_requests_per_minute: int = 60
    qdrant_url: str = ""
    qdrant_api_key: str = ""
    livekit_url: str = ""
    livekit_api_key: str = ""
    livekit_api_secret: str = ""
    celery_broker_url: str = ""
    celery_result_backend: str = ""
    s3_bucket: str = ""
    s3_endpoint_url: str = ""
    s3_region: str = "ap-south-1"
    s3_access_key: str = ""
    s3_secret_key: str = ""
    object_storage_dir: str = "storage"
    cache_ttl_seconds: int = 60
    tenant_ai_rpm_limit: int = 120
    tenant_daily_token_budget: int = 250000
    tenant_max_concurrent_calls: int = 25

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @model_validator(mode="after")
    def _ensure_jwt_secret(self) -> "Settings":
        """Generate an ephemeral random secret in development if JWT_SECRET_KEY is empty."""
        if not self.jwt_secret_key.strip():
            if self.app_env.lower() == "production":
                raise ValueError("JWT_SECRET_KEY must be set in production.")
            self.jwt_secret_key = secrets.token_urlsafe(32)
        return self

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS origins."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]

    def has_twilio_credentials(self) -> bool:
        """Return True when Account SID, Auth Token, and Phone Number are all set."""
        return bool(
            self.twilio_account_sid.strip()
            and self.twilio_auth_token.strip()
            and self.twilio_phone_number.strip()
        )

    def should_validate_twilio_signature(self) -> bool:
        """Enforce Twilio webhook signatures when configured or in production with live Twilio credentials."""
        if self.twilio_validate_signature:
            return True
        return (
            self.app_env.lower() == "production"
            and self.has_twilio_credentials()
            and not self.allow_unsigned_webhooks
        )

    def has_stt_credentials(self) -> bool:
        """Return True when the active STT provider has an API key configured."""
        if self.stt_provider.lower() == "whisper":
            return bool(self.openai_api_key.strip())
        return bool(self.deepgram_api_key.strip())

    def has_tts_credentials(self) -> bool:
        """Return True when ElevenLabs API key is configured."""
        return bool(self.elevenlabs_api_key.strip())

    def has_llm_credentials(self) -> bool:
        """Return True when the active LLM provider has an API key configured."""
        if self.llm_provider.lower() == "openai":
            return bool(self.openai_api_key.strip())
        return bool(self.gemini_api_key.strip())

    def has_qdrant_config(self) -> bool:
        """Return True when Qdrant vector database URL is configured."""
        return bool(self.qdrant_url.strip())

    def has_livekit_credentials(self) -> bool:
        """Return True when LiveKit URL, API key, and secret are all set."""
        return bool(
            self.livekit_url.strip()
            and self.livekit_api_key.strip()
            and self.livekit_api_secret.strip()
        )


@lru_cache
def get_settings() -> Settings:
    """Return a cached Settings instance."""
    return Settings()
