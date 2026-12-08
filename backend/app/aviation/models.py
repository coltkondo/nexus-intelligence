from datetime import datetime

from geoalchemy2 import Geometry, WKBElement
from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Identity,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base


class AirportDataset(Base):
    """Provenance for the bundled or downloaded OurAirports reference extract."""

    __tablename__ = "airport_datasets"

    source: Mapped[str] = mapped_column(String(32), primary_key=True)
    source_url: Mapped[str] = mapped_column(String(255))
    dictionary_url: Mapped[str | None] = mapped_column(String(255))
    license: Mapped[str] = mapped_column(String(64))
    version: Mapped[str] = mapped_column(String(96))
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    airports_sha256: Mapped[str | None] = mapped_column(String(64))
    runways_sha256: Mapped[str | None] = mapped_column(String(64))
    airport_count: Mapped[int] = mapped_column(Integer)
    runway_count: Mapped[int] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Airport(Base):
    __tablename__ = "airports"
    __table_args__ = (
        UniqueConstraint("source_name", "source_id", name="uq_airports_source_id"),
        Index("ix_nexus_airports_location", "location", postgresql_using="gist"),
    )

    icao: Mapped[str] = mapped_column(String(4), primary_key=True)
    iata: Mapped[str | None] = mapped_column(String(3))
    name: Mapped[str] = mapped_column(String(160))
    municipality: Mapped[str | None] = mapped_column(String(96))
    iso_country: Mapped[str] = mapped_column(String(2))
    country: Mapped[str] = mapped_column(String(96))
    iso_region: Mapped[str | None] = mapped_column(String(16))
    location: Mapped[WKBElement] = mapped_column(
        Geometry("POINT", srid=4326, spatial_index=False)
    )
    elevation_m: Mapped[float | None] = mapped_column(Float)
    airport_type: Mapped[str] = mapped_column(String(32))
    timezone: Mapped[str | None] = mapped_column(String(64))
    scheduled_service: Mapped[bool] = mapped_column(Boolean)
    home_link: Mapped[str | None] = mapped_column(String(255))
    wikipedia_link: Mapped[str | None] = mapped_column(String(255))
    source_name: Mapped[str] = mapped_column(String(32))
    source_id: Mapped[str] = mapped_column(String(32))
    dataset_version: Mapped[str] = mapped_column(String(96))
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    enabled: Mapped[bool] = mapped_column(Boolean, server_default="true")


class AirportRunway(Base):
    __tablename__ = "airport_runways"
    __table_args__ = (
        UniqueConstraint(
            "airport_icao", "source_id", name="uq_airport_runways_source_id"
        ),
        Index("ix_nexus_airport_runways_airport", "airport_icao"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    airport_icao: Mapped[str] = mapped_column(
        ForeignKey("nexus.airports.icao", ondelete="CASCADE")
    )
    source_id: Mapped[str] = mapped_column(String(32))
    designation: Mapped[str] = mapped_column(String(12))
    length_m: Mapped[float | None] = mapped_column(Float)
    width_m: Mapped[float | None] = mapped_column(Float)
    surface: Mapped[str | None] = mapped_column(String(32))
    lighted: Mapped[bool] = mapped_column(Boolean)
    closed: Mapped[bool] = mapped_column(Boolean)
    le_ident: Mapped[str | None] = mapped_column(String(8))
    le_latitude: Mapped[float | None] = mapped_column(Float)
    le_longitude: Mapped[float | None] = mapped_column(Float)
    le_elevation_m: Mapped[float | None] = mapped_column(Float)
    le_heading_true_deg: Mapped[float | None] = mapped_column(Float)
    le_displaced_threshold_m: Mapped[float | None] = mapped_column(Float)
    he_ident: Mapped[str | None] = mapped_column(String(8))
    he_latitude: Mapped[float | None] = mapped_column(Float)
    he_longitude: Mapped[float | None] = mapped_column(Float)
    he_elevation_m: Mapped[float | None] = mapped_column(Float)
    he_heading_true_deg: Mapped[float | None] = mapped_column(Float)
    he_displaced_threshold_m: Mapped[float | None] = mapped_column(Float)
    source_name: Mapped[str] = mapped_column(String(32))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AviationWeatherObservation(Base):
    __tablename__ = "aviation_weather_observations"
    __table_args__ = (
        UniqueConstraint(
            "icao",
            "observation_time",
            "report_type",
            name="uq_aviation_weather_observation",
        ),
        Index(
            "ix_nexus_aviation_weather_icao_time",
            "icao",
            "observation_time",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    icao: Mapped[str] = mapped_column(ForeignKey("nexus.airports.icao"))
    provider: Mapped[str] = mapped_column(String(32))
    report_type: Mapped[str] = mapped_column(String(8))
    observation_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    report_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    raw_text: Mapped[str] = mapped_column(Text)
    is_correction: Mapped[bool] = mapped_column(Boolean)
    wind_direction_deg: Mapped[int | None] = mapped_column(Integer)
    wind_speed_kt: Mapped[float | None] = mapped_column(Float)
    wind_gust_kt: Mapped[float | None] = mapped_column(Float)
    wind_variable_from_deg: Mapped[int | None] = mapped_column(Integer)
    wind_variable_to_deg: Mapped[int | None] = mapped_column(Integer)
    visibility_sm: Mapped[float | None] = mapped_column(Float)
    visibility_qualifier: Mapped[str | None] = mapped_column(String(12))
    temperature_c: Mapped[float | None] = mapped_column(Float)
    dewpoint_c: Mapped[float | None] = mapped_column(Float)
    altimeter_hpa: Mapped[float | None] = mapped_column(Float)
    sea_level_pressure_hpa: Mapped[float | None] = mapped_column(Float)
    cloud_layers: Mapped[list] = mapped_column(JSONB)
    ceiling_ft_agl: Mapped[int | None] = mapped_column(Integer)
    vertical_visibility_ft: Mapped[int | None] = mapped_column(Integer)
    weather_phenomena: Mapped[str | None] = mapped_column(String(64))
    flight_category: Mapped[str | None] = mapped_column(String(8))
    flight_category_source: Mapped[str | None] = mapped_column(String(12))
    source_metadata: Mapped[dict] = mapped_column(JSONB)
    normalization_version: Mapped[int] = mapped_column(Integer)


class AviationTaf(Base):
    __tablename__ = "aviation_tafs"
    __table_args__ = (
        UniqueConstraint("icao", "issued_at", name="uq_aviation_taf_issue"),
        Index("ix_nexus_aviation_tafs_icao_issued", "icao", "issued_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    icao: Mapped[str] = mapped_column(ForeignKey("nexus.airports.icao"))
    provider: Mapped[str] = mapped_column(String(32))
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    valid_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    valid_to: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    raw_text: Mapped[str] = mapped_column(Text)
    is_amendment: Mapped[bool] = mapped_column(Boolean)
    is_correction: Mapped[bool] = mapped_column(Boolean)
    is_cancelled: Mapped[bool] = mapped_column(Boolean)
    periods: Mapped[list] = mapped_column(JSONB)
    source_metadata: Mapped[dict] = mapped_column(JSONB)
    normalization_version: Mapped[int] = mapped_column(Integer)


class AviationWeatherState(Base):
    __tablename__ = "aviation_weather_state"

    product: Mapped[str] = mapped_column(String(16), primary_key=True)
    provider: Mapped[str] = mapped_column(String(32))
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_valid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(64))
    consecutive_failures: Mapped[int] = mapped_column(Integer, server_default="0")
    last_station_count: Mapped[int | None] = mapped_column(Integer)
    last_missing_stations: Mapped[list] = mapped_column(JSONB)
    cooldown_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_pruned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AviationWeatherRequest(Base):
    __tablename__ = "aviation_weather_requests"
    __table_args__ = (
        Index(
            "ix_nexus_aviation_weather_requests_time",
            "provider",
            "product",
            "requested_at",
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    provider: Mapped[str] = mapped_column(String(32))
    product: Mapped[str] = mapped_column(String(16))
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
