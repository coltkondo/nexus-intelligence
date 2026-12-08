"""Open-Meteo global model forecast adapter.

Open-Meteo returns model output, never in-situ station measurements, so STORM
stores it only as forecast runs. The provider does not echo which model served
``best_match``; the requested model is recorded with ``model_echoed: false``
rather than claiming a specific physical model.
"""

import math
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from urllib.parse import urlencode

from app.storm.providers.base import (
    ForecastPoint,
    ForecastSeries,
    StormDataError,
)
from app.storm.units import percentage

PROVIDER = "open_meteo"
ORIGIN = "https://api.open-meteo.com"
FORECAST_PATH = "/v1/forecast"

HOURLY_VARIABLES = [
    "temperature_2m",
    "apparent_temperature",
    "relative_humidity_2m",
    "dew_point_2m",
    "precipitation",
    "precipitation_probability",
    "wind_speed_10m",
    "wind_direction_10m",
    "wind_gusts_10m",
    "pressure_msl",
    "surface_pressure",
    "cloud_cover",
    "visibility",
    "weather_code",
]

DAILY_VARIABLES = [
    "weather_code",
    "temperature_2m_max",
    "temperature_2m_min",
    "apparent_temperature_max",
    "apparent_temperature_min",
    "precipitation_sum",
    "precipitation_probability_max",
    "wind_speed_10m_max",
    "wind_gusts_10m_max",
    "wind_direction_10m_dominant",
    "sunrise",
    "sunset",
]

EXPECTED_HOURLY_UNITS = {
    "temperature_2m": "°C",
    "apparent_temperature": "°C",
    "relative_humidity_2m": "%",
    "dew_point_2m": "°C",
    "precipitation": "mm",
    "precipitation_probability": "%",
    "wind_speed_10m": "km/h",
    "wind_direction_10m": "°",
    "wind_gusts_10m": "km/h",
    "pressure_msl": "hPa",
    "surface_pressure": "hPa",
    "cloud_cover": "%",
    "visibility": "m",
    "weather_code": "wmo code",
}

EXPECTED_DAILY_UNITS = {
    "weather_code": "wmo code",
    "temperature_2m_max": "°C",
    "temperature_2m_min": "°C",
    "apparent_temperature_max": "°C",
    "apparent_temperature_min": "°C",
    "precipitation_sum": "mm",
    "precipitation_probability_max": "%",
    "wind_speed_10m_max": "km/h",
    "wind_gusts_10m_max": "km/h",
    "wind_direction_10m_dominant": "°",
}


@dataclass(frozen=True)
class OpenMeteoBatch:
    hourly: ForecastSeries
    daily: ForecastSeries
    invalid_count: int = 0
    metadata: dict = field(default_factory=dict)


def build_url(
    latitude: float,
    longitude: float,
    *,
    model: str,
    forecast_days: int,
    past_hours: int = 0,
    timezone: str = "UTC",
) -> str:
    query = urlencode(
        {
            "latitude": f"{latitude:.4f}",
            "longitude": f"{longitude:.4f}",
            "hourly": ",".join(HOURLY_VARIABLES),
            "daily": ",".join(DAILY_VARIABLES),
            "forecast_days": forecast_days,
            "past_hours": past_hours,
            "timezone": timezone,
            "temperature_unit": "celsius",
            "wind_speed_unit": "kmh",
            "precipitation_unit": "mm",
            "models": model,
        }
    )
    return f"{ORIGIN}{FORECAST_PATH}?{query}"


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def _local_time(value: object, offset_seconds: float) -> datetime | None:
    """Convert a provider wall-clock timestamp to UTC.

    Open-Meteo returns local timestamps without an offset when ``timezone`` is
    set to a location zone. The enclosing payload supplies the offset.
    """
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
        parsed = (parsed - timedelta(seconds=offset_seconds)).replace(tzinfo=UTC)
    try:
        return parsed.astimezone(UTC)
    except OverflowError, ValueError:
        return None


def _wall_time(value: object) -> str | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    return parsed.strftime("%H:%M")


def _optional(block: dict[str, list], name: str, index: int) -> object:
    values = block.get(name)
    if not isinstance(values, list) or index >= len(values):
        return None
    return values[index]


def _daily_time(value: object, offset_seconds: float) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    if parsed.tzinfo is not None:
        return parsed.astimezone(UTC)
    return (parsed - timedelta(seconds=offset_seconds)).replace(tzinfo=UTC)


def _check_units(payload: dict, key: str, expected: dict[str, str]) -> None:
    units = payload.get(f"{key}_units")
    if not isinstance(units, dict):
        raise StormDataError("unexpected_units")
    for name, unit in expected.items():
        if units.get(name) != unit:
            raise StormDataError("unexpected_units")


def _series_list(payload: dict, key: str) -> dict[str, list]:
    block = payload.get(key)
    if not isinstance(block, dict):
        raise StormDataError("unexpected_schema")
    times = block.get("time")
    if not isinstance(times, list) or not times:
        raise StormDataError("empty_forecast")
    for name in HOURLY_VARIABLES + DAILY_VARIABLES:
        if name in block and len(block[name]) != len(times):
            raise StormDataError("unexpected_schema")
    return block


def _aligned(block: dict[str, list], name: str, index: int) -> object:
    values = block.get(name)
    if not isinstance(values, list) or index >= len(values):
        return None
    return values[index]


def _weather_code(value: object) -> int | None:
    number = _number(value)
    return None if number is None else int(number)


def normalize(payload: object, *, requested_model: str | None = None) -> OpenMeteoBatch:
    if not isinstance(payload, dict):
        raise StormDataError("unexpected_schema")
    hourly_block = _series_list(payload, "hourly")
    daily_block = _series_list(payload, "daily")
    _check_units(payload, "hourly", EXPECTED_HOURLY_UNITS)
    _check_units(payload, "daily", EXPECTED_DAILY_UNITS)
    offset = _number(payload.get("utc_offset_seconds")) or 0.0

    hourly: list[ForecastPoint] = []
    invalid = 0
    for index, raw_time in enumerate(hourly_block["time"]):
        start = _local_time(raw_time, offset)
        if start is None:
            invalid += 1
            continue
        humidity = _number(_aligned(hourly_block, "relative_humidity_2m", index))
        cloud = _number(_aligned(hourly_block, "cloud_cover", index))
        precipitation = _number(_aligned(hourly_block, "precipitation", index))
        probability = _number(
            _aligned(hourly_block, "precipitation_probability", index)
        )
        hourly.append(
            ForecastPoint(
                valid_at=start,
                valid_to=start + timedelta(hours=1),
                temperature_c=_number(_aligned(hourly_block, "temperature_2m", index)),
                apparent_temperature_c=_number(
                    _aligned(hourly_block, "apparent_temperature", index)
                ),
                relative_humidity_pct=percentage(humidity),
                dewpoint_c=_number(_aligned(hourly_block, "dew_point_2m", index)),
                precipitation_mm=precipitation,
                precipitation_probability_pct=percentage(probability),
                wind_speed_kmh=_number(_aligned(hourly_block, "wind_speed_10m", index)),
                wind_direction_deg=_number(
                    _aligned(hourly_block, "wind_direction_10m", index)
                ),
                wind_gust_kmh=_number(_aligned(hourly_block, "wind_gusts_10m", index)),
                pressure_msl_hpa=_number(_aligned(hourly_block, "pressure_msl", index)),
                surface_pressure_hpa=_number(
                    _aligned(hourly_block, "surface_pressure", index)
                ),
                cloud_cover_pct=percentage(cloud),
                visibility_m=_number(_aligned(hourly_block, "visibility", index)),
                weather_code=_weather_code(
                    _aligned(hourly_block, "weather_code", index)
                ),
                source_metadata={"index": index},
            )
        )
    if not hourly:
        raise StormDataError("no_usable_forecast")
    hourly.sort(key=lambda point: point.valid_at)

    daily: list[ForecastPoint] = []
    for index, raw_time in enumerate(daily_block["time"]):
        start = _daily_time(raw_time, offset)
        if start is None:
            invalid += 1
            continue
        maximum = _number(_aligned(daily_block, "temperature_2m_max", index))
        minimum = _number(_aligned(daily_block, "temperature_2m_min", index))
        daily.append(
            ForecastPoint(
                valid_at=start,
                valid_to=start + timedelta(days=1),
                temperature_min_c=minimum,
                temperature_max_c=maximum,
                apparent_temperature_c=_number(
                    _aligned(daily_block, "apparent_temperature_max", index)
                ),
                precipitation_mm=_number(
                    _aligned(daily_block, "precipitation_sum", index)
                ),
                precipitation_probability_pct=percentage(
                    _number(
                        _aligned(daily_block, "precipitation_probability_max", index)
                    )
                ),
                wind_speed_kmh=_number(
                    _aligned(daily_block, "wind_speed_10m_max", index)
                ),
                wind_direction_deg=_number(
                    _aligned(daily_block, "wind_direction_10m_dominant", index)
                ),
                wind_gust_kmh=_number(
                    _aligned(daily_block, "wind_gusts_10m_max", index)
                ),
                weather_code=_weather_code(
                    _aligned(daily_block, "weather_code", index)
                ),
                source_metadata={
                    "index": index,
                    "temperature_mean_c": (
                        (maximum + minimum) / 2.0
                        if maximum is not None and minimum is not None
                        else None
                    ),
                    "apparent_temperature_min_c": _number(
                        _aligned(daily_block, "apparent_temperature_min", index)
                    ),
                    "sunrise_local": _wall_time(
                        _optional(daily_block, "sunrise", index)
                    ),
                    "sunset_local": _wall_time(_optional(daily_block, "sunset", index)),
                },
            )
        )
    if not daily:
        raise StormDataError("no_usable_forecast")
    daily.sort(key=lambda point: point.valid_at)

    model = payload.get("model") if isinstance(payload.get("model"), str) else None
    metadata = {
        "requested_model": requested_model,
        "model_echoed": model is not None,
        "model_identification": (
            model
            if model
            else (
                "provider did not identify the model for "
                f"{requested_model or 'the request'}"
            )
        ),
        "generation_time_ms": _number(payload.get("generationtime_ms")),
        "elevation_m": _number(payload.get("elevation")),
        "provider_latitude": _number(payload.get("latitude")),
        "provider_longitude": _number(payload.get("longitude")),
        "timezone": payload.get("timezone")
        if isinstance(payload.get("timezone"), str)
        else None,
        "timezone_abbreviation": payload.get("timezone_abbreviation")
        if isinstance(payload.get("timezone_abbreviation"), str)
        else None,
        "utc_offset_seconds": _number(payload.get("utc_offset_seconds")),
        "hourly_units": payload.get("hourly_units"),
        "daily_units": payload.get("daily_units"),
        "invalid_points": invalid,
    }
    return OpenMeteoBatch(
        hourly=ForecastSeries(
            provider=PROVIDER,
            product="hourly",
            points=hourly,
            model=model,
            issued_at=None,
            source_metadata={**metadata},
        ),
        daily=ForecastSeries(
            provider=PROVIDER,
            product="daily",
            points=daily,
            model=model,
            issued_at=None,
            source_metadata=metadata,
        ),
        invalid_count=invalid,
        metadata=metadata,
    )
