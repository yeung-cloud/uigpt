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
    public_mode: bool = Field(False, alias="VEYLO_COMMERCIAL")
    admin_email: str = Field("", alias="VEYLO_ADMIN_EMAIL")
    master_key: str = Field("", alias="VEYLO_MASTER_KEY", repr=False)
    mail_host: str = Field("", alias="VEYLO_MAIL_HOST")
    mail_user: str = Field("", alias="VEYLO_MAIL_USER")
    mail_from: str = Field("", alias="VEYLO_MAIL_FROM")
    mail_password: str = Field("", alias="VEYLO_MAIL_PASSWORD", repr=False)
    mail_port: int = Field(465, alias="VEYLO_MAIL_PORT")
    cos_region: str = Field("", alias="VEYLO_COS_REGION")
    cos_bucket: str = Field("", alias="VEYLO_COS_BUCKET")
    cos_id: str = Field("", alias="VEYLO_COS_ID", repr=False)
    cos_key: str = Field("", alias="VEYLO_COS_KEY", repr=False)
    target: str = Field("", alias="VEYLO_TARGET")
    output_limit: int = 0

    @property
    def commercial(self) -> bool:
        return self.public_mode or self.env != "development"

    jwt_secret: str = Field(default="dev-insecure-jwt-secret-change-in-prod-32bytes", alias="VEYLO_JWT_SECRET")
    jwt_expire_minutes: int = Field(default=1440, alias="VEYLO_JWT_EXPIRE_MINUTES")

    database_url: str = Field(
        default="sqlite+aiosqlite:///./veylo_dev.db",
        alias="VEYLO_DATABASE_URL",
    )
    redis_url: str = Field(default="redis://127.0.0.1:6379/0", alias="VEYLO_REDIS_URL")

    historical_local_dir: str = Field("", alias="VEYLO_HISTORICAL_LOCAL_DIR")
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
