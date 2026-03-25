"""Application configuration via pydantic-settings."""
from __future__ import annotations
import json
from functools import lru_cache
from typing import List, Optional
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8",
                                       case_sensitive=False, extra="ignore")
    # Core
    neuroshell_env:       str = "development"
    neuroshell_secret_key:str = "dev-secret-change-me-use-openssl-rand-hex-32"
    neuroshell_log_level: str = "INFO"
    neuroshell_secret_key_previous: str = ""  # Set during key rotation window
    # Database
    database_url:         str = "postgresql+asyncpg://neuroshell:neuroshell@localhost:5432/neuroshell"
    database_pool_size:   int = 10
    database_max_overflow:int = 20
    # Redis
    redis_url:            str = "redis://localhost:6379/0"
    celery_broker_url:    str = "redis://localhost:6379/1"
    celery_result_backend:str = "redis://localhost:6379/2"
    # AI
    anthropic_api_key:    str = ""
    ai_model:             str = "claude-sonnet-4-20250514"
    ai_max_tokens:        int = 2048
    ai_timeout_seconds:   int = 30
    # Auth / JWT
    jwt_secret_key:       str = "dev-jwt-secret"
    jwt_algorithm:        str = "HS256"
    jwt_access_token_expire_minutes:  int = 60
    jwt_refresh_token_expire_days:    int = 30
    # Microsoft
    microsoft_client_id:    str = ""
    microsoft_client_secret:str = ""
    microsoft_tenant_id:    str = "common"
    microsoft_redirect_uri: str = "http://localhost:8000/api/v1/auth/microsoft/callback"
    # Stripe
    stripe_secret_key:      str = ""
    stripe_publishable_key: str = ""
    stripe_webhook_secret:  str = ""
    # Razorpay
    razorpay_key_id:        str = ""
    razorpay_key_secret:    str = ""
    razorpay_webhook_secret:str = ""
    # API
    api_host:               str = "0.0.0.0"
    api_port:               int = 8000
    api_workers:            int = 4
    api_cors_origins_raw:   str = Field(
        default='["http://localhost:3000","http://localhost:8000"]',
        alias="API_CORS_ORIGINS")
    # Safety
    pbac_enabled:              bool  = True
    neuropause_enabled:        bool  = True
    neuropause_delay_seconds:  float = 3.0
    ilp_slow_threshold_seconds:float = 10.0
    require_confirm_destructive:bool = True
    # Cloud
    cloud_mode:    bool = False
    cloud_api_url: str  = "https://api.neuroshell.io"
    cloud_api_key: str  = ""

    @property
    def api_cors_origins(self) -> List[str]:
        try:
            return json.loads(self.api_cors_origins_raw)
        except Exception:
            return ["http://localhost:8000"]

    @property
    def is_production(self) -> bool:
        return self.neuroshell_env == "production"

    @property
    def is_development(self) -> bool:
        return self.neuroshell_env == "development"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
