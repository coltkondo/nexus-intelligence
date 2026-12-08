"""Normalization and interpretation of METAR, TAF and wind components.

Cloud bases and ceilings from both providers are heights above ground level
(AGL). They are never treated as altitudes above mean sea level. Wind
directions and our runway headings are true headings; published runway
designators are magnetic and are never compared with true wind directions.
"""

import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime

CATEGORIES = ("VFR", "MVFR", "IFR", "LIFR")
SEVERITY = {"VFR": 0, "MVFR": 1, "IFR": 2, "LIFR": 3}
CEILING_COVERS = {"BKN", "OVC", "VV"}
CLOUD_COVERS = {
    "FEW",
    "SCT",
    "BKN",
    "OVC",
    "VV",
    "SKC",
    "CLR",
    "NSC",
    "NCD",
    "CAVOK",
}
QUALIFIERS = {"greater_than", "less_than"}
VISIBILITY_PATTERN = re.compile(
    r"^(?P<prefix>[PM])?(?P<whole>\d{1,3})?(?:\s+(?P<num>\d{1,2})/(?P<den>\d{1,2}))?(?P<suffix>\+)?$"
)
FRACTION_PATTERN = re.compile(r"^(?P<num>\d{1,2})/(?P<den>\d{1,2})$")
DECIMAL_PATTERN = re.compile(r"^\d{1,3}\.\d{1,2}$")
VARIABLE_WIND_PATTERN = re.compile(r"\b(\d{3})V(\d{3})\b")
CORRECTION_PATTERN = re.compile(r"\bCOR\b")
AMENDMENT_PATTERN = re.compile(r"\bAMD\b")
CANCELLATION_PATTERN = re.compile(r"\b(?:CNL|NIL)\b")
ICAO_PATTERN = re.compile(r"^[A-Z0-9]{4}$")
NORMALIZATION_VERSION = 1
METERS_PER_STATUTE_MILE = 1609.344
HPA_TO_INHG = 0.029529983071445
KNOTS_TO_MPS = 1852 / 3600
FEET_TO_METERS = 0.3048


class WeatherDataError(Exception):
    """A safe description of an unusable provider record."""


@dataclass(frozen=True)
class WindComponents:
    headwind_kt: float | None
    crosswind_kt: float | None
    gust_headwind_kt: float | None
    gust_crosswind_kt: float | None
    calm: bool
    variable: bool
    available: bool
    reason: str | None

    @property
    def crosswind_reference(self) -> str:
        return "positive crosswind is from the right of the runway heading"


def parse_visibility(value: object) -> tuple[float | None, str | None]:
    """Return statute miles and an optional greater/less-than qualifier."""
    if isinstance(value, bool):
        return None, None
    if isinstance(value, (int, float)):
        number = float(value)
        return (round(number, 3), None) if 0 <= number <= 100 else (None, None)
    if not isinstance(value, str):
        return None, None
    cleaned = value.strip().upper().replace("SM", "").strip()
    if not cleaned:
        return None, None
    qualifier = None
    if cleaned.startswith("M"):
        qualifier, cleaned = "less_than", cleaned[1:]
    elif cleaned.startswith("P"):
        qualifier, cleaned = "greater_than", cleaned[1:]
    if cleaned.endswith("+"):
        qualifier, cleaned = "greater_than", cleaned[:-1]
    cleaned = cleaned.strip()
    if DECIMAL_PATTERN.match(cleaned):
        number = float(cleaned)
        return (round(number, 3), qualifier) if 0 <= number <= 100 else (None, None)
    fraction = FRACTION_PATTERN.match(cleaned)
    if fraction:
        denominator = int(fraction.group("den"))
        if denominator == 0:
            return None, None
        number = int(fraction.group("num")) / denominator
        return (round(number, 3), qualifier) if 0 <= number <= 100 else (None, None)
    match = VISIBILITY_PATTERN.match(cleaned)
    if not match:
        return None, None
    whole = int(match.group("whole") or 0)
    number = whole
    if match.group("num") is not None:
        denominator = int(match.group("den") or 0)
        if denominator == 0:
            return None, None
        number += int(match.group("num")) / denominator
    if not 0 <= number <= 100:
        return None, None
    return round(number, 3), qualifier


def normalize_clouds(value: object) -> tuple[list[dict], bool]:
    """Return validated layers and whether the provider supplied cloud data."""
    if not isinstance(value, list):
        return [], False
    layers: list[dict] = []
    for raw in value:
        if not isinstance(raw, dict):
            continue
        cover = raw.get("cover")
        if not isinstance(cover, str):
            continue
        cover = cover.strip().upper()
        if cover not in CLOUD_COVERS:
            continue
        base = raw.get("base")
        base_ft = (
            int(base)
            if type(base) is int and 0 <= base <= 60000
            else int(base)
            if type(base) is float and 0 <= base <= 60000
            else None
        )
        layer_type = raw.get("type")
        layers.append(
            {
                "cover": cover,
                "base_ft_agl": base_ft,
                "type": layer_type.strip().upper()[:8]
                if isinstance(layer_type, str) and layer_type.strip().isalnum()
                else None,
            }
        )
    return layers, True


def ceiling_from_clouds(
    layers: list[dict], vertical_visibility_ft: int | None = None
) -> int | None:
    bases = [
        layer["base_ft_agl"]
        for layer in layers
        if layer["cover"] in CEILING_COVERS and layer["base_ft_agl"] is not None
    ]
    # Vertical visibility is a ceiling observation too; use the lowest
    # qualifying broken/overcast layer or the reported vertical visibility.
    if vertical_visibility_ft is not None:
        bases.append(vertical_visibility_ft)
    return min(bases) if bases else None


def flight_category_from_ceiling(ceiling_ft_agl: int | None) -> str | None:
    if ceiling_ft_agl is None:
        return None
    if ceiling_ft_agl < 500:
        return "LIFR"
    if ceiling_ft_agl < 1000:
        return "IFR"
    if ceiling_ft_agl <= 3000:
        return "MVFR"
    return "VFR"


def flight_category_from_visibility(
    visibility_sm: float | None, qualifier: str | None = None
) -> str | None:
    if visibility_sm is None:
        return None
    value = visibility_sm
    if qualifier == "greater_than":
        value += 1e-6
    elif qualifier == "less_than":
        value -= 1e-6
    if value < 1:
        return "LIFR"
    if value < 3:
        return "IFR"
    if value <= 5:
        return "MVFR"
    return "VFR"


def worst_category(*categories: str | None) -> str | None:
    known = [category for category in categories if category in SEVERITY]
    return max(known, key=SEVERITY.__getitem__) if known else None


def derive_flight_category(
    ceiling_ft_agl: int | None,
    visibility_sm: float | None,
    *,
    clouds_available: bool,
    visibility_qualifier: str | None = None,
) -> tuple[str | None, str]:
    """Derive a US flight category without ever asserting VFR from partial data.

    Returns the category (or None) and a source label of ``derived`` or
    ``insufficient``. A known restrictive ceiling or visibility yields a
    worst-case category even when the other measurement is missing; the API
    reports that limitation alongside the value.
    """
    ceiling_known = ceiling_ft_agl is not None or clouds_available
    visibility_known = visibility_sm is not None
    if not ceiling_known and not visibility_known:
        return None, "insufficient"
    ceiling_category = flight_category_from_ceiling(ceiling_ft_agl)
    visibility_category = flight_category_from_visibility(
        visibility_sm, visibility_qualifier
    )
    if ceiling_known and ceiling_ft_agl is None:
        # No layer at or above broken/overcast: there is no reported ceiling.
        ceiling_category = "VFR"
    category = worst_category(ceiling_category, visibility_category)
    if category is None:
        return None, "insufficient"
    if category == "VFR" and not (ceiling_known and visibility_known):
        # A missing measurement could be worse than the available one.
        return None, "insufficient"
    return category, "derived"


def flight_category_limitation(
    source: str | None,
    visibility_sm: float | None,
    ceiling_ft_agl: int | None,
    clouds_available: bool,
) -> str | None:
    """Explain when a category is not based on a complete set of measurements."""
    if source == "insufficient":
        return (
            "Available ceiling and visibility did not support a complete "
            "flight category."
        )
    if source != "derived":
        return None
    missing = []
    if visibility_sm is None:
        missing.append("visibility")
    if ceiling_ft_agl is None and not clouds_available:
        missing.append("ceiling/cloud information")
    if not missing:
        return None
    return (
        "Derived from the available measurements while "
        + " and ".join(missing)
        + " was unavailable; conditions could be worse."
    )


def angular_difference(direction_deg: float, heading_deg: float) -> float:
    """Signed difference in degrees on (-180, 180]."""
    difference = (direction_deg - heading_deg) % 360
    return difference - 360 if difference > 180 else difference


def wind_components(
    direction_deg: float | None,
    speed_kt: float | None,
    heading_true_deg: float | None,
    gust_kt: float | None = None,
    *,
    variable: bool = False,
) -> WindComponents:
    """True-heading headwind and crosswind components in knots.

    A positive crosswind blows from the right of the runway heading. Gust
    components use the reported gust speed separately and never replace the
    sustained speed.
    """
    if speed_kt is None:
        return WindComponents(
            None, None, None, None, False, False, False, "missing_speed"
        )
    if speed_kt <= 0:
        return WindComponents(0.0, 0.0, 0.0, 0.0, True, False, True, None)
    if variable or direction_deg is None:
        return WindComponents(
            None, None, None, None, False, True, False, "variable_direction"
        )
    if heading_true_deg is None:
        return WindComponents(
            None, None, None, None, False, False, False, "missing_heading"
        )

    def components(speed: float) -> tuple[float, float]:
        angle = math.radians(angular_difference(direction_deg, heading_true_deg))
        return (
            round(speed * math.cos(angle), 2),
            round(speed * math.sin(angle), 2),
        )

    headwind, crosswind = components(speed_kt)
    gust_headwind = gust_crosswind = None
    if gust_kt is not None and gust_kt > speed_kt:
        gust_headwind, gust_crosswind = components(gust_kt)
    return WindComponents(
        headwind,
        crosswind,
        gust_headwind,
        gust_crosswind,
        False,
        False,
        True,
        None,
    )


def _iso_time(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _epoch(value: object, minimum: int = 946684800, maximum: int = 4102444800):
    if type(value) is not int and type(value) is not float:
        return None
    if not minimum <= value <= maximum:
        return None
    return datetime.fromtimestamp(float(value), UTC)


def _bounded(value: object, minimum: float, maximum: float) -> float | None:
    if type(value) not in (int, float):
        return None
    number = float(value)
    return number if minimum <= number <= maximum else None


def _integer(value: object, minimum: int, maximum: int) -> int | None:
    if type(value) not in (int, float):
        return None
    number = float(value)
    if not minimum <= number <= maximum or number != int(number):
        return None
    return int(number)


def _short(value: object, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned or len(cleaned) > limit or not cleaned.isprintable():
        return None
    return cleaned


def _metadata(row: dict) -> dict:
    result: dict[str, str | int | float | None] = {}
    for key in ("icaoId", "reportTime", "receiptTime", "metarType", "cover"):
        value = _short(row.get(key), 64)
        if value is not None:
            result[key] = value
    qc_field = _integer(row.get("qcField"), 0, 10)
    if qc_field is not None:
        result["qcField"] = qc_field
    return result


@dataclass(frozen=True)
class WeatherRecord:
    icao: str
    report_type: str
    observation_time: datetime
    report_time: datetime | None
    raw_text: str
    is_correction: bool
    wind_direction_deg: int | None
    wind_speed_kt: float | None
    wind_gust_kt: float | None
    wind_variable_from_deg: int | None
    wind_variable_to_deg: int | None
    visibility_sm: float | None
    visibility_qualifier: str | None
    temperature_c: float | None
    dewpoint_c: float | None
    altimeter_hpa: float | None
    sea_level_pressure_hpa: float | None
    cloud_layers: list[dict]
    clouds_available: bool
    ceiling_ft_agl: int | None
    vertical_visibility_ft: int | None
    weather_phenomena: str | None
    flight_category: str | None
    flight_category_source: str
    source_metadata: dict

    @property
    def altimeter_inhg(self) -> float | None:
        return (
            None
            if self.altimeter_hpa is None
            else round(self.altimeter_hpa * HPA_TO_INHG, 2)
        )


def normalize_metar(row: object, collected_at: datetime) -> WeatherRecord:
    if not isinstance(row, dict):
        raise WeatherDataError("invalid_metar_record")
    icao = _short(row.get("icaoId"), 4)
    if icao is None or not ICAO_PATTERN.fullmatch(icao.upper()):
        raise WeatherDataError("invalid_metar_station")
    icao = icao.upper()
    observation_time = _epoch(row.get("obsTime"))
    report_time = _iso_time(row.get("reportTime"))
    observation_time = observation_time or report_time
    if observation_time is None:
        raise WeatherDataError("missing_observation_time")
    raw_text = _short(row.get("rawOb"), 2048)
    if raw_text is None:
        raise WeatherDataError("missing_raw_metar")
    report_type = _short(row.get("metarType"), 8) or "METAR"
    report_type = report_type.upper()
    if report_type not in {"METAR", "SPECI"}:
        report_type = "METAR"
    clouds, clouds_available = normalize_clouds(row.get("clouds"))
    vertical_visibility = _integer(row.get("vertVis"), 0, 60000)
    ceiling = ceiling_from_clouds(clouds, vertical_visibility)
    visibility_sm, qualifier = parse_visibility(row.get("visib"))
    provider_category = _short(row.get("fltCat"), 8)
    provider_category = (
        provider_category.upper() if provider_category is not None else None
    )
    if provider_category not in CATEGORIES:
        provider_category = None
    derived, derived_source = derive_flight_category(
        ceiling,
        visibility_sm,
        clouds_available=clouds_available,
        visibility_qualifier=qualifier,
    )
    if provider_category is not None:
        category, category_source = provider_category, "provider"
    else:
        category, category_source = derived, derived_source
    variable = VARIABLE_WIND_PATTERN.search(raw_text)
    return WeatherRecord(
        icao=icao,
        report_type=report_type,
        observation_time=observation_time,
        report_time=report_time,
        raw_text=raw_text,
        is_correction=bool(CORRECTION_PATTERN.search(raw_text)),
        wind_direction_deg=_integer(row.get("wdir"), 0, 360),
        wind_speed_kt=_bounded(row.get("wspd"), 0, 300),
        wind_gust_kt=_bounded(row.get("wgst"), 0, 400),
        wind_variable_from_deg=int(variable.group(1)) if variable else None,
        wind_variable_to_deg=int(variable.group(2)) if variable else None,
        visibility_sm=visibility_sm,
        visibility_qualifier=qualifier,
        temperature_c=_bounded(row.get("temp"), -90, 60),
        dewpoint_c=_bounded(row.get("dewp"), -90, 60),
        altimeter_hpa=_bounded(row.get("altim"), 800, 1100),
        sea_level_pressure_hpa=_bounded(row.get("slp"), 800, 1100),
        cloud_layers=clouds,
        clouds_available=clouds_available,
        ceiling_ft_agl=ceiling,
        vertical_visibility_ft=vertical_visibility,
        weather_phenomena=_short(row.get("wxString"), 64),
        flight_category=category,
        flight_category_source=category_source,
        source_metadata=_metadata(row) | {"clouds_available": clouds_available},
    )


@dataclass(frozen=True)
class TafRecord:
    icao: str
    issued_at: datetime
    valid_from: datetime
    valid_to: datetime
    raw_text: str
    is_amendment: bool
    is_correction: bool
    is_cancelled: bool
    periods: list[dict]
    source_metadata: dict


def _period(group: object) -> dict | None:
    if not isinstance(group, dict):
        return None
    start = _epoch(group.get("timeFrom"))
    end = _epoch(group.get("timeTo"))
    if start is None or end is None or end <= start:
        return None
    clouds, clouds_available = normalize_clouds(group.get("clouds"))
    vertical_visibility = _integer(group.get("vertVis"), 0, 60000)
    ceiling = ceiling_from_clouds(clouds, vertical_visibility)
    visibility_sm, qualifier = parse_visibility(group.get("visib"))
    category, category_source = derive_flight_category(
        ceiling,
        visibility_sm,
        clouds_available=clouds_available,
        visibility_qualifier=qualifier,
    )
    probability = _integer(group.get("probability"), 0, 100)
    change = _short(group.get("fcstChange"), 8)
    change = change.upper() if change else None
    if probability is not None:
        kind = "prob"
    elif change == "TEMPO":
        kind = "tempo"
    elif change == "BECMG":
        kind = "becmg"
    else:
        kind = "prevailing"
    return {
        "kind": kind,
        "change": change,
        "probability": probability,
        "from": start.isoformat(),
        "to": end.isoformat(),
        "wind_direction_deg": _integer(group.get("wdir"), 0, 360),
        "wind_speed_kt": _bounded(group.get("wspd"), 0, 300),
        "wind_gust_kt": _bounded(group.get("wgst"), 0, 400),
        "visibility_sm": visibility_sm,
        "visibility_qualifier": qualifier,
        "clouds": clouds,
        "ceiling_ft_agl": ceiling,
        "vertical_visibility_ft": vertical_visibility,
        "weather": _short(group.get("wxString"), 64),
        "flight_category": category,
        "flight_category_source": category_source,
    }


def normalize_taf(row: object, collected_at: datetime) -> TafRecord:
    if not isinstance(row, dict):
        raise WeatherDataError("invalid_taf_record")
    icao = _short(row.get("icaoId"), 4)
    if icao is None or not ICAO_PATTERN.fullmatch(icao.upper()):
        raise WeatherDataError("invalid_taf_station")
    icao = icao.upper()
    issued_at = _iso_time(row.get("issueTime"))
    valid_from = _epoch(row.get("validTimeFrom"))
    valid_to = _epoch(row.get("validTimeTo"))
    raw_text = _short(row.get("rawTAF"), 4096)
    if raw_text is None:
        raise WeatherDataError("missing_raw_taf")
    if issued_at is None or valid_from is None or valid_to is None:
        raise WeatherDataError("missing_taf_validity")
    if valid_to <= valid_from:
        raise WeatherDataError("invalid_taf_validity")
    groups = row.get("fcsts")
    periods = []
    if isinstance(groups, list):
        for group in groups:
            period = _period(group)
            if period is not None:
                periods.append(period)
    periods.sort(key=lambda item: item["from"])
    metadata = {
        key: value
        for key in ("icaoId", "bulletinTime", "dbPopTime", "mostRecent", "prior")
        if (value := (_short(row.get(key), 64))) is not None
    }
    return TafRecord(
        icao=icao,
        issued_at=issued_at,
        valid_from=valid_from,
        valid_to=valid_to,
        raw_text=raw_text,
        is_amendment=bool(AMENDMENT_PATTERN.search(raw_text)),
        is_correction=bool(CORRECTION_PATTERN.search(raw_text)),
        is_cancelled=bool(CANCELLATION_PATTERN.search(raw_text)),
        periods=periods,
        source_metadata=metadata,
    )


def forecast_status(valid_from: datetime, valid_to: datetime, now: datetime) -> str:
    if now < valid_from:
        return "upcoming"
    if now > valid_to:
        return "expired"
    return "valid"


def metar_freshness(
    observation_time: datetime,
    now: datetime,
    recent_minutes: int = 75,
    stale_minutes: int = 120,
) -> tuple[str, int]:
    """Dashboard freshness convention, not an operational validity rule."""
    age_seconds = max(0, int((now - observation_time).total_seconds()))
    age_minutes = age_seconds / 60
    if age_minutes <= recent_minutes:
        return "recent", age_seconds
    if age_minutes <= stale_minutes:
        return "aging", age_seconds
    return "stale", age_seconds


def meters_to_feet(value: float | None) -> float | None:
    return None if value is None else round(value / FEET_TO_METERS, 1)


def wind_components_as_dict(
    components: WindComponents,
) -> dict:
    return {
        "headwind_kt": components.headwind_kt,
        "crosswind_kt": components.crosswind_kt,
        "gust_headwind_kt": components.gust_headwind_kt,
        "gust_crosswind_kt": components.gust_crosswind_kt,
        "calm": components.calm,
        "variable": components.variable,
        "available": components.available,
        "reason": components.reason,
        "crosswind_reference": components.crosswind_reference,
    }


def mps(kt: float | None) -> float | None:
    return None if kt is None else round(kt * KNOTS_TO_MPS, 2)
