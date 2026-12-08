import json
from typing import Annotated

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy import URL

from app.skyline_config import DEFAULT_REGIONS, RegionConfig
from app.storm.config import (
    DEFAULT_ALERT_AREAS,
    DEFAULT_LOCATIONS,
    DEFAULT_STATIONS,
    DEFAULT_USER_AGENT,
    StormLocationConfig,
    parse_alert_areas,
    parse_locations,
)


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
    skyline_enabled: bool = False
    skyline_regions: Annotated[
        list[RegionConfig], NoDecode, Field(min_length=1, max_length=8)
    ] = DEFAULT_REGIONS
    skyline_interval_seconds: Annotated[int, Field(ge=120, le=86400)] = 600
    skyline_daily_budget: Annotated[int, Field(ge=1, le=450)] = 350
    skyline_retention_days: Annotated[int, Field(ge=1, le=30)] = 7
    skyline_api_key: SecretStr = SecretStr("")
    airports: Annotated[list[str], NoDecode, Field(min_length=1, max_length=12)] = [
        "KDCA",
        "KIAD",
        "KBWI",
        "KATL",
    ]
    aviation_weather_enabled: bool = True
    aviation_metar_interval_seconds: Annotated[int, Field(ge=300, le=86400)] = 600
    aviation_taf_interval_seconds: Annotated[int, Field(ge=600, le=86400)] = 1800
    aviation_metar_lookback_hours: Annotated[int, Field(ge=1, le=12)] = 2
    aviation_metar_retention_days: Annotated[int, Field(ge=1, le=90)] = 30
    aviation_taf_retention_days: Annotated[int, Field(ge=1, le=90)] = 14
    aviation_metar_recent_minutes: Annotated[int, Field(ge=10, le=360)] = 75
    aviation_metar_stale_minutes: Annotated[int, Field(ge=15, le=720)] = 120
    aviation_weather_daily_budget: Annotated[int, Field(ge=1, le=2000)] = 500
    aviation_weather_min_request_seconds: Annotated[int, Field(ge=1, le=3600)] = 30
    aviation_weather_timeout_seconds: Annotated[float, Field(ge=3, le=30)] = 15
    storm_enabled: bool = True
    storm_nws_enabled: bool = True
    storm_open_meteo_enabled: bool = True
    storm_raster_enabled: bool = True
    storm_alert_interval_seconds: Annotated[int, Field(ge=120, le=3600)] = 180
    storm_observation_interval_seconds: Annotated[int, Field(ge=300, le=3600)] = 600
    storm_forecast_interval_seconds: Annotated[int, Field(ge=300, le=21600)] = 1800
    storm_station_metadata_interval_seconds: Annotated[
        int, Field(ge=3600, le=604800)
    ] = 86400
    storm_raster_interval_seconds: Annotated[int, Field(ge=120, le=3600)] = 300
    storm_grid_refresh_days: Annotated[int, Field(ge=1, le=60)] = 14
    storm_timeout_seconds: Annotated[float, Field(ge=3, le=30)] = 12
    storm_stations: Annotated[
        list[str], NoDecode, Field(min_length=1, max_length=12)
    ] = DEFAULT_STATIONS
    storm_alert_areas: Annotated[
        list[str], NoDecode, Field(min_length=1, max_length=20)
    ] = DEFAULT_ALERT_AREAS
    storm_locations: Annotated[
        list[StormLocationConfig], NoDecode, Field(min_length=1, max_length=8)
    ] = DEFAULT_LOCATIONS
    storm_forecast_hours: Annotated[int, Field(ge=6, le=168)] = 72
    storm_forecast_days: Annotated[int, Field(ge=1, le=16)] = 7
    storm_observation_retention_days: Annotated[int, Field(ge=1, le=90)] = 30
    storm_forecast_retention_days: Annotated[int, Field(ge=1, le=90)] = 14
    storm_alert_retention_days: Annotated[int, Field(ge=1, le=365)] = 180
    storm_provider_log_retention_days: Annotated[int, Field(ge=1, le=90)] = 14
    storm_zone_fetch_limit: Annotated[int, Field(ge=1, le=100)] = 24
    storm_raster_retention_hours: Annotated[int, Field(ge=6, le=168)] = 48
    storm_raster_frame_limit: Annotated[int, Field(ge=1, le=120)] = 36
    storm_nws_daily_budget: Annotated[int, Field(ge=1, le=10000)] = 2000
    storm_saved_location_limit: Annotated[int, Field(ge=1, le=50)] = 20
    storm_open_meteo_daily_budget: Annotated[int, Field(ge=1, le=10000)] = 1500
    storm_raster_daily_budget: Annotated[int, Field(ge=1, le=10000)] = 2000
    storm_atmosphere_enabled: bool = True
    storm_atmosphere_cache_seconds: Annotated[int, Field(ge=60, le=3600)] = 600
    storm_atmosphere_stale_seconds: Annotated[int, Field(ge=600, le=86400)] = 21600
    storm_atmosphere_forecast_hours: Annotated[int, Field(ge=6, le=72)] = 24
    storm_atmosphere_max_bytes: Annotated[int, Field(ge=1_000_000, le=16_000_000)] = (
        8_000_000
    )
    storm_atmosphere_satellite_cache_seconds: Annotated[int, Field(ge=60, le=3600)] = (
        300
    )
    storm_atmosphere_satellite_frame_count: Annotated[int, Field(ge=1, le=48)] = 24
    storm_open_meteo_model: Annotated[str, Field(pattern=r"^[a-z0-9_,-]{1,64}$")] = (
        "best_match"
    )
    storm_user_agent: Annotated[str, Field(min_length=20, max_length=200)] = (
        DEFAULT_USER_AGENT
    )

    @field_validator("airports", mode="before")
    @classmethod
    def parse_airports(cls, value: object) -> object:
        if isinstance(value, str):
            cleaned = value.strip()
            if cleaned.startswith("["):
                try:
                    decoded = json.loads(cleaned)
                except (ValueError, RecursionError) as error:
                    raise ValueError(
                        "Airport identifiers must be valid JSON"
                    ) from error
                if not isinstance(decoded, list):
                    raise ValueError("Airport identifiers must be a JSON list")
                value = decoded
            else:
                value = [part.strip() for part in value.split(",") if part.strip()]
        if isinstance(value, list):
            return [str(code).strip().upper() for code in value]
        return value

    @field_validator("skyline_regions", mode="before")
    @classmethod
    def parse_skyline_regions(cls, value: object) -> object:
        """Treat an omitted or empty Compose variable as the documented defaults."""
        if value is None or (isinstance(value, str) and not value.strip()):
            return DEFAULT_REGIONS
        if isinstance(value, str):
            try:
                decoded = json.loads(value)
            except (ValueError, RecursionError) as error:
                raise ValueError("Monitoring regions must be valid JSON") from error
            if not isinstance(decoded, list):
                raise ValueError("Monitoring regions must be a JSON list")
            return decoded
        return value

    @field_validator("storm_locations", mode="before")
    @classmethod
    def parse_storm_locations(cls, value: object) -> object:
        return parse_locations(value)

    @field_validator("storm_alert_areas", mode="before")
    @classmethod
    def parse_storm_alert_areas(cls, value: object) -> object:
        return parse_alert_areas(value)

    @field_validator("storm_stations", mode="before")
    @classmethod
    def parse_storm_stations(cls, value: object) -> object:
        if value is None or (isinstance(value, str) and not value.strip()):
            return DEFAULT_STATIONS
        if isinstance(value, str):
            cleaned = value.strip()
            if cleaned.startswith("["):
                try:
                    decoded = json.loads(cleaned)
                except (ValueError, RecursionError) as error:
                    raise ValueError("Storm stations must be valid JSON") from error
                if not isinstance(decoded, list):
                    raise ValueError("Storm stations must be a JSON list")
                value = decoded
            else:
                value = [part.strip() for part in cleaned.split(",") if part.strip()]
        if isinstance(value, list):
            return [str(code).strip().upper() for code in value]
        return value

    @field_validator("storm_stations")
    @classmethod
    def valid_storm_stations(cls, codes: list[str]) -> list[str]:
        if len(set(codes)) != len(codes):
            raise ValueError("Storm station identifiers must be unique")
        if any(not 3 <= len(code) <= 16 or not code.isalnum() for code in codes):
            raise ValueError("Storm stations must be 3-16 alphanumerics")
        return codes

    @field_validator("storm_alert_areas")
    @classmethod
    def valid_storm_alert_areas(cls, areas: list[str]) -> list[str]:
        normalized = [area.strip().upper() for area in areas]
        if len(set(normalized)) != len(normalized):
            raise ValueError("Storm alert areas must be unique")
        if any(not 2 <= len(area) <= 8 or not area.isalnum() for area in normalized):
            raise ValueError("Storm alert areas must be 2-8 alphanumerics")
        return normalized

    @field_validator("storm_locations")
    @classmethod
    def unique_storm_locations(
        cls, configured: list[StormLocationConfig]
    ) -> list[StormLocationConfig]:
        if len({location.slug for location in configured}) != len(configured):
            raise ValueError("Storm location slugs must be unique")
        return configured

    @field_validator("storm_user_agent")
    @classmethod
    def valid_storm_user_agent(cls, value: str) -> str:
        if any(not 32 <= ord(character) <= 126 for character in value):
            raise ValueError("Storm User-Agent must be printable ASCII")
        if not value.startswith("NEXUS"):
            raise ValueError("Storm User-Agent must identify NEXUS Intelligence")
        return value

    @field_validator("airports")
    @classmethod
    def valid_airports(cls, codes: list[str]) -> list[str]:
        if len(set(codes)) != len(codes):
            raise ValueError("Airport identifiers must be unique")
        if any(len(code) != 4 or not code.isalnum() for code in codes):
            raise ValueError("Airport identifiers must be four alphanumerics")
        return codes

    @model_validator(mode="after")
    def ordered_freshness(self):
        if self.aviation_metar_recent_minutes >= self.aviation_metar_stale_minutes:
            raise ValueError(
                "aviation_metar_recent_minutes must be less than "
                "aviation_metar_stale_minutes"
            )
        return self

    @field_validator("skyline_regions")
    @classmethod
    def unique_regions(cls, regions: list[RegionConfig]) -> list[RegionConfig]:
        if len({region.slug for region in regions}) != len(regions):
            raise ValueError("Monitoring region slugs must be unique")
        return regions

    @field_validator("skyline_api_key")
    @classmethod
    def valid_api_key(cls, key: SecretStr) -> SecretStr:
        value = key.get_secret_value()
        if len(value) > 256 or any(
            not 33 <= ord(character) <= 126 for character in value
        ):
            raise ValueError("Skyline key must contain printable non-space ASCII")
        return key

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
