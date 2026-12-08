"""NOAA National Weather Service adapter.

Only the documented api.weather.gov host is contacted. Provider-supplied URLs
(grid forecast links) are re-validated against that host before use so a
malformed payload cannot redirect the worker to another origin.
"""

import re
from dataclasses import dataclass
from datetime import datetime
from urllib.parse import urlencode, urlsplit

from app.storm.providers.base import (
    AlertBatch,
    AlertRecord,
    ForecastPoint,
    ForecastSeries,
    GridResolution,
    ObservationRecord,
    StationRecord,
    StormDataError,
    ZoneRecord,
)
from app.storm.units import (
    compass_degrees,
    distance_m,
    parse_timestamp,
    parse_wind_text,
    percentage,
    pressure_hpa,
    speed_kmh,
    temperature_c,
    valid_geojson_geometry,
    valid_position,
)

PROVIDER = "nws"
ORIGIN = "https://api.weather.gov"
ALLOWED_HOST = "api.weather.gov"
MAX_ALERT_ID = 256
MAX_ZONE_ID = 32
ZONE_TYPES = {"county", "forecast", "fire"}
ZONE_TYPE_BY_UGC = {"C": "county", "F": "fire", "Z": "forecast"}
ZONE_ID = re.compile(r"^[A-Z0-9]{2,32}$")


@dataclass(frozen=True)
class ForecastBatch:
    series: ForecastSeries
    invalid_count: int


def safe_provider_url(value: object) -> str | None:
    """Accept only HTTPS URLs on the NWS API host."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parts = urlsplit(value.strip())
    except ValueError:
        return None
    if parts.scheme != "https" or parts.hostname != ALLOWED_HOST:
        return None
    if parts.username or parts.password:
        return None
    if parts.port not in (None, 443):
        return None
    if not parts.path.startswith("/"):
        return None
    return value.strip()


def points_url(latitude: float, longitude: float) -> str:
    return f"{ORIGIN}/points/{latitude:.4f},{longitude:.4f}"


def alerts_url(areas: list[str]) -> str:
    # The NWS alerts endpoint accepts one comma-separated area filter. Repeating
    # `area` silently selects only the first value, which previously hid alerts
    # for every configured state after the first one.
    query = urlencode({"area": ",".join(area.strip().upper() for area in areas)})
    return f"{ORIGIN}/alerts/active?{query}" if query else f"{ORIGIN}/alerts/active"


def zone_url(zone_type: str, zone_id: str) -> str:
    if zone_type not in ZONE_TYPES or not ZONE_ID.fullmatch(zone_id):
        raise StormDataError("invalid_zone")
    return f"{ORIGIN}/zones/{zone_type}/{zone_id}"


def _zone_ref(url: object) -> dict | None:
    safe = safe_provider_url(url)
    if safe is None:
        return None
    parts = [part for part in urlsplit(safe).path.split("/") if part]
    if len(parts) != 3 or parts[0] != "zones":
        return None
    zone_type, zone_id = parts[1], parts[2]
    if zone_type not in ZONE_TYPES or not ZONE_ID.fullmatch(zone_id):
        return None
    return {"type": zone_type, "id": zone_id, "url": safe}


def _zone_ref_from_ugc(value: str) -> dict | None:
    zone_id = value.strip().upper()
    if not ZONE_ID.fullmatch(zone_id) or len(zone_id) < 3:
        return None
    zone_type = ZONE_TYPE_BY_UGC.get(zone_id[2])
    if zone_type is None:
        return None
    return {"type": zone_type, "id": zone_id, "url": zone_url(zone_type, zone_id)}


def alert_zone_refs(properties: dict) -> list[dict]:
    """Resolve the official zone references, preferring affectedZones URLs."""
    refs: dict[tuple[str, str], dict] = {}
    affected = properties.get("affectedZones")
    if isinstance(affected, list):
        for value in affected:
            ref = _zone_ref(value)
            if ref is not None:
                refs[(ref["type"], ref["id"])] = ref
    geocode = properties.get("geocode")
    ugc = geocode.get("UGC") if isinstance(geocode, dict) else None
    if isinstance(ugc, list):
        for value in ugc:
            if isinstance(value, str):
                ref = _zone_ref_from_ugc(value)
                if ref is not None:
                    refs.setdefault((ref["type"], ref["id"]), ref)
    return list(refs.values())


def station_url(station_identifier: str) -> str:
    return f"{ORIGIN}/stations/{station_identifier}"


def observation_url(station_identifier: str) -> str:
    return f"{ORIGIN}/stations/{station_identifier}/observations/latest"


def _properties(payload: object) -> dict:
    if not isinstance(payload, dict):
        raise StormDataError("unexpected_schema")
    properties = payload.get("properties")
    if not isinstance(properties, dict):
        raise StormDataError("unexpected_schema")
    return properties


def _quantity(node: object) -> tuple[object, str | None]:
    if not isinstance(node, dict):
        return None, None
    return node.get("value"), node.get("unitCode")


def _zone_identifier(value: object) -> str | None:
    url = safe_provider_url(value)
    if url is None:
        return None
    candidate = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]
    return candidate if 0 < len(candidate) <= 32 else None


def _station_state(properties: dict) -> str | None:
    state = properties.get("state")
    if isinstance(state, str) and state.strip():
        return state
    relative = properties.get("relativeLocation")
    inner = relative.get("properties") if isinstance(relative, dict) else None
    if isinstance(inner, dict) and isinstance(inner.get("state"), str):
        return inner["state"]
    return None


def normalize_points(payload: object) -> GridResolution:
    properties = _properties(payload)
    grid_id = properties.get("gridId")
    grid_x = properties.get("gridX")
    grid_y = properties.get("gridY")
    if not isinstance(grid_id, str) or not 1 <= len(grid_id) <= 8:
        raise StormDataError("invalid_grid")
    if isinstance(grid_x, bool) or not isinstance(grid_x, int):
        raise StormDataError("invalid_grid")
    if isinstance(grid_y, bool) or not isinstance(grid_y, int):
        raise StormDataError("invalid_grid")
    forecast_url = safe_provider_url(properties.get("forecast"))
    hourly_url = safe_provider_url(properties.get("forecastHourly"))
    if forecast_url is None or hourly_url is None:
        raise StormDataError("invalid_grid_links")
    relative = properties.get("relativeLocation")
    relative_location = relative.get("properties") if isinstance(relative, dict) else {}
    return GridResolution(
        grid_id=grid_id,
        grid_x=grid_x,
        grid_y=grid_y,
        office=properties.get("gridId"),
        forecast_url=forecast_url,
        forecast_hourly_url=hourly_url,
        observation_stations_url=safe_provider_url(
            properties.get("observationStations")
        ),
        timezone=properties.get("timeZone")
        if isinstance(properties.get("timeZone"), str)
        else None,
        forecast_zone=_zone_identifier(properties.get("forecastZone")),
        county_zone=_zone_identifier(properties.get("county")),
        fire_weather_zone=_zone_identifier(properties.get("fireWeatherZone")),
        radar_station=properties.get("radarStation")
        if isinstance(properties.get("radarStation"), str)
        else None,
        relative_location={
            key: relative_location[key]
            for key in ("city", "state")
            if isinstance(relative_location, dict)
            and isinstance(relative_location.get(key), str)
        },
    )


def normalize_station(payload: object) -> StationRecord:
    properties = _properties(payload)
    identifier = properties.get("stationIdentifier")
    name = properties.get("name")
    if not isinstance(identifier, str) or not 1 <= len(identifier) <= 16:
        raise StormDataError("invalid_station")
    geometry = payload.get("geometry") if isinstance(payload, dict) else None
    coordinates = geometry.get("coordinates") if isinstance(geometry, dict) else None
    if not isinstance(coordinates, (list, tuple)) or len(coordinates) < 2:
        raise StormDataError("invalid_station_position")
    longitude, latitude = coordinates[0], coordinates[1]
    if not valid_position(latitude, longitude):
        raise StormDataError("invalid_station_position")
    elevation, elevation_unit = _quantity(properties.get("elevation"))
    county = properties.get("county")
    return StationRecord(
        provider=PROVIDER,
        station_identifier=identifier.strip().upper(),
        name=name if isinstance(name, str) and name.strip() else identifier,
        latitude=float(latitude),
        longitude=float(longitude),
        timezone=properties.get("timeZone")
        if isinstance(properties.get("timeZone"), str)
        else None,
        station_type=properties.get("stationType")
        if isinstance(properties.get("stationType"), str)
        else None,
        elevation_m=distance_m(elevation, elevation_unit),
        country=properties.get("country")
        if isinstance(properties.get("country"), str)
        else None,
        state=_station_state(properties),
        # NWS returns a zone URI in "county"; keep the identifier, not the URL.
        county=county
        if isinstance(county, str) and not county.startswith("http")
        else None,
        forecast_zone=_zone_identifier(properties.get("forecastZone")),
        county_zone=_zone_identifier(
            properties.get("countyZone") or properties.get("county")
        ),
        fire_weather_zone=_zone_identifier(properties.get("fireWeatherZone")),
        observation_url=observation_url(identifier.strip().upper()),
        source_metadata={
            key: value
            for key, value in properties.items()
            if key
            in {
                "county",
                "forecast",
                "countyZone",
                "fireWeatherZone",
                "type",
                "@id",
            }
            and isinstance(value, (str, int, float, bool, type(None)))
        },
    )


def normalize_observation(
    payload: object, station_identifier: str
) -> ObservationRecord:
    properties = _properties(payload)
    observed_at = parse_timestamp(properties.get("timestamp"))
    if observed_at is None:
        raise StormDataError("invalid_observation_time")
    temperature, temperature_unit = _quantity(properties.get("temperature"))
    dewpoint, dewpoint_unit = _quantity(properties.get("dewpoint"))
    humidity, humidity_unit = _quantity(properties.get("relativeHumidity"))
    wind_speed, wind_speed_unit = _quantity(properties.get("windSpeed"))
    wind_gust, wind_gust_unit = _quantity(properties.get("windGust"))
    wind_chill, wind_chill_unit = _quantity(properties.get("windChill"))
    heat_index, heat_index_unit = _quantity(properties.get("heatIndex"))
    pressure, pressure_unit = _quantity(properties.get("barometricPressure"))
    sea_level, sea_level_unit = _quantity(properties.get("seaLevelPressure"))
    visibility, visibility_unit = _quantity(properties.get("visibility"))
    wind_direction, _ = _quantity(properties.get("windDirection"))
    station_wind = properties.get("windDirection")
    wind_direction_deg = (
        float(wind_direction)
        if isinstance(wind_direction, (int, float))
        and not isinstance(wind_direction, bool)
        and 0 <= float(wind_direction) <= 360
        else compass_degrees(station_wind)
    )
    layers: list[dict] = []
    for layer in properties.get("cloudLayers") or []:
        if not isinstance(layer, dict):
            continue
        base, base_unit = _quantity(layer.get("base"))
        amount = layer.get("amount")
        layers.append(
            {
                "amount": amount if isinstance(amount, str) else None,
                "base_m": distance_m(base, base_unit),
            }
        )
    text_description = properties.get("textDescription")
    geometry = payload.get("geometry") if isinstance(payload, dict) else None
    coordinates = geometry.get("coordinates") if isinstance(geometry, dict) else None
    latitude = longitude = None
    if (
        isinstance(coordinates, (list, tuple))
        and len(coordinates) >= 2
        and valid_position(coordinates[1], coordinates[0])
    ):
        longitude, latitude = float(coordinates[0]), float(coordinates[1])
    return ObservationRecord(
        provider=PROVIDER,
        station_identifier=station_identifier,
        observed_at=observed_at,
        latitude=latitude,
        longitude=longitude,
        text_description=text_description
        if isinstance(text_description, str)
        else None,
        temperature_c=temperature_c(temperature, temperature_unit),
        dewpoint_c=temperature_c(dewpoint, dewpoint_unit),
        relative_humidity_pct=percentage(humidity),
        wind_direction_deg=wind_direction_deg,
        wind_speed_kmh=speed_kmh(wind_speed, wind_speed_unit),
        wind_gust_kmh=speed_kmh(wind_gust, wind_gust_unit),
        barometric_pressure_hpa=pressure_hpa(pressure, pressure_unit),
        sea_level_pressure_hpa=pressure_hpa(sea_level, sea_level_unit),
        visibility_m=distance_m(visibility, visibility_unit),
        wind_chill_c=temperature_c(wind_chill, wind_chill_unit),
        heat_index_c=temperature_c(heat_index, heat_index_unit),
        cloud_layers=layers,
        source_metadata={
            "icon": properties.get("icon")
            if isinstance(properties.get("icon"), str)
            else None,
            "present_weather": properties.get("presentWeather")
            if isinstance(properties.get("presentWeather"), list)
            else [],
            "observation_id": properties.get("@id")
            if isinstance(properties.get("@id"), str)
            else None,
        },
    )


def _alert_record(feature: object, scope: str) -> AlertRecord:
    if not isinstance(feature, dict):
        raise StormDataError("invalid_alert")
    properties = feature.get("properties")
    if not isinstance(properties, dict):
        raise StormDataError("invalid_alert")
    provider_id = properties.get("id")
    event = properties.get("event")
    if (
        not isinstance(provider_id, str)
        or not provider_id.strip()
        or len(provider_id) > MAX_ALERT_ID
    ):
        raise StormDataError("invalid_alert_id")
    if not isinstance(event, str) or not event.strip():
        raise StormDataError("invalid_alert_event")
    geocode = properties.get("geocode")
    zones = []
    if isinstance(geocode, dict) and isinstance(geocode.get("UGC"), list):
        zones = [item for item in geocode["UGC"] if isinstance(item, str)]
    geometry = feature.get("geometry")
    if geometry is not None and not valid_geojson_geometry(geometry):
        geometry = None
    parameters = properties.get("parameters")
    affected = properties.get("affectedZones")
    references = properties.get("references")
    normalized_references: list[dict] = []
    if isinstance(references, list):
        for item in references:
            if not isinstance(item, dict):
                continue
            normalized_references.append(
                {
                    "id": item.get("@id") if isinstance(item.get("@id"), str) else None,
                    "identifier": item.get("identifier")
                    if isinstance(item.get("identifier"), str)
                    else None,
                    "sender": item.get("sender")
                    if isinstance(item.get("sender"), str)
                    else None,
                    "sent": item.get("sent")
                    if isinstance(item.get("sent"), str)
                    else None,
                }
            )
    source_url = safe_provider_url(provider_id) or safe_provider_url(feature.get("id"))
    issuing_office = properties.get("senderName")
    zone_refs = alert_zone_refs(properties)
    return AlertRecord(
        provider=PROVIDER,
        provider_alert_id=provider_id.strip(),
        event=event.strip()[:160],
        scope=scope,
        headline=properties.get("headline")
        if isinstance(properties.get("headline"), str)
        else None,
        description=properties.get("description")
        if isinstance(properties.get("description"), str)
        else None,
        instruction=properties.get("instruction")
        if isinstance(properties.get("instruction"), str)
        else None,
        area_desc=properties.get("areaDesc")
        if isinstance(properties.get("areaDesc"), str)
        else None,
        severity=properties.get("severity")
        if isinstance(properties.get("severity"), str)
        else None,
        certainty=properties.get("certainty")
        if isinstance(properties.get("certainty"), str)
        else None,
        urgency=properties.get("urgency")
        if isinstance(properties.get("urgency"), str)
        else None,
        status=properties.get("status")
        if isinstance(properties.get("status"), str)
        else None,
        message_type=properties.get("messageType")
        if isinstance(properties.get("messageType"), str)
        else None,
        category=properties.get("category")
        if isinstance(properties.get("category"), str)
        else None,
        response=properties.get("response")
        if isinstance(properties.get("response"), str)
        else None,
        sender_name=properties.get("senderName")
        if isinstance(properties.get("senderName"), str)
        else None,
        issuing_office=issuing_office if isinstance(issuing_office, str) else None,
        sent_at=parse_timestamp(properties.get("sent")),
        effective_at=parse_timestamp(properties.get("effective")),
        onset_at=parse_timestamp(properties.get("onset")),
        expires_at=parse_timestamp(properties.get("expires")),
        ends_at=parse_timestamp(properties.get("ends")),
        zones=zones,
        zone_refs=zone_refs,
        parameters=parameters if isinstance(parameters, dict) else {},
        geometry=geometry,
        references=normalized_references,
        source_url=source_url,
        source_metadata={
            "references": normalized_references,
            "affected_zones": affected if isinstance(affected, list) else [],
            "zone_refs": zone_refs,
            "geocode": geocode if isinstance(geocode, dict) else {},
            "provider_url": source_url,
        },
    )


def normalize_alerts(payload: object, scope: str) -> AlertBatch:
    if not isinstance(payload, dict):
        raise StormDataError("unexpected_schema")
    features = payload.get("features")
    if not isinstance(features, list):
        raise StormDataError("unexpected_schema")
    accepted: dict[str, AlertRecord] = {}
    invalid = 0
    ignored = 0
    for feature in features:
        if not _operational_alert(feature):
            ignored += 1
            continue
        try:
            record = _alert_record(feature, scope)
        except StormDataError:
            invalid += 1
            continue
        previous = accepted.get(record.provider_alert_id)
        if (
            previous is None
            or (
                record.sent_at is not None
                and (previous.sent_at is None or record.sent_at > previous.sent_at)
            )
            or (record.cancelled and not previous.cancelled)
        ):
            accepted[record.provider_alert_id] = record
    return AlertBatch(
        records=list(accepted.values()), invalid_count=invalid, ignored_count=ignored
    )


def _operational_alert(feature: object) -> bool:
    """Return whether a CAP feature belongs in the operational alert archive.

    The NWS active feed also exposes test, exercise, draft and system messages.
    They are valid provider records but must never appear as live warnings.
    A missing status is accepted for compatibility with older fixtures; a
    non-empty status other than ACTUAL is not operational.
    """
    if not isinstance(feature, dict):
        return True
    properties = feature.get("properties")
    if not isinstance(properties, dict):
        return True
    status = properties.get("status")
    if not isinstance(status, str) or not status.strip():
        return True
    return status.strip().lower() == "actual"


def normalize_zone(payload: object, *, zone_type: str, zone_id: str) -> ZoneRecord:
    """Validate one official NWS zone boundary and preserve its provenance."""
    if zone_type not in ZONE_TYPES or not ZONE_ID.fullmatch(zone_id):
        raise StormDataError("invalid_zone")
    if not isinstance(payload, dict):
        raise StormDataError("unexpected_schema")
    properties = payload.get("properties")
    geometry = payload.get("geometry")
    if not isinstance(properties, dict) or not valid_geojson_geometry(geometry):
        raise StormDataError("invalid_zone_geometry")
    name = properties.get("name")
    state = properties.get("state")
    if not isinstance(name, str) or not name.strip() or len(name) > 160:
        raise StormDataError("invalid_zone_name")
    return ZoneRecord(
        provider=PROVIDER,
        zone_id=zone_id,
        zone_type=zone_type,
        name=name.strip(),
        state=state.strip().upper() if isinstance(state, str) else None,
        geometry=geometry,
        source_url=zone_url(zone_type, zone_id),
        source_metadata={
            "provider_id": payload.get("id")
            if isinstance(payload.get("id"), str)
            else None,
            "type": payload.get("type")
            if isinstance(payload.get("type"), str)
            else None,
            "forecast_office": properties.get("forecastOffice")
            if isinstance(properties.get("forecastOffice"), str)
            else None,
            "time_zone": properties.get("timeZone")
            if isinstance(properties.get("timeZone"), str)
            else None,
        },
    )


def _period_wind(period: dict) -> tuple[float | None, float | None, dict]:
    text = period.get("windSpeed")
    parsed = parse_wind_text(text)
    direction_text = period.get("windDirection")
    direction = compass_degrees(direction_text)
    metadata = {
        "wind_speed_text": text if isinstance(text, str) else None,
        "wind_direction_text": direction_text
        if isinstance(direction_text, str)
        else None,
    }
    if parsed is None:
        return None, direction, metadata
    low, high, midpoint = parsed
    metadata["wind_speed_range_kmh"] = [round(low, 2), round(high, 2)]
    return midpoint, direction, metadata


def _forecast_point(period: object) -> ForecastPoint:
    if not isinstance(period, dict):
        raise StormDataError("invalid_period")
    start = parse_timestamp(period.get("startTime"))
    if start is None:
        raise StormDataError("invalid_period_start")
    end = parse_timestamp(period.get("endTime"))
    unit = period.get("temperatureUnit")
    unit_code = f"wmoUnit:deg{unit.lower()}" if isinstance(unit, str) else None
    temperature = period.get("temperature")
    dewpoint, dewpoint_unit = _quantity(period.get("dewpoint"))
    humidity, _ = _quantity(period.get("relativeHumidity"))
    preposition, _ = _quantity(period.get("probabilityOfPrecipitation"))
    wind, direction, wind_metadata = _period_wind(period)
    short = period.get("shortForecast")
    metadata = {
        **wind_metadata,
        "name": period.get("name") if isinstance(period.get("name"), str) else None,
        "number": period.get("number")
        if isinstance(period.get("number"), int)
        else None,
        "icon": period.get("icon") if isinstance(period.get("icon"), str) else None,
    }
    return ForecastPoint(
        valid_at=start,
        valid_to=end,
        is_daytime=period.get("isDaytime")
        if isinstance(period.get("isDaytime"), bool)
        else None,
        temperature_c=temperature_c(temperature, unit_code),
        dewpoint_c=temperature_c(dewpoint, dewpoint_unit),
        relative_humidity_pct=percentage(humidity),
        precipitation_probability_pct=percentage(preposition),
        wind_speed_kmh=wind,
        wind_direction_deg=direction,
        short_forecast=short if isinstance(short, str) else None,
        source_metadata=metadata,
    )


def normalize_forecast(
    payload: object,
    *,
    product: str,
    model: str,
) -> ForecastBatch:
    properties = _properties(payload)
    periods = properties.get("periods")
    if not isinstance(periods, list) or not periods:
        raise StormDataError("empty_forecast")
    points: list[ForecastPoint] = []
    invalid = 0
    for period in periods:
        try:
            points.append(_forecast_point(period))
        except StormDataError:
            invalid += 1
    if not points:
        raise StormDataError("no_usable_forecast")
    points.sort(key=lambda point: point.valid_at)
    generated = parse_timestamp(properties.get("updateTime")) or parse_timestamp(
        properties.get("generatedAt")
    )
    return ForecastBatch(
        series=ForecastSeries(
            provider=PROVIDER,
            product="hourly" if product == "hourly" else "daily",
            points=points,
            model=model,
            issued_at=generated,
            source_metadata={
                "forecast_generator": properties.get("forecastGenerator")
                if isinstance(properties.get("forecastGenerator"), str)
                else None,
                "units": properties.get("units")
                if isinstance(properties.get("units"), str)
                else None,
                "update_time": properties.get("updateTime")
                if isinstance(properties.get("updateTime"), str)
                else None,
                "provider_id": payload.get("id")
                if isinstance(payload, dict) and isinstance(payload.get("id"), str)
                else None,
                "invalid_periods": invalid,
            },
        ),
        invalid_count=invalid,
    )


def normalize_forecast_timestamp(value: object) -> datetime | None:
    return parse_timestamp(value)
