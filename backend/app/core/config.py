from functools import lru_cache
from typing import List
from pydantic import field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from app.core.recall_security import (
    DEFAULT_ALLOWED_RECALL_DOMAINS,
    parse_allowed_recall_domains,
    validate_recall_url,
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Prodexa"
    APP_ENV: str = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"

    SECRET_KEY: str = "dev-insecure-change-me-in-production-min-32-chars"
    ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 120

    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173"

    DATABASE_URL: str = "sqlite:///./prodexa_dev.db"

    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"
    ENABLE_EASYOCR: bool = True

    CLOUDINARY_CLOUD_NAME: str = ""
    CLOUDINARY_API_KEY: str = ""
    CLOUDINARY_API_SECRET: str = ""
    CLOUDINARY_FOLDER: str = "prodexa/documents"
    MAX_UPLOAD_SIZE_MB: int = 10
    LOCAL_UPLOAD_DIR: str = "uploads"

    RECALL_API_URL: str = ""
    RECALL_API_KEY: str = ""
    RECALL_SOURCE_NAME: str = "Configured Official Recall Feed"
    RECALL_ALLOWED_DOMAINS: str = ",".join(DEFAULT_ALLOWED_RECALL_DOMAINS)

    SEED_DEMO_DATA: bool = False
    DEMO_USER_PASSWORD: str = "DemoUser@123"
    DEMO_ADMIN_PASSWORD: str = "AdminProdexa@123"

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]

    @property
    def max_upload_bytes(self) -> int:
        return self.MAX_UPLOAD_SIZE_MB * 1024 * 1024

    @property
    def cloudinary_configured(self) -> bool:
        return bool(
            self.CLOUDINARY_CLOUD_NAME
            and self.CLOUDINARY_API_KEY
            and self.CLOUDINARY_API_SECRET
        )

    @property
    def gemini_configured(self) -> bool:
        key = (self.GEMINI_API_KEY or "").strip()
        if not key or key.upper() in {"YOUR_API_KEY_HERE", "YOUR_GEMINI_API_KEY", "CHANGEME"}:
            return False
        return True

    @property
    def recall_allowed_domains_list(self) -> tuple[str, ...]:
        return parse_allowed_recall_domains(self.RECALL_ALLOWED_DOMAINS)

    @property
    def recall_configured(self) -> bool:
        raw = (self.RECALL_API_URL or "").strip()
        if not raw:
            return False
        ok, _, _ = validate_recall_url(
            raw,
            allowed_domains=self.recall_allowed_domains_list,
            resolve_dns=False,
        )
        return ok

    @field_validator("DATABASE_URL")
    @classmethod
    def normalize_database_url(cls, v: str) -> str:
        raw = (v or "").strip()
        if raw.startswith("postgres://"):
            return "postgresql+psycopg://" + raw[len("postgres://"):]
        if raw.startswith("postgresql://"):
            return "postgresql+psycopg://" + raw[len("postgresql://"):]
        return raw

    @field_validator("SECRET_KEY")
    @classmethod
    def check_secret_key(cls, v: str) -> str:
        if not v or len(v) < 16:
            raise ValueError("SECRET_KEY must be at least 16 characters")
        return v

    @model_validator(mode="after")
    def validate_production_settings(self):
        if (self.APP_ENV or "").strip().lower() == "production":
            insecure_defaults = {
                "dev-insecure-change-me-in-production-min-32-chars",
                "change-this-to-a-long-random-secret-key-min-32-chars",
            }
            if self.SECRET_KEY in insecure_defaults or len(self.SECRET_KEY) < 32:
                raise ValueError(
                    "In production (APP_ENV=production), SECRET_KEY must be a unique secret of at least 32 characters."
                )
            if self.DEBUG:
                raise ValueError("DEBUG must be false when APP_ENV=production.")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
