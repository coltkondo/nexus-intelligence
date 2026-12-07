from typing import Annotated

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="NEXUS_", hide_input_in_errors=True, validate_default=True
    )

    db_host: Annotated[str, Field(min_length=1)] = "db"
    db_port: Annotated[int, Field(ge=1, le=65535)] = 5432
    db_name: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,62}$")] = "nexus"
    db_user: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,62}$")] = "nexus_app"
    db_password: Annotated[SecretStr, Field(min_length=24)]
    worker_interval_seconds: Annotated[int, Field(ge=10, le=3600)] = 60
    usgs_enabled: bool = True
    usgs_interval_seconds: Annotated[int, Field(ge=60, le=86400)] = 300
    collector_timeout_seconds: Annotated[float, Field(ge=1, le=10)] = 8
    collector_max_attempts: Annotated[int, Field(ge=1, le=3)] = 3
    allow_manual_collection: bool = False

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.db_user,
            password=self.db_password.get_secret_value(),
            host=self.db_host,
            port=self.db_port,
            database=self.db_name,
        )
