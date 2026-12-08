"""Shared STORM provider contracts and provenance notices."""

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal, Protocol

from app.collectors.base import CollectionError


class StormDataError(CollectionError):
    """A provider payload that cannot be safely normalised."""


@dataclass(frozen=True)
class ProviderNotice:
    provider: str
    name: str
    homepage: str
    attribution: str
    license_name: str
    license_url: str
    documentation_url: str | None = None


NWS_NOTICE = ProviderNotice(
    provider="nws",
    name="NOAA National Weather Service",
    homepage="https://www.weather.gov/",
    attribution="Weather data from the NOAA National Weather Service",
    license_name="Public domain (U.S. Government work)",
    license_url="https://www.weather.gov/disclaimer",
    documentation_url="https://www.weather.gov/documentation/services-web-api",
)

OPEN_METEO_NOTICE = ProviderNotice(
    provider="open_meteo",
    name="Open-Meteo",
    homepage="https://open-meteo.com/",
    attribution="Weather data by Open-Meteo.com",
    license_name="CC BY 4.0",
    license_url="https://open-meteo.com/en/license",
    documentation_url="https://open-meteo.com/en/docs",
)

NOWCOAST_NOTICE = ProviderNotice(
    provider="nowcoast",
    name="NOAA nowCOAST",
    homepage="https://nowcoast.noaa.gov/",
    attribution="Radar imagery from NOAA nowCOAST (MRMS base reflectivity)",
    license_name="Public domain (U.S. Government work)",
    license_url="https://www.noaa.gov/information-technology/open-data-dissemination",
    documentation_url="https://nowcoast.noaa.gov/help/mapservices.shtml",
)

IEM_NOTICE = ProviderNotice(
    provider="iem",
    name="Iowa Environmental Mesonet",
    homepage="https://mesonet.agron.iastate.edu/",
    attribution="Radar imagery from the Iowa Environmental Mesonet, Iowa State University",
    license_name="Iowa State University terms of use",
    license_url="https://mesonet.agron.iastate.edu/disclaimer/",
    documentation_url="https://mesonet.agron.iastate.edu/ogc/",
)

NASA_GIBS_NOTICE = ProviderNotice(
    provider="nasa_gibs",
    name="NASA Global Imagery Browse Services",
    homepage="https://earthdata.nasa.gov/gibs",
    attribution="Satellite imagery from NASA GIBS / NOAA GOES-East ABI",
    license_name="NASA Earthdata open data",
    license_url="https://earthdata.nasa.gov/about/esdis/eso/standards-and-references/data-and-information-policy",
    documentation_url="https://nasa-gibs.github.io/gibs-api-docs/",
)

GEOCODE_NOTICE = ProviderNotice(
    provider="geocoding",
    name="Open-Meteo Geocoding",
    homepage="https://open-meteo.com/en/docs/geocoding-api",
    attribution="Geocoding by Open-Meteo.com, based on GeoNames data",
    license_name="CC BY 4.0",
    license_url="https://open-meteo.com/en/license",
    documentation_url="https://open-meteo.com/en/docs/geocoding-api",
)

NOTICES: dict[str, ProviderNotice] = {
    notice.provider: notice
    for notice in (
        NWS_NOTICE,
        OPEN_METEO_NOTICE,
        NOWCOAST_NOTICE,
        IEM_NOTICE,
        NASA_GIBS_NOTICE,
        GEOCODE_NOTICE,
    )
}


@dataclass(frozen=True)
class GridResolution:
    grid_id: str
    grid_x: int
    grid_y: int
    office: str | None
    forecast_url: str
    forecast_hourly_url: str
    observation_stations_url: str | None
    timezone: str | None
    forecast_zone: str | None
    county_zone: str | None
    fire_weather_zone: str | None
    radar_station: str | None
    relative_location: dict = field(default_factory=dict)


@dataclass(frozen=True)
class StationRecord:
    provider: str
    station_identifier: str
    name: str
    latitude: float
    longitude: float
    timezone: str | None = None
    station_type: str | None = None
    elevation_m: float | None = None
    country: str | None = None
    state: str | None = None
    county: str | None = None
    forecast_zone: str | None = None
    county_zone: str | None = None
    fire_weather_zone: str | None = None
    observation_url: str | None = None
    source_metadata: dict = field(default_factory=dict)


@dataclass(frozen=True)
class ObservationRecord:
    provider: str
    station_identifier: str
    observed_at: datetime
    latitude: float | None = None
    longitude: float | None = None
    text_description: str | None = None
    temperature_c: float | None = None
    dewpoint_c: float | None = None
    relative_humidity_pct: float | None = None
    wind_direction_deg: float | None = None
    wind_speed_kmh: float | None = None
    wind_gust_kmh: float | None = None
    barometric_pressure_hpa: float | None = None
    sea_level_pressure_hpa: float | None = None
    visibility_m: float | None = None
    wind_chill_c: float | None = None
    heat_index_c: float | None = None
    cloud_layers: list = field(default_factory=list)
    source_metadata: dict = field(default_factory=dict)


@dataclass(frozen=True)
class AlertRecord:
    provider: str
    provider_alert_id: str
    event: str
    scope: str
    headline: str | None = None
    description: str | None = None
    instruction: str | None = None
    area_desc: str | None = None
    severity: str | None = None
    certainty: str | None = None
    urgency: str | None = None
    status: str | None = None
    message_type: str | None = None
    category: str | None = None
    response: str | None = None
    sender_name: str | None = None
    issuing_office: str | None = None
    sent_at: datetime | None = None
    effective_at: datetime | None = None
    onset_at: datetime | None = None
    expires_at: datetime | None = None
    ends_at: datetime | None = None
    zones: list = field(default_factory=list)
    zone_refs: list[dict] = field(default_factory=list)
    parameters: dict = field(default_factory=dict)
    geometry: dict | None = None
    references: list[dict] = field(default_factory=list)
    source_url: str | None = None
    source_metadata: dict = field(default_factory=dict)

    @property
    def cancelled(self) -> bool:
        return (self.message_type or "").strip().lower() == "cancel"

    def content_hash(self) -> str:
        """Hash the official alert snapshot, including references and geometry."""
        payload = {
            "provider": self.provider,
            "provider_alert_id": self.provider_alert_id,
            "event": self.event,
            "scope": self.scope,
            "headline": self.headline,
            "description": self.description,
            "instruction": self.instruction,
            "area_desc": self.area_desc,
            "severity": self.severity,
            "certainty": self.certainty,
            "urgency": self.urgency,
            "status": self.status,
            "message_type": self.message_type,
            "category": self.category,
            "response": self.response,
            "sender_name": self.sender_name,
            "issuing_office": self.issuing_office,
            "sent_at": self.sent_at.isoformat() if self.sent_at else None,
            "effective_at": self.effective_at.isoformat()
            if self.effective_at
            else None,
            "onset_at": self.onset_at.isoformat() if self.onset_at else None,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "ends_at": self.ends_at.isoformat() if self.ends_at else None,
            "zones": self.zones,
            "zone_refs": self.zone_refs,
            "parameters": self.parameters,
            "geometry": self.geometry,
            "references": self.references,
            "source_url": self.source_url,
            "source_metadata": self.source_metadata,
        }
        encoded = json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()

    def snapshot(self) -> dict:
        """Return a JSON-safe official snapshot for version history."""
        return {
            "provider": self.provider,
            "provider_alert_id": self.provider_alert_id,
            "event": self.event,
            "scope": self.scope,
            "headline": self.headline,
            "description": self.description,
            "instruction": self.instruction,
            "area_desc": self.area_desc,
            "severity": self.severity,
            "certainty": self.certainty,
            "urgency": self.urgency,
            "status": self.status,
            "message_type": self.message_type,
            "category": self.category,
            "response": self.response,
            "sender_name": self.sender_name,
            "issuing_office": self.issuing_office,
            "sent_at": self.sent_at.isoformat() if self.sent_at else None,
            "effective_at": self.effective_at.isoformat()
            if self.effective_at
            else None,
            "onset_at": self.onset_at.isoformat() if self.onset_at else None,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
            "ends_at": self.ends_at.isoformat() if self.ends_at else None,
            "zones": self.zones,
            "zone_refs": self.zone_refs,
            "parameters": self.parameters,
            "geometry": self.geometry,
            "references": self.references,
            "source_url": self.source_url,
            "source_metadata": self.source_metadata,
        }


@dataclass(frozen=True)
class ZoneRecord:
    provider: str
    zone_id: str
    zone_type: str
    name: str
    state: str | None
    geometry: dict
    source_url: str
    source_metadata: dict = field(default_factory=dict)


@dataclass(frozen=True)
class AlertBatch:
    records: list[AlertRecord]
    invalid_count: int
    ignored_count: int = 0


VALUE_FIELDS = (
    "valid_to",
    "is_daytime",
    "temperature_c",
    "temperature_min_c",
    "temperature_max_c",
    "apparent_temperature_c",
    "relative_humidity_pct",
    "dewpoint_c",
    "precipitation_mm",
    "precipitation_probability_pct",
    "wind_speed_kmh",
    "wind_direction_deg",
    "wind_gust_kmh",
    "pressure_msl_hpa",
    "surface_pressure_hpa",
    "cloud_cover_pct",
    "visibility_m",
    "weather_code",
    "short_forecast",
)


@dataclass(frozen=True)
class ForecastPoint:
    valid_at: datetime
    valid_to: datetime | None = None
    is_daytime: bool | None = None
    temperature_c: float | None = None
    temperature_min_c: float | None = None
    temperature_max_c: float | None = None
    apparent_temperature_c: float | None = None
    relative_humidity_pct: float | None = None
    dewpoint_c: float | None = None
    precipitation_mm: float | None = None
    precipitation_probability_pct: float | None = None
    wind_speed_kmh: float | None = None
    wind_direction_deg: float | None = None
    wind_gust_kmh: float | None = None
    pressure_msl_hpa: float | None = None
    surface_pressure_hpa: float | None = None
    cloud_cover_pct: float | None = None
    visibility_m: float | None = None
    weather_code: int | None = None
    short_forecast: str | None = None
    source_metadata: dict = field(default_factory=dict)

    def storage_values(self) -> dict:
        return {
            "valid_at": self.valid_at,
            **{name: getattr(self, name) for name in VALUE_FIELDS},
            "source_metadata": self.source_metadata,
        }

    def canonical(self) -> dict:
        payload: dict = {"valid_at": self.valid_at.isoformat()}
        for name in VALUE_FIELDS:
            value = getattr(self, name)
            if isinstance(value, float):
                value = round(value, 3)
            elif isinstance(value, datetime):
                value = value.isoformat()
            payload[name] = value
        return payload


@dataclass(frozen=True)
class ForecastSeries:
    provider: str
    product: Literal["hourly", "daily"]
    points: list[ForecastPoint]
    model: str | None = None
    issued_at: datetime | None = None
    source_metadata: dict = field(default_factory=dict)

    @property
    def valid_from(self) -> datetime:
        return min(point.valid_at for point in self.points)

    @property
    def valid_to(self) -> datetime:
        return max(point.valid_to or point.valid_at for point in self.points)

    def content_hash(self) -> str:
        """Deterministic digest of the normalised series, including provenance."""
        payload = {
            "provider": self.provider,
            "product": self.product,
            "model": self.model,
            "issued_at": self.issued_at.isoformat() if self.issued_at else None,
            "points": [point.canonical() for point in self.points],
        }
        encoded = json.dumps(
            payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
        return hashlib.sha256(encoded).hexdigest()


@dataclass(frozen=True)
class RasterProductRecord:
    provider: str
    product: str
    title: str
    crs: str
    image_format: str
    temporal_support: Literal["time_dimension", "latest", "latest_with_archive"]
    attribution: str
    url_template: str
    description: str | None = None
    license_name: str | None = None
    license_url: str | None = None
    homepage: str | None = None
    coverage_min_lon: float | None = None
    coverage_min_lat: float | None = None
    coverage_max_lon: float | None = None
    coverage_max_lat: float | None = None
    source_metadata: dict = field(default_factory=dict)


@dataclass(frozen=True)
class RasterFrameRecord:
    provider: str
    product: str
    frame_time: datetime
    frame_time_source: Literal["provider", "retrieval"]
    crs: str
    image_format: str
    url: str
    attribution: str
    coverage_min_lon: float | None = None
    coverage_min_lat: float | None = None
    coverage_max_lon: float | None = None
    coverage_max_lat: float | None = None
    source_metadata: dict = field(default_factory=dict)


@dataclass(frozen=True)
class RasterCatalog:
    products: list[RasterProductRecord]
    frames: list[RasterFrameRecord]
    invalid_count: int = 0


class RasterProvider(Protocol):
    """Metadata-only raster contract; Phase 5A never downloads imagery."""

    provider: str
    notice: ProviderNotice

    def catalog(self, payload: bytes, retrieved_at: datetime) -> RasterCatalog: ...
