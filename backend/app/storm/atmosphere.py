"""Bounded atmospheric fields and GOES-East satellite tiles.

The free Open-Meteo API is a point-forecast service. Phase 5E samples it on a
small, explicit viewport lattice and never presents the result as a high-
resolution global raster. Satellite imagery is a provider-rendered GIBS WMTS
product; the browser uses only the bounded local proxy.

The field cache is process-local. Satellite tiles also have a bounded on-disk
cache so a restart does not discard immutable provider imagery. Neither cache
creates a second ingestion schedule, database or background worker.
"""

from __future__ import annotations

import hashlib
import json
import math
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal
from urllib.parse import urlencode

import httpx
from pydantic import BaseModel, ConfigDict

from app.config import Settings
from app.storm import tiles
from app.storm.http import SyncFetchError, fetch_sync_bounded
from app.storm.protection import (
    ATMOSPHERE_GUARD,
    SATELLITE_GUARD,
    ProviderGuardError,
)
from app.storm.providers.base import NOTICES, ProviderNotice

FORECAST_HOST = "api.open-meteo.com"
FORECAST_PATH = "/v1/forecast"
MODEL = "ecmwf_ifs025"
MODEL_RESOLUTION_DEG = 0.25
FIELD_FETCH_CONCURRENCY = 2
FIELD_FETCH_SEMAPHORE = threading.BoundedSemaphore(FIELD_FETCH_CONCURRENCY)
FORECAST_VARIABLES = {
    "temperature": "temperature_2m",
    "relative_humidity": "relative_humidity_2m",
    "precipitation": "precipitation",
    "cloud_cover": "cloud_cover",
    "pressure_msl": "pressure_msl",
    "surface_pressure": "surface_pressure",
    "wind_speed": "wind_speed_10m",
    "wind_direction": "wind_direction_10m",
    "wind_gusts": "wind_gusts_10m",
}
PROVIDER_VARIABLES = ",".join(FORECAST_VARIABLES.values())
EXPECTED_UNITS = {
    "temperature_2m": "°C",
    "relative_humidity_2m": "%",
    "precipitation": "mm",
    "cloud_cover": "%",
    "pressure_msl": "hPa",
    "surface_pressure": "hPa",
    "wind_speed_10m": "m/s",
    "wind_direction_10m": "°",
    "wind_gusts_10m": "m/s",
}
GRID_BASE = {"low": 7, "balanced": 11, "high": 15}
MAX_LON_SPAN = 120.0
MAX_LAT_SPAN = 70.0
FIELD_CACHE_ENTRIES = 16
FIELD_MAX_BYTES = 8 * 1024 * 1024
SAT_HOST = "gibs.earthdata.nasa.gov"
SAT_TILE_MAX_BYTES = 2 * 1024 * 1024
SAT_CACHE_ENTRIES = 512
SAT_CACHE_TTL_SECONDS = 6 * 60 * 60
SAT_CACHE_MAX_BYTES = 64 * 1024 * 1024
SAT_TILE_CONCURRENCY = 4
SAT_TILE_SEMAPHORE = threading.BoundedSemaphore(SAT_TILE_CONCURRENCY)
SAT_DISK_CACHE_MAX_BYTES = 128 * 1024 * 1024
SAT_DISK_CACHE_MAX_FILES = 512
SAT_DISK_CACHE_DIR = Path(tempfile.gettempdir()) / "nexus-atmosphere-satellite"
SAT_DISK_CACHE_LOCK = threading.Lock()
SATELLITE_KEY_LOCKS: dict[str, threading.Lock] = {}
SATELLITE_KEY_LOCKS_LOCK = threading.Lock()
SAT_HISTORY_DAYS = 7


class AtmosphereUnavailable(Exception):
    """A bounded atmospheric provider request cannot be served."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class AtmosphereSource(BaseModel):
    provider: str
    name: str
    homepage: str
    attribution: str
    license_name: str
    license_url: str
    documentation_url: str | None = None


class AtmosphereIssue(BaseModel):
    provider: str
    product: str
    code: str
    message: str


class LegendStop(BaseModel):
    value: float
    label: str
    color: str


class AtmosphereLegend(BaseModel):
    title: str
    unit: str
    stops: list[LegendStop]
    note: str


class AtmosphereLayer(BaseModel):
    id: str
    name: str
    kind: Literal["vector", "scalar", "raster"]
    provider: str
    product: str
    variable: str | None
    units: str
    coverage: dict[str, float] | None
    coverage_label: str
    spatial_resolution: str
    source_resolution_deg: float | None
    night_usable: bool | None = None
    classification: Literal["forecast", "satellite_observation"]
    time_control: Literal["forecast_hour", "satellite_frame"]
    legend: AtmosphereLegend | None
    default_opacity: float
    available: bool
    caveat: str


class AtmosphereLayersResponse(BaseModel):
    generated_at: datetime
    state: Literal["ok", "degraded", "unavailable"]
    items: list[AtmosphereLayer]
    sources: list[AtmosphereSource]
    issues: list[AtmosphereIssue]


class AtmosphereSample(BaseModel):
    model_config = ConfigDict(extra="forbid")

    latitude: float
    longitude: float
    elevation_m: float | None
    values: dict[str, list[float | None]]


class AtmosphereField(BaseModel):
    model_config = ConfigDict(extra="forbid")

    generated_at: datetime
    fetched_at: datetime
    state: Literal["ok", "degraded", "unavailable"]
    stale: bool
    cached: bool
    provider: str
    product: str
    model: str
    classification: Literal["forecast"]
    issued_at: datetime | None
    time_basis: str
    forecast_hours: int
    bbox: list[float]
    nx: int
    ny: int
    sample_count: int
    source_resolution_deg: float
    spacing_lon_deg: float
    spacing_lat_deg: float
    valid_times: list[datetime]
    samples: list[AtmosphereSample]
    source: AtmosphereSource
    issues: list[AtmosphereIssue]
    caveat: str


class SatelliteProduct(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    provider: str
    product: str
    classification: Literal["satellite_observation"]
    coverage_label: str
    spatial_resolution: str
    max_zoom: int
    temporal_support: str
    night_usable: bool
    attribution: str
    state: Literal["ok", "degraded", "unavailable"]
    latest_time: datetime | None
    frames: list[datetime]
    issues: list[AtmosphereIssue]


class SatelliteResponse(BaseModel):
    generated_at: datetime
    fetched_at: datetime
    state: Literal["ok", "degraded", "unavailable"]
    cached: bool
    products: list[SatelliteProduct]
    source: AtmosphereSource
    issues: list[AtmosphereIssue]
    caveat: str


def _source(provider: str) -> AtmosphereSource:
    notice: ProviderNotice = NOTICES[provider]
    return AtmosphereSource.model_validate(notice, from_attributes=True)


def _legend(
    title: str,
    unit: str,
    stops: list[tuple[float, str, str]],
    note: str,
) -> AtmosphereLegend:
    return AtmosphereLegend(
        title=title,
        unit=unit,
        stops=[
            LegendStop(value=value, label=label, color=color)
            for value, label, color in stops
        ],
        note=note,
    )


_SPEED = _legend(
    "Wind speed",
    "m/s",
    [
        (0, "0", "#6f8ca8"),
        (3, "3", "#4fb6c9"),
        (7, "7", "#6dd47e"),
        (12, "12", "#f2cf5b"),
        (18, "18", "#ef8b48"),
        (25, "25+", "#d94b56"),
    ],
    "10 m model wind · meteorological direction is FROM, vectors point TO",
)
_TEMP = _legend(
    "2 m temperature",
    "°C",
    [
        (-40, "−40", "#3b2b82"),
        (-20, "−20", "#3563b8"),
        (-10, "−10", "#4da8d8"),
        (0, "0", "#9bd8c8"),
        (10, "10", "#e8db75"),
        (20, "20", "#f0a04b"),
        (30, "30", "#d9534f"),
        (40, "40+", "#8f2d3b"),
    ],
    "Sampled model field; interpolated between lattice points for display",
)
_MSL = _legend(
    "Mean sea-level pressure",
    "hPa",
    [
        (980, "980", "#3f4f9a"),
        (992, "992", "#4c8fc4"),
        (1004, "1004", "#8cc8bd"),
        (1012, "1012", "#d9d68a"),
        (1020, "1020", "#e4ad64"),
        (1032, "1032", "#c56b5d"),
        (1044, "1044+", "#7e3d60"),
    ],
    "Contours, where shown, are derived from the sampled field",
)
_SURFACE = _legend(
    "Surface pressure",
    "hPa",
    [
        (800, "800", "#3f4f9a"),
        (860, "860", "#4c8fc4"),
        (920, "920", "#8cc8bd"),
        (980, "980", "#d9d68a"),
        (1020, "1020", "#e4ad64"),
        (1060, "1060+", "#c56b5d"),
    ],
    "Distinct from mean sea-level pressure; not adjusted to sea level",
)
_PRECIP = _legend(
    "Hourly precipitation",
    "mm",
    [
        (0, "0", "#324b63"),
        (0.2, "0.2", "#4e99b7"),
        (1, "1", "#5bc47b"),
        (3, "3", "#ebd35d"),
        (8, "8", "#e68b4b"),
        (16, "16+", "#c94c68"),
    ],
    "Model precipitation accumulated during the valid hour; not radar reflectivity",
)
_CLOUD = _legend(
    "Cloud cover",
    "%",
    [
        (0, "0", "#1c3448"),
        (25, "25", "#3a617a"),
        (50, "50", "#708c96"),
        (75, "75", "#b0b9b2"),
        (100, "100", "#e2e5df"),
    ],
    "Model cloud fraction at 2 m; not satellite imagery",
)
_HUMIDITY = _legend(
    "Relative humidity",
    "%",
    [
        (0, "0", "#7b572f"),
        (25, "25", "#c49a58"),
        (50, "50", "#9dc4a1"),
        (75, "75", "#54a6b4"),
        (100, "100", "#2f5f9e"),
    ],
    "Model relative humidity at 2 m",
)
_GUST = _legend(
    "Wind gusts",
    "m/s",
    [
        (0, "0", "#6f8ca8"),
        (5, "5", "#4fb6c9"),
        (10, "10", "#6dd47e"),
        (17, "17", "#f2cf5b"),
        (25, "25", "#ef8b48"),
        (35, "35+", "#d94b56"),
    ],
    "Model gust speed at 10 m; not a measured gust",
)

MODEL_COVERAGE = {"west": -180.0, "south": -85.0, "east": 180.0, "north": 85.0}
MODEL_CAVEAT = (
    "Genuine ECMWF IFS 0.25° point forecasts sampled on the displayed lattice. "
    "Values between lattice points are interpolated for visualization only; "
    "this is not a provider raster grid or station observation."
)

MODEL_LAYERS = [
    AtmosphereLayer(
        id="wind",
        name="Wind vectors",
        kind="vector",
        provider="open_meteo",
        product=MODEL,
        variable="wind_speed",
        units="m/s",
        coverage=MODEL_COVERAGE,
        coverage_label="Global model coverage",
        spatial_resolution="0.25° source grid; bounded viewport lattice",
        source_resolution_deg=MODEL_RESOLUTION_DEG,
        classification="forecast",
        time_control="forecast_hour",
        legend=_SPEED,
        default_opacity=0.9,
        available=True,
        caveat=MODEL_CAVEAT,
    ),
    AtmosphereLayer(
        id="temperature",
        name="2 m temperature",
        kind="scalar",
        provider="open_meteo",
        product=MODEL,
        variable="temperature",
        units="°C",
        coverage=MODEL_COVERAGE,
        coverage_label="Global model coverage",
        spatial_resolution="0.25° source grid; bounded viewport lattice",
        source_resolution_deg=MODEL_RESOLUTION_DEG,
        classification="forecast",
        time_control="forecast_hour",
        legend=_TEMP,
        default_opacity=0.38,
        available=True,
        caveat=MODEL_CAVEAT,
    ),
    AtmosphereLayer(
        id="pressure_msl",
        name="Mean sea-level pressure",
        kind="scalar",
        provider="open_meteo",
        product=MODEL,
        variable="pressure_msl",
        units="hPa",
        coverage=MODEL_COVERAGE,
        coverage_label="Global model coverage",
        spatial_resolution="0.25° source grid; bounded viewport lattice",
        source_resolution_deg=MODEL_RESOLUTION_DEG,
        classification="forecast",
        time_control="forecast_hour",
        legend=_MSL,
        default_opacity=0.4,
        available=True,
        caveat=MODEL_CAVEAT,
    ),
    AtmosphereLayer(
        id="surface_pressure",
        name="Surface pressure",
        kind="scalar",
        provider="open_meteo",
        product=MODEL,
        variable="surface_pressure",
        units="hPa",
        coverage=MODEL_COVERAGE,
        coverage_label="Global model coverage",
        spatial_resolution="0.25° source grid; bounded viewport lattice",
        source_resolution_deg=MODEL_RESOLUTION_DEG,
        classification="forecast",
        time_control="forecast_hour",
        legend=_SURFACE,
        default_opacity=0.38,
        available=True,
        caveat=MODEL_CAVEAT,
    ),
    AtmosphereLayer(
        id="precipitation",
        name="Precipitation",
        kind="scalar",
        provider="open_meteo",
        product=MODEL,
        variable="precipitation",
        units="mm",
        coverage=MODEL_COVERAGE,
        coverage_label="Global model coverage",
        spatial_resolution="0.25° source grid; bounded viewport lattice",
        source_resolution_deg=MODEL_RESOLUTION_DEG,
        classification="forecast",
        time_control="forecast_hour",
        legend=_PRECIP,
        default_opacity=0.42,
        available=True,
        caveat=MODEL_CAVEAT,
    ),
    AtmosphereLayer(
        id="cloud_cover",
        name="Cloud cover",
        kind="scalar",
        provider="open_meteo",
        product=MODEL,
        variable="cloud_cover",
        units="%",
        coverage=MODEL_COVERAGE,
        coverage_label="Global model coverage",
        spatial_resolution="0.25° source grid; bounded viewport lattice",
        source_resolution_deg=MODEL_RESOLUTION_DEG,
        classification="forecast",
        time_control="forecast_hour",
        legend=_CLOUD,
        default_opacity=0.34,
        available=True,
        caveat=MODEL_CAVEAT,
    ),
    AtmosphereLayer(
        id="humidity",
        name="Relative humidity",
        kind="scalar",
        provider="open_meteo",
        product=MODEL,
        variable="relative_humidity",
        units="%",
        coverage=MODEL_COVERAGE,
        coverage_label="Global model coverage",
        spatial_resolution="0.25° source grid; bounded viewport lattice",
        source_resolution_deg=MODEL_RESOLUTION_DEG,
        classification="forecast",
        time_control="forecast_hour",
        legend=_HUMIDITY,
        default_opacity=0.34,
        available=True,
        caveat=MODEL_CAVEAT,
    ),
    AtmosphereLayer(
        id="wind_gusts",
        name="Wind gusts",
        kind="scalar",
        provider="open_meteo",
        product=MODEL,
        variable="wind_gusts",
        units="m/s",
        coverage=MODEL_COVERAGE,
        coverage_label="Global model coverage",
        spatial_resolution="0.25° source grid; bounded viewport lattice",
        source_resolution_deg=MODEL_RESOLUTION_DEG,
        classification="forecast",
        time_control="forecast_hour",
        legend=_GUST,
        default_opacity=0.38,
        available=True,
        caveat=MODEL_CAVEAT,
    ),
]


@dataclass(frozen=True)
class SatelliteDefinition:
    id: str
    name: str
    product: str
    tile_matrix_set: str
    max_zoom: int
    resolution: str
    night_usable: bool


SATELLITE_DEFINITIONS = [
    SatelliteDefinition(
        id="geocolor",
        name="GOES-East GeoColor",
        product="GOES-East_ABI_GeoColor",
        tile_matrix_set="GoogleMapsCompatible_Level7",
        max_zoom=7,
        resolution="~1 km imagery",
        night_usable=True,
    ),
    SatelliteDefinition(
        id="clean_ir",
        name="GOES-East clean infrared (Band 13)",
        product="GOES-East_ABI_Band13_Clean_Infrared",
        tile_matrix_set="GoogleMapsCompatible_Level6",
        max_zoom=6,
        resolution="~2 km imagery",
        night_usable=True,
    ),
    SatelliteDefinition(
        id="visible",
        name="GOES-East visible (Band 2)",
        product="GOES-East_ABI_Band2_Red_Visible_1km",
        tile_matrix_set="GoogleMapsCompatible_Level7",
        max_zoom=7,
        resolution="~1 km imagery",
        night_usable=False,
    ),
]

SATELLITE_LAYERS = [
    AtmosphereLayer(
        id=f"satellite_{item.id}",
        name=item.name,
        kind="raster",
        provider="nasa_gibs",
        product=item.product,
        variable=None,
        units="imagery",
        coverage=None,
        coverage_label="GOES-East full disk / Americas and Atlantic",
        spatial_resolution=item.resolution,
        source_resolution_deg=None,
        night_usable=item.night_usable,
        classification="satellite_observation",
        time_control="satellite_frame",
        legend=None,
        default_opacity=0.62,
        available=True,
        caveat=(
            "Georeferenced GOES-East satellite imagery from NASA GIBS; not "
            "precipitation radar. Provider latency means the latest image is delayed."
            + (
                " Visible imagery is daylight-only and is not useful at night."
                if not item.night_usable
                else ""
            )
        ),
    )
    for item in SATELLITE_DEFINITIONS
]


def all_layers() -> list[AtmosphereLayer]:
    return [*MODEL_LAYERS, *SATELLITE_LAYERS]


def layer_registry(now: datetime | None = None) -> AtmosphereLayersResponse:
    generated = now or datetime.now(UTC)
    return AtmosphereLayersResponse(
        generated_at=generated,
        state="ok" if MODEL_LAYERS and SATELLITE_LAYERS else "unavailable",
        items=all_layers(),
        sources=[_source("open_meteo"), _source("nasa_gibs")],
        issues=[],
    )


def _finite(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _time(value: object) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = f"{text[:-1]}+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    try:
        return parsed.astimezone(UTC)
    except ValueError, OverflowError:
        return None


def parse_time(value: object) -> datetime | None:
    """Parse a provider timestamp without accepting a naive local time."""
    return _time(value)


def parse_bbox(value: str) -> tuple[float, float, float, float]:
    parts = value.split(",")
    if len(parts) != 4:
        raise ValueError("bbox must be west,south,east,north")
    try:
        west, south, east, north = (float(part) for part in parts)
    except ValueError as error:
        raise ValueError("bbox must contain finite numbers") from error
    if not all(math.isfinite(number) for number in (west, south, east, north)):
        raise ValueError("bbox must contain finite numbers")
    if not -180 <= west <= 180 or not -180 <= east <= 180:
        raise ValueError("bbox longitude is outside WGS84")
    if not -85 <= south <= 85 or not -85 <= north <= 85:
        raise ValueError("bbox latitude is outside the sampled model coverage")
    if west >= east:
        raise ValueError("bbox must not cross the antimeridian")
    if south >= north:
        raise ValueError("bbox south must be below north")
    if east - west > MAX_LON_SPAN or north - south > MAX_LAT_SPAN:
        raise ValueError("bbox is larger than the bounded field request")
    if east - west < 0.5 or north - south < 0.5:
        raise ValueError("bbox is too small for a sampled field")
    return west, south, east, north


def _shape(bbox: tuple[float, float, float, float], quality: str) -> tuple[int, int]:
    west, south, east, north = bbox
    base = GRID_BASE[quality]
    mid_latitude = (south + north) / 2
    width = (east - west) * max(0.2, math.cos(math.radians(mid_latitude)))
    height = north - south
    aspect = width / height
    if aspect >= 1:
        nx = base
        ny = min(base, max(3, round(base / aspect)))
    else:
        ny = base
        nx = min(base, max(3, round(base * aspect)))
    return nx, ny


def sample_lattice(
    bbox: tuple[float, float, float, float], quality: str
) -> tuple[list[float], list[float]]:
    nx, ny = _shape(bbox, quality)
    west, south, east, north = bbox
    if nx <= 1 or ny <= 1:
        raise ValueError("invalid sample lattice")
    return (
        [west + index * (east - west) / (nx - 1) for index in range(nx)],
        [south + index * (north - south) / (ny - 1) for index in range(ny)],
    )


def build_field_url(
    bbox: tuple[float, float, float, float],
    quality: str,
    *,
    forecast_hours: int,
) -> str:
    longitudes, latitudes = sample_lattice(bbox, quality)
    params = {
        "latitude": ",".join(f"{value:.4f}" for value in latitudes for _ in longitudes),
        "longitude": ",".join(
            f"{value:.4f}" for _ in latitudes for value in longitudes
        ),
        "hourly": PROVIDER_VARIABLES,
        "forecast_hours": forecast_hours,
        "models": MODEL,
        "timezone": "UTC",
        "temperature_unit": "celsius",
        "wind_speed_unit": "ms",
        "precipitation_unit": "mm",
    }
    return f"https://{FORECAST_HOST}{FORECAST_PATH}?{urlencode(params)}"


def _sample_values(
    item: dict, index: int, times: list[datetime], variable: str
) -> list[float | None]:
    hourly = item.get("hourly")
    if not isinstance(hourly, dict):
        raise AtmosphereUnavailable("unexpected_schema")
    raw = hourly.get(FORECAST_VARIABLES[variable])
    if not isinstance(raw, list) or len(raw) != len(times):
        raise AtmosphereUnavailable("unexpected_schema")
    values = [_finite(value) for value in raw]
    return [_range_value(variable, value) for value in values]


def _range_value(variable: str, value: float | None) -> float | None:
    if value is None:
        return None
    if variable == "temperature" and not -100 <= value <= 70:
        return None
    if variable in {"pressure_msl", "surface_pressure"} and not 800 <= value <= 1100:
        return None
    if variable in {"relative_humidity", "cloud_cover"} and not 0 <= value <= 100:
        return None
    if variable == "precipitation" and not 0 <= value <= 500:
        return None
    if variable in {"wind_speed", "wind_gusts"} and not 0 <= value <= 150:
        return None
    if variable == "wind_direction" and not 0 <= value <= 360:
        return None
    return value


def normalize_field(
    payload: object,
    bbox: tuple[float, float, float, float],
    quality: str,
    *,
    fetched_at: datetime | None = None,
) -> AtmosphereField:
    if not isinstance(payload, list) or not payload:
        raise AtmosphereUnavailable("unexpected_schema")
    longitudes, latitudes = sample_lattice(bbox, quality)
    expected = len(longitudes) * len(latitudes)
    if len(payload) != expected:
        raise AtmosphereUnavailable("unexpected_sample_count")
    first = payload[0]
    if not isinstance(first, dict) or not isinstance(first.get("hourly"), dict):
        raise AtmosphereUnavailable("unexpected_schema")
    units = first.get("hourly_units")
    if not isinstance(units, dict):
        raise AtmosphereUnavailable("unexpected_units")
    for _variable, provider_name in FORECAST_VARIABLES.items():
        if units.get(provider_name) != EXPECTED_UNITS[provider_name]:
            raise AtmosphereUnavailable("unexpected_units")
    raw_times = first["hourly"].get("time")
    if not isinstance(raw_times, list) or not raw_times:
        raise AtmosphereUnavailable("empty_forecast")
    valid_times = [_time(value) for value in raw_times]
    if any(value is None for value in valid_times):
        raise AtmosphereUnavailable("invalid_valid_time")
    times = [value for value in valid_times if value is not None]
    samples: list[AtmosphereSample] = []
    for index, item in enumerate(payload):
        if not isinstance(item, dict):
            raise AtmosphereUnavailable("unexpected_schema")
        latitude = _finite(item.get("latitude"))
        longitude = _finite(item.get("longitude"))
        if latitude is None or longitude is None:
            raise AtmosphereUnavailable("invalid_sample_position")
        hourly = item.get("hourly")
        if not isinstance(hourly, dict):
            raise AtmosphereUnavailable("unexpected_schema")
        for provider_name in FORECAST_VARIABLES.values():
            series = hourly.get(provider_name)
            if not isinstance(series, list) or len(series) != len(times):
                raise AtmosphereUnavailable("unexpected_schema")
        values = {
            variable: _sample_values(item, index, times, variable)
            for variable in FORECAST_VARIABLES
        }
        elevation = _finite(item.get("elevation"))
        samples.append(
            AtmosphereSample(
                latitude=latitude,
                longitude=longitude,
                elevation_m=elevation,
                values=values,
            )
        )
    fetched = fetched_at or datetime.now(UTC)
    return AtmosphereField(
        generated_at=fetched,
        fetched_at=fetched,
        state="ok",
        stale=False,
        cached=False,
        provider="open_meteo",
        product=MODEL,
        model=MODEL,
        classification="forecast",
        issued_at=None,
        time_basis="forecast_valid_time",
        forecast_hours=len(times),
        bbox=list(bbox),
        nx=len(longitudes),
        ny=len(latitudes),
        sample_count=len(samples),
        source_resolution_deg=MODEL_RESOLUTION_DEG,
        spacing_lon_deg=(bbox[2] - bbox[0]) / (len(longitudes) - 1),
        spacing_lat_deg=(bbox[3] - bbox[1]) / (len(latitudes) - 1),
        valid_times=times,
        samples=samples,
        source=_source("open_meteo"),
        issues=[],
        caveat=MODEL_CAVEAT,
    )


@dataclass
class _FieldEntry:
    field: AtmosphereField
    fetched_at: datetime
    expires_at: datetime


_field_cache: dict[str, _FieldEntry] = {}
_field_cache_lock = threading.Lock()
_field_key_locks: dict[str, threading.Lock] = {}


def _field_key(
    bbox: tuple[float, float, float, float], quality: str, hours: int
) -> str:
    return f"{bbox[0]:.3f},{bbox[1]:.3f},{bbox[2]:.3f},{bbox[3]:.3f}|{quality}|{hours}"


def _field_lock(key: str) -> threading.Lock:
    with _field_cache_lock:
        return _field_key_locks.setdefault(key, threading.Lock())


def clear_caches() -> None:
    with _field_cache_lock:
        _field_cache.clear()
        _field_key_locks.clear()
    SATELLITE_CACHE.clear()


def _cached_field(
    entry: _FieldEntry, *, now: datetime, stale: bool, issue: AtmosphereIssue | None
) -> AtmosphereField:
    return entry.field.model_copy(
        update={
            "generated_at": now,
            "state": "degraded" if stale else entry.field.state,
            "stale": stale,
            "cached": True,
            "issues": [issue] if issue is not None else entry.field.issues,
        }
    )


def _fetch_field_json(
    url: str,
    *,
    settings: Settings,
    client: httpx.Client | None = None,
) -> object:
    owns_client = client is None
    active = client or httpx.Client(follow_redirects=False, trust_env=False)
    try:
        with FIELD_FETCH_SEMAPHORE:
            try:
                with ATMOSPHERE_GUARD.slot():
                    result = fetch_sync_bounded(
                        active,
                        url,
                        timeout=settings.storm_timeout_seconds,
                        headers={
                            "User-Agent": settings.storm_user_agent,
                            "Accept": "application/json",
                        },
                        max_bytes=settings.storm_atmosphere_max_bytes,
                        allowed_hosts=frozenset({FORECAST_HOST}),
                        expected_content_type="application/json",
                    )
            except ProviderGuardError as error:
                raise AtmosphereUnavailable(error.code) from error
    except SyncFetchError as error:
        ATMOSPHERE_GUARD.penalty(error)
        raise AtmosphereUnavailable(str(error)) from error
    finally:
        if owns_client:
            active.close()
    try:
        return json.loads(result.body)
    except (ValueError, RecursionError) as error:
        raise AtmosphereUnavailable("invalid_json") from error


def fetch_field(
    bbox: tuple[float, float, float, float],
    quality: str,
    *,
    settings: Settings,
    now: datetime | None = None,
    client: httpx.Client | None = None,
) -> AtmosphereField:
    if quality not in GRID_BASE:
        raise ValueError("quality must be low, balanced or high")
    generated = now or datetime.now(UTC)
    hours = settings.storm_atmosphere_forecast_hours
    key = _field_key(bbox, quality, hours)
    with _field_cache_lock:
        existing = _field_cache.get(key)
    if existing is not None and existing.expires_at > generated:
        return _cached_field(existing, now=generated, stale=False, issue=None)
    with _field_lock(key):
        with _field_cache_lock:
            existing = _field_cache.get(key)
        if existing is not None and existing.expires_at > generated:
            return _cached_field(existing, now=generated, stale=False, issue=None)
        url = build_field_url(bbox, quality, forecast_hours=hours)
        try:
            payload = _fetch_field_json(url, settings=settings, client=client)
            field = normalize_field(payload, bbox, quality, fetched_at=generated)
        except AtmosphereUnavailable as error:
            if (
                existing is not None
                and existing.fetched_at
                + timedelta(seconds=settings.storm_atmosphere_stale_seconds)
                > generated
            ):
                issue = AtmosphereIssue(
                    provider="open_meteo",
                    product=MODEL,
                    code=error.code,
                    message="The latest field refresh failed; the previous sampled field is shown with its original timestamp.",
                )
                return _cached_field(existing, now=generated, stale=True, issue=issue)
            raise
        entry = _FieldEntry(
            field=field,
            fetched_at=generated,
            expires_at=generated
            + timedelta(seconds=settings.storm_atmosphere_cache_seconds),
        )
        with _field_cache_lock:
            if len(_field_cache) >= FIELD_CACHE_ENTRIES:
                oldest = min(
                    _field_cache, key=lambda item: _field_cache[item].fetched_at
                )
                _field_cache.pop(oldest, None)
                _field_key_locks.pop(oldest, None)
            _field_cache[key] = entry
        return field


def _satellite_definition(identifier: str) -> SatelliteDefinition:
    for item in SATELLITE_DEFINITIONS:
        if item.id == identifier:
            return item
    raise AtmosphereUnavailable("unknown_satellite_product")


def _satellite_product_for_layer(product: str) -> str | None:
    for item in SATELLITE_DEFINITIONS:
        if item.product == product:
            return item.id
    return None


def satellite_tile_url(
    definition: SatelliteDefinition,
    frame_time: datetime,
    z: int,
    x: int,
    y: int,
) -> str:
    if not 0 <= z <= definition.max_zoom:
        raise AtmosphereUnavailable("invalid_zoom")
    if not (0 <= x < 2**z and 0 <= y < 2**z):
        raise AtmosphereUnavailable("invalid_tile")
    stamp = frame_time.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    return (
        f"https://{SAT_HOST}/wmts/epsg3857/best/{definition.product}/default/"
        f"{stamp}/{definition.tile_matrix_set}/{z}/{y}/{x}.png"
    )


def _satellite_latest(definition: SatelliteDefinition, settings: Settings) -> datetime:
    url = (
        f"https://{SAT_HOST}/wmts/epsg3857/best/{definition.product}/default/"
        f"{definition.tile_matrix_set}/0/0/0.png"
    )
    try:
        with httpx.Client(follow_redirects=False, trust_env=False) as client:
            with SATELLITE_GUARD.slot():
                result = fetch_sync_bounded(
                    client,
                    url,
                    timeout=settings.storm_timeout_seconds,
                    headers={
                        "User-Agent": settings.storm_user_agent,
                        "Accept": "image/png",
                    },
                    max_bytes=SAT_TILE_MAX_BYTES,
                    allowed_hosts=frozenset({SAT_HOST}),
                    expected_content_type="image/png",
                )
    except ProviderGuardError as error:
        raise AtmosphereUnavailable(error.code) from error
    except SyncFetchError as error:
        SATELLITE_GUARD.penalty(error)
        raise AtmosphereUnavailable(str(error)) from error
    actual = _time(result.headers.get("layer-time-actual"))
    if actual is None:
        actual = _time(result.headers.get("date"))
    if actual is None:
        raise AtmosphereUnavailable("missing_provider_time")
    return actual.replace(second=0, microsecond=0)


@dataclass
class _SatEntry:
    response: SatelliteResponse
    expires_at: float


_satellite_cache: _SatEntry | None = None
_satellite_lock = threading.Lock()


def _satellite_product(
    definition: SatelliteDefinition,
    *,
    settings: Settings,
    generated: datetime,
) -> SatelliteProduct:
    try:
        latest = _satellite_latest(definition, settings)
    except AtmosphereUnavailable as error:
        return SatelliteProduct(
            id=definition.id,
            name=definition.name,
            provider="nasa_gibs",
            product=definition.product,
            classification="satellite_observation",
            coverage_label="GOES-East full disk / Americas and Atlantic",
            spatial_resolution=definition.resolution,
            max_zoom=definition.max_zoom,
            temporal_support="10-minute provider sequence; latest available image",
            night_usable=definition.night_usable,
            attribution=NOTICES["nasa_gibs"].attribution,
            state="unavailable",
            latest_time=None,
            frames=[],
            issues=[
                AtmosphereIssue(
                    provider="nasa_gibs",
                    product=definition.product,
                    code=error.code,
                    message="The latest satellite image timestamp is unavailable.",
                )
            ],
        )
    frame_count = max(1, settings.storm_atmosphere_satellite_frame_count)
    frames = [latest - timedelta(minutes=10 * index) for index in range(frame_count)]
    return SatelliteProduct(
        id=definition.id,
        name=definition.name,
        provider="nasa_gibs",
        product=definition.product,
        classification="satellite_observation",
        coverage_label="GOES-East full disk / Americas and Atlantic",
        spatial_resolution=definition.resolution,
        max_zoom=definition.max_zoom,
        temporal_support="10-minute provider sequence; latest available image",
        night_usable=definition.night_usable,
        attribution=NOTICES["nasa_gibs"].attribution,
        state="ok",
        latest_time=latest,
        frames=frames,
        issues=[],
    )


def fetch_satellite(
    *,
    settings: Settings,
    now: datetime | None = None,
) -> SatelliteResponse:
    global _satellite_cache
    generated = now or datetime.now(UTC)
    with _satellite_lock:
        if (
            _satellite_cache is not None
            and _satellite_cache.expires_at > time.monotonic()
        ):
            cached = _satellite_cache.response
            return cached.model_copy(update={"generated_at": generated, "cached": True})
        products = [
            _satellite_product(item, settings=settings, generated=generated)
            for item in SATELLITE_DEFINITIONS
        ]
        issues = [issue for product in products for issue in product.issues]
        available = any(product.latest_time is not None for product in products)
        response = SatelliteResponse(
            generated_at=generated,
            fetched_at=generated,
            state="ok"
            if available and not issues
            else "degraded"
            if available
            else "unavailable",
            cached=False,
            products=products,
            source=_source("nasa_gibs"),
            issues=issues,
            caveat=(
                "GOES-East satellite imagery, not precipitation radar. The latest "
                "image is delayed by provider processing and may contain gaps."
            ),
        )
        _satellite_cache = _SatEntry(
            response=response,
            expires_at=time.monotonic()
            + settings.storm_atmosphere_satellite_cache_seconds,
        )
        return response


SATELLITE_CACHE = tiles.TileCache(
    SAT_CACHE_ENTRIES, SAT_CACHE_TTL_SECONDS, SAT_CACHE_MAX_BYTES
)


def _satellite_disk_path(key: str) -> Path:
    digest = hashlib.sha256(key.encode()).hexdigest()
    return SAT_DISK_CACHE_DIR / f"{digest}.png"


def _satellite_disk_get(key: str) -> tiles.CachedTile | None:
    path = _satellite_disk_path(key)
    try:
        age = time.time() - path.stat().st_mtime
        if age > SAT_CACHE_TTL_SECONDS:
            path.unlink(missing_ok=True)
            return None
        body = path.read_bytes()
    except OSError:
        return None
    if not body or len(body) > SAT_TILE_MAX_BYTES:
        return None
    return tiles.CachedTile(body, "image/png", time.monotonic())


def _satellite_disk_put(key: str, body: bytes) -> None:
    path = _satellite_disk_path(key)
    try:
        with SAT_DISK_CACHE_LOCK:
            SAT_DISK_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".tmp")
            temporary.write_bytes(body)
            temporary.replace(path)
            files = sorted(
                SAT_DISK_CACHE_DIR.glob("*.png"),
                key=lambda item: item.stat().st_mtime,
            )
            total = sum(item.stat().st_size for item in files)
            while files and (
                len(files) > SAT_DISK_CACHE_MAX_FILES
                or total > SAT_DISK_CACHE_MAX_BYTES
            ):
                oldest = files.pop(0)
                total -= oldest.stat().st_size
                oldest.unlink(missing_ok=True)
    except OSError:
        # The cache is disposable; a read-only or full cache directory must not
        # turn a valid provider tile into a request failure.
        return


def satellite_tile(
    product: str,
    frame_time: datetime,
    z: int,
    x: int,
    y: int,
    *,
    settings: Settings,
    now: datetime | None = None,
) -> tiles.CachedTile:
    definition = _satellite_definition(product)
    generated = now or datetime.now(UTC)
    if frame_time > generated + timedelta(minutes=15):
        raise AtmosphereUnavailable("future_satellite_time")
    if frame_time < generated - timedelta(days=SAT_HISTORY_DAYS):
        raise AtmosphereUnavailable("satellite_time_too_old")
    if frame_time.minute % 10 != 0 or frame_time.second != 0:
        raise AtmosphereUnavailable("invalid_satellite_time")
    key = (
        f"{definition.product}/{frame_time.astimezone(UTC).strftime('%Y-%m-%dT%H:%M:%SZ')}"
        f"/{z}/{x}/{y}"
    )
    hit = SATELLITE_CACHE.get(key)
    if hit is None:
        hit = _satellite_disk_get(key)
        if hit is not None:
            SATELLITE_CACHE.put(key, hit)
    if hit is not None:
        return hit
    with SATELLITE_KEY_LOCKS_LOCK:
        lock = SATELLITE_KEY_LOCKS.setdefault(key, threading.Lock())
    try:
        with lock:
            # Coalesce duplicate browser requests for the same immutable tile.
            hit = SATELLITE_CACHE.get(key) or _satellite_disk_get(key)
            if hit is not None:
                SATELLITE_CACHE.put(key, hit)
                return hit
            url = satellite_tile_url(definition, frame_time, z, x, y)
            try:
                with SAT_TILE_SEMAPHORE:
                    with httpx.Client(
                        follow_redirects=False, trust_env=False
                    ) as client:
                        with SATELLITE_GUARD.slot():
                            fetched = fetch_sync_bounded(
                                client,
                                url,
                                timeout=settings.storm_timeout_seconds,
                                headers={
                                    "User-Agent": settings.storm_user_agent,
                                    "Accept": "image/png",
                                },
                                max_bytes=SAT_TILE_MAX_BYTES,
                                allowed_hosts=frozenset({SAT_HOST}),
                                expected_content_type="image/png",
                            )
            except ProviderGuardError as error:
                raise AtmosphereUnavailable(error.code) from error
            except SyncFetchError as error:
                SATELLITE_GUARD.penalty(error)
                raise AtmosphereUnavailable(str(error)) from error
            result = tiles.CachedTile(fetched.body, "image/png", time.monotonic())
            SATELLITE_CACHE.put(key, result)
            _satellite_disk_put(key, fetched.body)
            return result
    finally:
        with SATELLITE_KEY_LOCKS_LOCK:
            if SATELLITE_KEY_LOCKS.get(key) is lock:
                SATELLITE_KEY_LOCKS.pop(key, None)
