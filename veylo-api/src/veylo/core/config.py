from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: str = Field(default="development", alias="VEYLO_ENV")
    jwt_secret: str = Field(default="dev-insecure-jwt-secret-change-in-prod-32bytes", alias="VEYLO_JWT_SECRET")
    jwt_expire_minutes: int = Field(default=1440, alias="VEYLO_JWT_EXPIRE_MINUTES")

    database_url: str = Field(
        default="sqlite+aiosqlite:///./veylo_dev.db",
        alias="VEYLO_DATABASE_URL",
    )
    redis_url: str = Field(default="redis://127.0.0.1:6379/0", alias="VEYLO_REDIS_URL")

    storage_provider: str = Field(default="local", alias="VEYLO_STORAGE_PROVIDER")
    storage_local_dir: str = Field(default="./local_storage", alias="VEYLO_STORAGE_LOCAL_DIR")

    openai_api_key: str = Field(default="", alias="OPENAI_API_KEY")
    openai_base_url: str = Field(default="https://api.openai.com/v1", alias="OPENAI_BASE_URL")
    default_model: str = Field(default="gpt-4.1", alias="VEYLO_DEFAULT_MODEL")

    dashscope_api_key: str = Field(default="", alias="DASHSCOPE_API_KEY")
    dashscope_base_url: str = Field(
        default="https://dashscope.aliyuncs.com/compatible-mode/v1",
        alias="DASHSCOPE_BASE_URL",
    )

    apiyi_api_key: str = Field(default="", alias="APIYI_API_KEY")
    apiyi_base_url: str = Field(default="https://api.apiyi.com/v1", alias="APIYI_BASE_URL")

    search_provider: str = Field(default="none", alias="VEYLO_SEARCH_PROVIDER")
    bocha_api_key: str = Field(default="", alias="BOCHA_API_KEY")
    tavily_api_key: str = Field(default="", alias="TAVILY_API_KEY")

    initial_credits: int = Field(default=1000, alias="VEYLO_INITIAL_CREDITS")
    max_turn_steps: int = Field(default=12, alias="VEYLO_MAX_TURN_STEPS")
    compact_char_threshold: int = Field(default=24000, alias="VEYLO_COMPACT_CHAR_THRESHOLD")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
