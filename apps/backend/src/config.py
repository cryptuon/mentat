"""Application configuration using pydantic-settings."""
from functools import lru_cache
from typing import Literal

from pydantic import Field, PostgresDsn, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_DEV_SECRET_KEY = "dev-secret-key-change-in-production-use-openssl-rand-hex-32"


class Settings(BaseSettings):
    """Application settings with environment variable support."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_name: str = "Mentat Protocol API"
    app_version: str = "0.1.0"
    environment: Literal["development", "staging", "production"] = "development"
    debug: bool = Field(default=True)
    api_v1_prefix: str = "/api/v1"

    # Server
    host: str = "0.0.0.0"
    port: int = 8000
    reload: bool = True

    # Database
    database_url: PostgresDsn = Field(
        default="postgresql://postgres:postgres@localhost:5432/mentat_dev"
    )

    # Redis
    redis_url: str = "redis://localhost:6379/0"
    redis_max_connections: int = 10

    # Security
    secret_key: str = Field(default=DEFAULT_DEV_SECRET_KEY)
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24 * 7  # 7 days
    wallet_challenge_domain: str = "mentat.cryptuon.com"
    wallet_challenge_ttl_seconds: int = Field(default=300, gt=0, le=3600)

    # Wallet-only login currently trusts the submitted wallet address because
    # signature verification is not implemented yet. Leave unset to allow it
    # only when ENVIRONMENT=development; never enable it on a shared deployment.
    allow_unverified_wallet_login: bool | None = None

    # CORS
    cors_origins: list[str] = Field(
        default=[
            "http://localhost:5173",  # Vue dev server
            "http://localhost:3000",  # Alternative frontend
            "http://127.0.0.1:5173",
            "http://127.0.0.1:3000",
        ]
    )

    # AI Services
    openai_api_key: str | None = None
    anthropic_api_key: str | None = None

    # Solana
    solana_rpc_url: str = "https://api.devnet.solana.com"
    solana_ws_url: str = "wss://api.devnet.solana.com"

    # Proof Service
    proof_service_url: str = "http://localhost:8001"

    # Rate Limiting
    rate_limit_per_minute: int = 60

    @property
    def wallet_login_without_signature_allowed(self) -> bool:
        """Whether wallet-address-only login (no signature check) is permitted."""
        if self.allow_unverified_wallet_login is not None:
            return self.allow_unverified_wallet_login
        return self.environment == "development"

    @model_validator(mode="after")
    def _reject_insecure_non_dev_settings(self) -> "Settings":
        if self.environment != "development":
            if self.secret_key == DEFAULT_DEV_SECRET_KEY or len(self.secret_key) < 32:
                raise ValueError(
                    "SECRET_KEY must be set to a random value of at least 32 characters "
                    "outside development (e.g. `openssl rand -hex 32`)."
                )
            if self.allow_unverified_wallet_login:
                raise ValueError(
                    "ALLOW_UNVERIFIED_WALLET_LOGIN cannot be enabled outside development."
                )
        return self


@lru_cache
def get_settings() -> Settings:
    """Cached settings instance."""
    return Settings()
