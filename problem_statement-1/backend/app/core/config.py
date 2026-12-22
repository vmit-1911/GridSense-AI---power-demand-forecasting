from functools import lru_cache
from pathlib import Path
from typing import List, Optional
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    APP_NAME: str = "GridSense AI"
    APP_VERSION: str = "0.1.0"
    APP_ENV: str = "development"
    API_V1_PREFIX: str = "/api/v1"

    # Configurable dataset location (Parquet files remain outside PostgreSQL)
    DATASET_DIR: str = "./data/parquet"
    DATASET_MANIFEST_URL: Optional[str] = (
        "https://app.ideascore.online/api/public/downloads/m/"
        "eyJvIjoicGFuaWl0IiwiZiI6ImRzOmRsXzA2ZjljNjViMzNiNCIsInAiOiJmZWVkIiwiZSI6MTc5ODUxNjY2NCwicyI6ImRzbTphcHBsX2MxYzllMDhhY2FjNzpvZGlzaGEtZW5lcmd5LWlubm92YXRpb24taGFja2F0aG9uLTIwMjc6ZGxfMDZmOWM2NWIzM2I0OjAifQ."
        "xruXFRjwTy65_gb0vGQnfLlOQjpA1Kv19imZ1lBQyiM"
    )

    # PostgreSQL configuration via environment variables
    POSTGRES_HOST: Optional[str] = None
    POSTGRES_PORT: int = 5432
    POSTGRES_DB: Optional[str] = None
    POSTGRES_USER: Optional[str] = None
    POSTGRES_PASSWORD: Optional[str] = None
    DATABASE_URL: Optional[str] = None

    CORS_ORIGINS: List[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def resolved_database_url(self) -> Optional[str]:
        if self.DATABASE_URL:
            return self.DATABASE_URL
        if (
            self.POSTGRES_HOST
            and self.POSTGRES_DB
            and self.POSTGRES_USER
            and self.POSTGRES_PASSWORD
        ):
            return (
                f"postgresql+psycopg2://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
                f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
            )
        return None

    @property
    def dataset_path(self) -> Path:
        return Path(self.DATASET_DIR).resolve()


@lru_cache
def get_settings() -> Settings:
    return Settings()
