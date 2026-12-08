"""Unit conversion, timestamp parsing and geospatial validation for STORM.

Storage is canonical: UTC timestamps, Celsius, km/h, hPa, millimetres, metres
and percent. Column names carry the unit so a stored value is never ambiguous.
"""

import math
import re
from collections.abc import Iterator
from datetime import UTC, datetime

WIND_TEXT = re.compile(
    r"(?P<low>\d+(?:\.\d+)?)"
    r"(?:\s*(?:to|-)\s*(?P<high>\d+(?:\.\d+)?))?"
    r"\s*(?P<unit>mph|km/h|km_h-1|kt|kts|m/s|m_s-1)",
    re.IGNORECASE,
)

COMPASS_DEGREES = {
    "N": 0.0,
    "NNE": 22.5,
    "NE": 45.0,
    "ENE": 67.5,
    "E": 90.0,
    "ESE": 112.5,
    "SE": 135.0,
    "SSE": 157.5,
    "S": 180.0,
    "SSW": 202.5,
    "SW": 225.0,
    "WSW": 247.5,
    "W": 270.0,
    "WNW": 292.5,
    "NW": 315.0,
    "NNW": 337.5,
}

SPEED_UNITS = {
    "mph": 1.609344,
    "mi_h-1": 1.609344,
    "km/h": 1.0,
    "km_h-1": 1.0,
    "kmh": 1.0,
    "kt": 1.852,
    "kts": 1.852,
    "kn": 1.852,
    "m/s": 3.6,
    "m_s-1": 3.6,
}

DISTANCE_UNITS = {
    "m": 1.0,
    "km": 1000.0,
    "mi": 1609.344,
    "ft": 0.3048,
}


def fahrenheit_to_celsius(value: float) -> float:
    return (value - 32.0) * 5.0 / 9.0


def celsius_to_fahrenheit(value: float) -> float:
    return value * 9.0 / 5.0 + 32.0


def _unit_suffix(unit_code: str | None) -> str:
    if not unit_code:
        return ""
    return unit_code.split(":")[-1].strip().lower()


def _finite(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    number = float(value)
    return number if math.isfinite(number) else None


def temperature_c(value: object, unit_code: str | None) -> float | None:
    number = _finite(value)
    if number is None:
        return None
    unit = _unit_suffix(unit_code)
    if unit in {"degc", "c"}:
        return number
    if unit in {"degf", "f"}:
        return fahrenheit_to_celsius(number)
    if unit == "k":
        return number - 273.15
    return None


def speed_kmh(value: object, unit_code: str | None) -> float | None:
    number = _finite(value)
    if number is None:
        return None
    factor = SPEED_UNITS.get(_unit_suffix(unit_code))
    return None if factor is None else number * factor


def distance_m(value: object, unit_code: str | None) -> float | None:
    number = _finite(value)
    if number is None:
        return None
    factor = DISTANCE_UNITS.get(_unit_suffix(unit_code))
    return None if factor is None else number * factor


def pressure_hpa(value: object, unit_code: str | None) -> float | None:
    number = _finite(value)
    if number is None:
        return None
    unit = _unit_suffix(unit_code)
    if unit == "pa":
        return number / 100.0
    if unit in {"hpa", "mb"}:
        return number
    return None


def percentage(value: object) -> float | None:
    number = _finite(value)
    if number is None or not 0 <= number <= 100:
        return None
    return number


def compass_degrees(value: object) -> float | None:
    if not isinstance(value, str):
        return None
    text = value.strip().upper()
    if not text:
        return None
    if text in COMPASS_DEGREES:
        return COMPASS_DEGREES[text]
    if text.isdecimal() and 0 <= int(text) <= 360:
        return float(int(text) % 360)
    return None


def parse_wind_text(value: object) -> tuple[float, float, float] | None:
    """Return (low_kmh, high_kmh, midpoint_kmh) for a provider wind string."""
    if not isinstance(value, str):
        return None
    match = WIND_TEXT.search(value.strip())
    if match is None:
        return None
    factor = SPEED_UNITS.get(match.group("unit").lower())
    if factor is None:
        return None
    low = float(match.group("low")) * factor
    high = float(match.group("high")) * factor if match.group("high") else low
    if high < low:
        low, high = high, low
    return low, high, (low + high) / 2.0


def parse_timestamp(value: object) -> datetime | None:
    """Parse an ISO-8601 timestamp and normalise it to UTC.

    Naive timestamps are rejected rather than guessed: a provider that omits an
    offset cannot be safely interpreted as UTC.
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
        return None
    try:
        return parsed.astimezone(UTC)
    except OverflowError, ValueError:
        return None


def valid_position(latitude: object, longitude: object) -> bool:
    lat = _finite(latitude)
    lon = _finite(longitude)
    return (
        lat is not None and lon is not None and -90 <= lat <= 90 and -180 <= lon <= 180
    )


def iter_geometry_positions(geometry: object) -> Iterator[tuple[object, object]]:
    """Yield every coordinate pair in a GeoJSON geometry, defensively."""
    if not isinstance(geometry, dict):
        return
    kind = geometry.get("type")
    coordinates = geometry.get("coordinates")
    if kind == "GeometryCollection":
        for item in geometry.get("geometries") or []:
            yield from iter_geometry_positions(item)
        return
    if kind == "Point":
        if isinstance(coordinates, (list, tuple)) and len(coordinates) >= 2:
            yield coordinates[0], coordinates[1]
        return
    if not isinstance(coordinates, (list, tuple)):
        return

    stack: list[object] = [coordinates]
    while stack:
        node = stack.pop()
        if not isinstance(node, (list, tuple)):
            continue
        if (
            len(node) >= 2
            and isinstance(node[0], (int, float))
            and isinstance(node[1], (int, float))
            and not isinstance(node[0], bool)
            and not isinstance(node[1], bool)
        ):
            yield node[0], node[1]
            continue
        stack.extend(reversed(node))


def valid_geojson_geometry(geometry: object) -> bool:
    """Accept polygonal GeoJSON with finite WGS84 coordinates only."""
    if not isinstance(geometry, dict):
        return False
    if geometry.get("type") not in {"Polygon", "MultiPolygon"}:
        return False
    positions = list(iter_geometry_positions(geometry))
    if not positions:
        return False
    return all(valid_position(lat, lon) for lon, lat in positions)
