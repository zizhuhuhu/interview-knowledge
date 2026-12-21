from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

BACKEND_DIR = Path(__file__).resolve().parents[1]
PROJECT_DIR = BACKEND_DIR.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(PROJECT_DIR / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        hide_input_in_errors=True,
    )

    mysql_host: str = "127.0.0.1"
    mysql_port: int = Field(default=3307, ge=1, le=65535)
    mysql_database: str = "interview_knowledge"
    mysql_user: str = "interview_app"
    mysql_password: SecretStr = Field(min_length=1)
    neo4j_uri: str = "bolt://127.0.0.1:7687"
    neo4j_user: str = "neo4j"
    neo4j_database: str = "neo4j"
    neo4j_password: SecretStr = Field(min_length=8)
    jwt_secret: SecretStr = Field(default="", repr=False)
    jwt_access_minutes: int = Field(default=15, ge=1, le=1440)
    jwt_refresh_days: int = Field(default=7, ge=1, le=30)
    auth_cookie_secure: bool = False  # Local HTTP only; enable for HTTPS deployment.
    smtp_host: str = ""
    smtp_port: int = Field(default=465, ge=1, le=65535)
    smtp_user: str = ""
    smtp_password: SecretStr = Field(default="", repr=False)
    smtp_from: str = ""
    local_mailbox: bool = False
    minio_endpoint: str = ""
    minio_root_user: str = ""
    minio_root_password: SecretStr = Field(default="", repr=False)
    minio_secure: bool = False
    minio_knowledge_bucket: str = "zhixu-knowledge"
    minio_resume_bucket: str = "zhixu-resumes"
    minio_avatar_bucket: str = "zhixu-avatars"
    jwt_issuer: str = "zhixu-api"
    jwt_audience: str = "zhixu-admin"
    allowed_origins: list[str] = [
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://127.0.0.1:8000",
    ]
    upload_dir: Path = PROJECT_DIR / "data" / "uploads"
    request_temp_dir: Path = PROJECT_DIR / ".cache" / "http-upload"
    worker_enabled: bool = True
    learning_enabled: bool = True
    learning_generation_enabled: bool = True
    learning_poll_seconds: float = Field(default=2.0, ge=0.2, le=60)
    learning_concurrency: int = Field(default=3, ge=1, le=6)
    learning_lease_seconds: int = Field(default=300, ge=30, le=3600)
    learning_max_attempts: int = Field(default=3, ge=1, le=10)
    learning_batch_limit: int = Field(default=20, ge=1, le=200)
    learning_reference_enabled: bool = False
    learning_planning_enabled: bool = True
    # "learning.v1" keeps item-level generation; "learning.v2" writes whole-dimension articles.
    learning_schema: str = "learning.v2"

    # OpenAI-compatible chat endpoint. Extraction stays off until all three are set.
    llm_base_url: str = ""
    llm_api_key: SecretStr = Field(default="", repr=False)
    llm_model: str = ""
    llm_timeout_seconds: int = Field(default=120, ge=5, le=600)
    llm_max_segments: int = Field(default=400, ge=1, le=400)
    llm_max_concepts: int = Field(default=40, ge=1, le=300)
    llm_max_prompt_chars: int = Field(default=24_000, ge=4_000, le=200_000)
    llm_max_chunks: int = Field(default=20, ge=1, le=200)
    llm_max_tokens: int = Field(default=16_384, ge=256, le=131072)
    llm_json_mode: bool = True
    # Semantic expansion from core concepts. Relations produced here are inferred
    # from concept definitions rather than quoted from a sentence and are tagged
    # with origin=EXPAND before automatic graph ingestion.
    llm_expansion_enabled: bool = True
    llm_expansion_depth: int = Field(default=2, ge=1, le=3)
    llm_expansion_seeds: int = Field(default=20, ge=1, le=100)
    llm_expansion_max_relations: int = Field(default=80, ge=1, le=300)
    llm_expansion_seed_importance: float = Field(default=0.75, ge=0, le=1)
    # DeepSeek defaults to thinking and ignores temperature there. "auto" omits the
    # field so other providers are not sent an unknown parameter.
    llm_thinking: str = "auto"

    @property
    def llm_configured(self) -> bool:
        return bool(
            self.llm_base_url.strip()
            and self.llm_api_key.get_secret_value().strip()
            and self.llm_model.strip()
        )

    @property
    def mysql_url(self) -> URL:
        # URL.create handles special characters without manual string escaping.
        return URL.create(
            "mysql+pymysql",
            username=self.mysql_user,
            password=self.mysql_password.get_secret_value(),
            host=self.mysql_host,
            port=self.mysql_port,
            database=self.mysql_database,
            query={"charset": "utf8mb4"},
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
