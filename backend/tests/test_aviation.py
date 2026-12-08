import asyncio
import copy
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError
from sqlalchemy.dialects import postgresql

from app.aviation.collector import (
    AviationWeatherError,
    build_url,
    fetch_rows,
    normalize_rows,
)
from app.aviation.reference import (
    AIRPORT_COLUMNS,
    ReferenceDataError,
    load_bundled,
    load_download,
    parse_airport,
    parse_csv_rows,
    parse_runway,
)
from app.aviation.runway_inference import (
    AirportContext,
    Fix,
    RunwayContext,
    RunwayEndContext,
    assess_runways,
)
from app.aviation.traffic import (
    NAUTICAL_MILES_TO_METERS,
    positions,
    traffic_aircraft,
    within_radius,
)
from app.aviation.weather import (
    WeatherDataError,
    angular_difference,
    ceiling_from_clouds,
    derive_flight_category,
    flight_category_from_ceiling,
    flight_category_from_visibility,
    flight_category_limitation,
    forecast_status,
    metar_freshness,
    normalize_clouds,
    normalize_metar,
    normalize_taf,
    parse_visibility,
    wind_components,
)
from app.config import Settings

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 12, 7, 18, 5, tzinfo=UTC)
DATASET = load_bundled().dataset


@pytest.fixture
def weather():
    return json.loads((FIXTURES / "aviation_weather.json").read_text())


def test_bundled_reference_is_complete_for_the_configured_airports():
    report = load_bundled()
    assert report.dataset.source == "OurAirports"
    assert report.dataset.license == "Public Domain"
    assert report.dataset.airports_sha256
    assert report.missing == []
    assert {airport.icao for airport in report.airports} == {
        "KDCA",
        "KIAD",
        "KBWI",
        "KATL",
    }
    assert len(report.runways) == 16
    assert all(airport.elevation_m is not None for airport in report.airports)
    assert all(airport.timezone for airport in report.airports)
    assert {runway.airport_icao for runway in report.runways} == {
        "KDCA",
        "KIAD",
        "KBWI",
        "KATL",
    }


def test_reference_headings_are_true_headings_and_not_rounded_designators():
    report = load_bundled()
    runway = next(
        item
        for item in report.runways
        if item.airport_icao == "KDCA" and item.designation == "01/19"
    )
    # Published true heading 356° differs from the magnetic designator 01.
    assert runway.le.heading_true_deg == 356
    assert runway.he.heading_true_deg == 176
    assert runway.designation == "01/19"
    assert runway.le.ident == "01"


def test_closed_runway_status_and_geometry_come_from_the_reference():
    report = load_bundled()
    closed = [
        item for item in report.runways if item.airport_icao == "KBWI" and item.closed
    ]
    assert [item.designation for item in closed] == ["04/22"]
    assert all(item.geometry_available for item in report.runways)
    assert report.dataset.version.startswith("ourairports-")


def test_reference_validation_rejects_invalid_values_and_keeps_unknown_ones():
    problems: list[str] = []
    base = {
        "id": "999",
        "ident": "KTST",
        "type": "small_airport",
        "name": "Test Field",
        "latitude_deg": "38.9",
        "longitude_deg": "-77.1",
        "elevation_ft": "100",
        "iso_country": "US",
        "iso_region": "US-VA",
        "municipality": "Test",
        "scheduled_service": "no",
        "iata_code": "TST",
        "home_link": "https://example.com",
        "wikipedia_link": "javascript:alert(1)",
        "timezone": "America/New_York",
    }
    record = parse_airport(base, DATASET, problems)
    assert record is not None
    assert record.icao == "KTST"
    assert record.elevation_m == pytest.approx(30.5)
    assert record.wikipedia_link is None
    assert parse_airport({**base, "latitude_deg": "95"}, DATASET, problems) is None
    assert parse_airport({**base, "longitude_deg": "nan"}, DATASET, problems) is None
    assert parse_airport({**base, "name": ""}, DATASET, problems) is None
    assert parse_airport({**base, "iso_country": ""}, DATASET, problems) is None
    assert len(problems) >= 4


def test_runway_validation_handles_missing_endpoints_and_zero_measurements():
    problems: list[str] = []
    row = {
        "id": "1",
        "airport_ident": "KTST",
        "length_ft": "5000",
        "width_ft": "0",
        "surface": "asp",
        "lighted": "1",
        "closed": "0",
        "le_ident": "09",
        "le_latitude_deg": "38.9",
        "le_longitude_deg": "-77.1",
        "le_elevation_ft": "100",
        "le_heading_degT": "90",
        "le_displaced_threshold_ft": "500",
        "he_ident": "27",
        "he_latitude_deg": "",
        "he_longitude_deg": "",
        "he_elevation_ft": "",
        "he_heading_degT": "270",
        "he_displaced_threshold_ft": "",
    }
    runway = parse_runway(row, DATASET, problems)
    assert runway is not None
    assert runway.designation == "09/27"
    assert runway.length_m == pytest.approx(1524)
    assert runway.width_m is None
    assert runway.surface == "ASP"
    assert runway.le.heading_true_deg == 90
    assert runway.he.heading_true_deg == 270
    assert runway.he.latitude is None
    assert runway.geometry_available is False
    assert runway.le.displaced_threshold_m == pytest.approx(152.4)
    missing = parse_runway({**row, "le_ident": "", "he_ident": ""}, DATASET, problems)
    assert missing is None
    invalid_heading = parse_runway({**row, "le_heading_degT": "400"}, DATASET, problems)
    assert invalid_heading.le.heading_true_deg is None


def test_reference_schema_changes_fail_before_any_write():
    with pytest.raises(ReferenceDataError, match="schema changed"):
        parse_csv_rows("id,ident\n1,KTST\n", AIRPORT_COLUMNS)


def test_downloaded_reference_selects_only_requested_airports():
    airports = (
        "id,ident,type,name,latitude_deg,longitude_deg,elevation_ft,"
        "iso_country,iso_region,municipality,scheduled_service,iata_code,"
        "home_link,wikipedia_link\n"
        "1,KTST,small_airport,Test Field,38.9,-77.1,100,US,US-VA,Test,no,TST,,\n"
        "2,KOTH,small_airport,Other Field,39.9,-78.1,200,US,US-VA,Other,yes,OTH,,\n"
    )
    runways = (
        "id,airport_ident,length_ft,width_ft,surface,lighted,closed,"
        "le_ident,le_latitude_deg,le_longitude_deg,le_elevation_ft,"
        "le_heading_degT,le_displaced_threshold_ft,he_ident,he_latitude_deg,"
        "he_longitude_deg,he_elevation_ft,he_heading_degT,"
        "he_displaced_threshold_ft\n"
        "10,KTST,5000,100,ASP,1,0,09,38.9,-77.1,100,90,,27,38.92,-77.1,"
        "100,270,\n"
        "11,KOTH,4000,100,ASP,0,0,01,39.9,-78.1,200,10,,19,39.92,-78.1,"
        "200,190,\n"
    )
    report = load_download(airports, runways, ["KTST", "KXXX"])
    assert [airport.icao for airport in report.airports] == ["KTST"]
    assert [runway.source_id for runway in report.runways] == ["10"]
    assert report.missing == ["KXXX"]
    assert report.dataset.airports_sha256


@pytest.mark.parametrize(
    ("raw", "miles", "qualifier"),
    [
        ("10+", 10, "greater_than"),
        ("P6SM", 6, "greater_than"),
        ("M1/4", 0.25, "less_than"),
        ("1 1/2", 1.5, None),
        ("3/4", 0.75, None),
        ("0.25", 0.25, None),
        ("10", 10, None),
        (7, 7, None),
        ("", None, None),
        ("invalid", None, None),
        ("1/0", None, None),
        (True, None, None),
        (-1, None, None),
        (101, None, None),
    ],
)
def test_visibility_parsing_preserves_qualifiers(raw, miles, qualifier):
    parsed, parsed_qualifier = parse_visibility(raw)
    assert parsed == miles
    assert parsed_qualifier == qualifier


@pytest.mark.parametrize(
    ("ceiling", "expected"),
    [
        (None, None),
        (0, "LIFR"),
        (499, "LIFR"),
        (500, "IFR"),
        (999, "IFR"),
        (1000, "MVFR"),
        (3000, "MVFR"),
        (3001, "VFR"),
    ],
)
def test_ceiling_category_boundaries(ceiling, expected):
    assert flight_category_from_ceiling(ceiling) == expected


@pytest.mark.parametrize(
    ("visibility", "qualifier", "expected"),
    [
        (0, None, "LIFR"),
        (0.9, None, "LIFR"),
        (1, None, "IFR"),
        (2.9, None, "IFR"),
        (3, None, "MVFR"),
        (5, None, "MVFR"),
        (5.1, None, "VFR"),
        (10, None, "VFR"),
        (5, "greater_than", "VFR"),
        (5, "less_than", "MVFR"),
        (1, "less_than", "LIFR"),
    ],
)
def test_visibility_category_boundaries(visibility, qualifier, expected):
    assert flight_category_from_visibility(visibility, qualifier) == expected


def test_ceiling_uses_lowest_broken_or_overcast_layer_and_vertical_visibility():
    layers, available = normalize_clouds(
        [
            {"cover": "FEW", "base": 500},
            {"cover": "SCT", "base": 1200},
            {"cover": "BKN", "base": 2000},
            {"cover": "OVC", "base": 5000},
        ]
    )
    assert available is True
    assert ceiling_from_clouds(layers) == 2000
    assert ceiling_from_clouds(layers, 300) == 300
    scattered, _ = normalize_clouds([{"cover": "SCT", "base": 400}])
    assert ceiling_from_clouds(scattered) is None
    assert normalize_clouds(None) == ([], False)


def test_vertical_visibility_does_not_hide_a_lower_broken_layer():
    layers, _ = normalize_clouds([{"cover": "BKN", "base": 1000}])
    assert ceiling_from_clouds(layers, 5000) == 1000


def test_cloud_availability_is_retained_for_limitation_reporting(weather):
    report = normalize_metar(weather["metar"][0], NOW)
    assert report.source_metadata["clouds_available"] is True
    missing = copy.deepcopy(weather["metar"][0])
    missing.pop("clouds")
    absent = normalize_metar(missing, NOW)
    assert absent.source_metadata["clouds_available"] is False


def test_airport_proximity_uses_geography_and_nautical_miles():
    compiled = str(
        within_radius(
            positions.c.location,
            -77.04,
            38.85,
            10 * NAUTICAL_MILES_TO_METERS,
        ).compile(dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True})
    )
    assert "ST_DWithin" in compiled
    assert "geography" in compiled.lower()
    assert "18520" in compiled


def test_traffic_page_applies_bounded_filters_offset_and_order():
    captured = {}

    class Rows:
        def mappings(self):
            return []

    class Connection:
        def execute(self, statement):
            captured["statement"] = statement
            return Rows()

    rows, truncated = traffic_aircraft(
        Connection(),
        -77.04,
        38.85,
        10,
        q="test",
        ground="false",
        sort="altitude",
        limit=25,
        offset=50,
    )
    assert rows == []
    assert truncated is False
    sql = str(
        captured["statement"].compile(
            dialect=postgresql.dialect(), compile_kwargs={"literal_binds": True}
        )
    )
    assert "ST_DWithin" in sql
    assert "ILIKE" in sql
    assert "on_ground IS false" in sql
    assert "barometric_altitude_m DESC NULLS LAST" in sql
    assert "LIMIT 26" in sql
    assert "OFFSET 50" in sql


def test_flight_category_never_asserts_vfr_from_incomplete_measurements():
    assert derive_flight_category(800, None, clouds_available=True) == (
        "IFR",
        "derived",
    )
    assert derive_flight_category(5000, None, clouds_available=True) == (
        None,
        "insufficient",
    )
    assert derive_flight_category(None, 10, clouds_available=False) == (
        None,
        "insufficient",
    )
    assert derive_flight_category(None, 10, clouds_available=True) == (
        "VFR",
        "derived",
    )
    assert derive_flight_category(3000, 6, clouds_available=True) == (
        "MVFR",
        "derived",
    )


def test_partial_derived_categories_explain_missing_measurements():
    assert "visibility" in flight_category_limitation("derived", None, 800, True)
    assert "ceiling/cloud" in flight_category_limitation("derived", 2, None, False)
    assert flight_category_limitation("derived", 2, None, True) is None
    assert flight_category_limitation("provider", None, None, False) is None


def test_recorded_metar_normalization(weather):
    report = normalize_metar(weather["metar"][0], NOW)
    assert report.icao == "KDCA"
    assert report.report_type == "METAR"
    assert report.observation_time == datetime(2026, 12, 7, 17, 52, tzinfo=UTC)
    assert report.report_time == datetime(2026, 12, 7, 18, 0, tzinfo=UTC)
    assert report.raw_text.startswith("METAR KDCA 071752Z")
    assert report.is_correction is False
    assert (report.wind_direction_deg, report.wind_speed_kt, report.wind_gust_kt) == (
        300,
        15,
        28,
    )
    assert report.visibility_sm == 10
    assert report.visibility_qualifier == "greater_than"
    assert report.temperature_c == 16.1
    assert report.dewpoint_c == 0.6
    assert report.altimeter_hpa == 1010.9
    assert report.altimeter_inhg == pytest.approx(29.85, abs=0.01)
    assert report.ceiling_ft_agl is None
    assert report.clouds_available is True
    assert len(report.cloud_layers) == 2
    assert report.flight_category == "VFR"
    assert report.flight_category_source == "provider"


def test_missing_metar_fields_remain_unknown_and_corrections_are_detected(weather):
    row = {
        **weather["metar"][0],
        "temp": None,
        "dewp": None,
        "wdir": None,
        "wspd": None,
        "wgst": None,
        "visib": None,
        "altim": None,
        "clouds": [],
        "fltCat": None,
        "rawOb": "METAR KDCA 071752Z COR 30015KT 16/01 A2985",
    }
    report = normalize_metar(row, NOW)
    assert report.temperature_c is None
    assert report.visibility_sm is None
    assert report.altimeter_hpa is None
    assert report.is_correction is True
    assert report.wind_direction_deg is None
    assert report.wind_speed_kt is None
    assert report.flight_category_source == "insufficient"


def test_invalid_metar_records_are_rejected():
    with pytest.raises(WeatherDataError, match="invalid_metar_station"):
        normalize_metar({"icaoId": "BAD", "obsTime": 1796665920}, NOW)
    with pytest.raises(WeatherDataError, match="missing_raw_metar"):
        normalize_metar({"icaoId": "KDCA", "obsTime": 1796665920}, NOW)
    with pytest.raises(WeatherDataError, match="missing_observation_time"):
        normalize_metar({"icaoId": "KDCA", "rawOb": "METAR"}, NOW)


def test_variable_wind_range_is_read_from_the_raw_report(weather):
    row = {
        **weather["metar"][0],
        "rawOb": "METAR KDCA 071752Z VRB05KT 180V240 10SM FEW050 16/01 A2985",
        "wdir": None,
        "wspd": 5,
    }
    report = normalize_metar(row, NOW)
    assert report.wind_direction_deg is None
    assert (report.wind_variable_from_deg, report.wind_variable_to_deg) == (
        180,
        240,
    )
    components = wind_components(None, 5, 10)
    assert components.variable is True and components.available is False


def test_correction_replaces_the_same_observation_and_blocks_regression(weather):
    base = weather["metar"][0]
    corrected = {
        **base,
        "rawOb": base["rawOb"].replace("METAR KDCA", "METAR KDCA COR"),
        "reportTime": "2026-12-07T18:08:00.000Z",
    }
    batch = normalize_rows("metar", [base, corrected], NOW)
    assert len(batch.records) == 1
    assert batch.records[0].is_correction is True
    reverse = normalize_rows("metar", [corrected, base], NOW)
    assert len(reverse.records) == 1
    assert reverse.records[0].is_correction is True
    assert reverse.records[0].raw_text == batch.records[0].raw_text


def test_partial_station_coverage_and_invalid_rows_are_counted(weather):
    batch = normalize_rows(
        "metar",
        [weather["metar"][0], {"icaoId": "BOGUS"}, "not-a-record"],
        NOW,
    )
    assert batch.stations == {"KDCA"}
    assert batch.valid_stations == {"KDCA"}
    assert batch.invalid == 2


def test_recorded_taf_groups_keep_prevailing_periods_and_validity(weather):
    forecast = normalize_taf(weather["taf"][0], NOW)
    assert forecast.icao == "KATL"
    assert forecast.raw_text.startswith("TAF KATL 071726Z")
    assert forecast.is_amendment is False
    assert forecast.is_cancelled is False
    assert len(forecast.periods) == 4
    assert all(period["kind"] == "prevailing" for period in forecast.periods)
    assert forecast.periods[0]["from"] == "2026-12-07T18:00:00+00:00"
    assert forecast.periods[0]["to"] == "2026-12-07T21:00:00+00:00"
    assert forecast.periods[1]["from"] == forecast.periods[0]["to"]
    # A 3,000 ft broken ceiling is MVFR even when visibility is unrestricted.
    assert forecast.periods[0]["ceiling_ft_agl"] == 3000
    assert forecast.periods[0]["flight_category"] == "MVFR"
    assert forecast.periods[1]["flight_category"] == "VFR"


def test_temporary_probabilistic_and_cancelled_forecasts_are_distinguished(weather):
    row = json.loads(json.dumps(weather["taf"][0]))
    row["rawTAF"] = row["rawTAF"].replace("TAF KATL", "TAF AMD KATL")
    row["fcsts"].append(
        {
            "timeFrom": 1796680000,
            "timeTo": 1796687200,
            "fcstChange": "TEMPO",
            "probability": None,
            "wdir": 280,
            "wspd": 20,
            "wgst": 35,
            "visib": "2",
            "vertVis": None,
            "wxString": "TSRA",
            "clouds": [{"cover": "BKN", "base": 800, "type": None}],
        }
    )
    row["fcsts"].append(
        {
            "timeFrom": 1796690000,
            "timeTo": 1796693600,
            "fcstChange": None,
            "probability": 30,
            "wdir": 300,
            "wspd": 12,
            "visib": "3",
            "clouds": [{"cover": "OVC", "base": 1200, "type": None}],
        }
    )
    forecast = normalize_taf(row, NOW)
    kinds = [period["kind"] for period in forecast.periods]
    assert "tempo" in kinds and "prob" in kinds
    temporary = next(period for period in forecast.periods if period["kind"] == "tempo")
    assert temporary["flight_category"] == "IFR"
    assert temporary["weather"] == "TSRA"
    assert forecast.is_amendment is True
    assert (
        normalize_taf({**row, "rawTAF": "TAF KATL 071726Z CNL"}, NOW).is_cancelled
        is True
    )


def test_forecast_status_and_metar_freshness_boundaries():
    valid_from = datetime(2026, 12, 7, 18, tzinfo=UTC)
    valid_to = valid_from + timedelta(hours=24)
    assert forecast_status(valid_from, valid_to, valid_from - timedelta(1)) == (
        "upcoming"
    )
    assert forecast_status(valid_from, valid_to, valid_from) == "valid"
    assert forecast_status(valid_from, valid_to, valid_to) == "valid"
    assert forecast_status(valid_from, valid_to, valid_to + timedelta(1)) == ("expired")
    observed = datetime(2026, 12, 7, 12, tzinfo=UTC)
    assert metar_freshness(observed, observed + timedelta(minutes=75))[0] == "recent"
    assert metar_freshness(observed, observed + timedelta(minutes=76))[0] == "aging"
    assert metar_freshness(observed, observed + timedelta(minutes=120))[0] == "aging"
    assert metar_freshness(observed, observed + timedelta(minutes=121))[0] == "stale"


def test_wind_components_cover_primary_geometries_and_gusts():
    direct = wind_components(360, 20, 360)
    assert direct.headwind_kt == 20 and direct.crosswind_kt == 0
    tail = wind_components(180, 20, 360)
    assert tail.headwind_kt == -20
    right = wind_components(90, 20, 360)
    assert right.crosswind_kt == 20
    left = wind_components(270, 20, 360)
    assert left.crosswind_kt == -20
    quartering = wind_components(320, 15, 10)
    assert quartering.headwind_kt == pytest.approx(9.64, abs=0.01)
    assert quartering.crosswind_kt == pytest.approx(-11.49, abs=0.01)
    wrapped = wind_components(350, 20, 10)
    assert wrapped.headwind_kt == pytest.approx(18.79, abs=0.01)
    assert wrapped.crosswind_kt == pytest.approx(-6.84, abs=0.01)
    calm = wind_components(0, 0, 360)
    assert calm.calm is True and calm.headwind_kt == 0 and calm.available is True
    variable = wind_components(None, 12, 360)
    assert variable.variable is True and variable.headwind_kt is None
    variable_range = wind_components(310, 12, 360, variable=True)
    assert variable_range.variable is True and variable_range.headwind_kt is None
    assert variable_range.reason == "variable_direction"
    missing_heading = wind_components(320, 12, None)
    assert missing_heading.available is False
    assert missing_heading.reason == "missing_heading"
    gusts = wind_components(320, 15, 10, 30)
    assert gusts.headwind_kt == pytest.approx(9.64, abs=0.01)
    assert gusts.gust_headwind_kt == pytest.approx(19.28, abs=0.01)
    assert gusts.gust_crosswind_kt == pytest.approx(-22.98, abs=0.01)


def test_angular_difference_uses_signed_wraparound():
    assert angular_difference(350, 10) == -20
    assert angular_difference(10, 350) == 20
    assert angular_difference(180, 0) == 180
    assert angular_difference(0, 180) == 180


def test_aviation_settings_parse_and_validate(monkeypatch):
    monkeypatch.setenv("NEXUS_DB_PASSWORD", "local-test-credential-not-for-production")
    monkeypatch.setenv("NEXUS_AIRPORTS", "kdca, kiad")
    settings = Settings()
    assert settings.airports == ["KDCA", "KIAD"]
    assert settings.aviation_metar_interval_seconds == 600
    assert settings.aviation_taf_interval_seconds == 1800
    assert settings.aviation_metar_retention_days == 30
    with pytest.raises(ValidationError, match="recent_minutes"):
        Settings(
            aviation_metar_recent_minutes=130,
            aviation_metar_stale_minutes=120,
        )
    with pytest.raises(ValidationError, match="unique"):
        Settings(airports=["KDCA", "KDCA"])


def test_provider_urls_batch_all_airports_and_use_documented_parameters():
    assert build_url("metar", ["KDCA", "KIAD"], 2) == (
        "https://aviationweather.gov/api/data/metar?ids=KDCA,KIAD&format=json&hours=2"
    )
    assert build_url("taf", ["KDCA"], 2) == (
        "https://aviationweather.gov/api/data/taf?ids=KDCA&format=json"
    )


def test_provider_204_retry_cooldown_and_schema_handling():
    throttle_headers: list[str | None] = []
    delays: list[float] = []
    attempts = {"count": 0}

    def respond(request):
        attempts["count"] += 1
        if attempts["count"] == 1:
            return httpx.Response(500, headers={"Retry-After": "1"})
        return httpx.Response(200, json=[{"icaoId": "KDCA"}])

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
            return await fetch_rows(
                client,
                "metar",
                ["KDCA"],
                timeout=1,
                attempts=2,
                metar_lookback_hours=2,
                sleep=lambda value: delays.append(value) or asyncio.sleep(0),
                jitter=lambda: 1.0,
                on_throttled=throttle_headers.append,
            )

    rows = asyncio.run(run())
    assert rows == [{"icaoId": "KDCA"}]
    assert attempts["count"] == 2
    assert delays == [1.0]

    def empty(request):
        return httpx.Response(204)

    async def no_content():
        async with httpx.AsyncClient(transport=httpx.MockTransport(empty)) as client:
            return await fetch_rows(
                client,
                "taf",
                ["KDCA"],
                timeout=1,
                attempts=1,
                metar_lookback_hours=2,
            )

    assert asyncio.run(no_content()) == []

    def throttled(request):
        return httpx.Response(429, headers={"Retry-After": "120"})

    async def no_retry_after_throttle():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(throttled)
        ) as client:
            await fetch_rows(
                client,
                "metar",
                ["KDCA"],
                timeout=1,
                attempts=4,
                metar_lookback_hours=2,
                on_throttled=lambda header: throttle_headers.append(header),
            )

    with pytest.raises(AviationWeatherError, match="http_429"):
        asyncio.run(no_retry_after_throttle())
    assert throttle_headers == ["120"]

    def bad_schema(request):
        return httpx.Response(200, json={"status": "error", "error": "bad"})

    async def schema():
        async with httpx.AsyncClient(
            transport=httpx.MockTransport(bad_schema)
        ) as client:
            await fetch_rows(
                client,
                "metar",
                ["KDCA"],
                timeout=1,
                attempts=1,
                metar_lookback_hours=2,
            )

    with pytest.raises(AviationWeatherError, match="provider_error"):
        asyncio.run(schema())


AIRPORT = AirportContext("KTST", 38.85, -77.04, 5.0)
RUNWAY = RunwayContext(
    id=1,
    designation="01/19",
    closed=False,
    le=RunwayEndContext("01", 38.84, -77.04, 5.0, 356.0),
    he=RunwayEndContext("19", 38.87, -77.04, 5.0, 176.0),
)
PARALLEL = RunwayContext(
    id=2,
    designation="01L/19R",
    closed=False,
    le=RunwayEndContext("01L", 38.84, -77.045, 5.0, 356.0),
    he=RunwayEndContext("19R", 38.87, -77.045, 5.0, 176.0),
)
PARALLEL_EAST = RunwayContext(
    id=3,
    designation="01R/19L",
    closed=False,
    le=RunwayEndContext("01R", 38.84, -77.035, 5.0, 356.0),
    he=RunwayEndContext("19L", 38.87, -77.035, 5.0, 176.0),
)
CROSSING = RunwayContext(
    id=4,
    designation="10/28",
    closed=False,
    le=RunwayEndContext("10", 38.85, -77.08, 5.0, 100.0),
    he=RunwayEndContext("28", 38.85, -77.0, 5.0, 280.0),
)


def make_fix(
    identifier="a1",
    *,
    minutes=0,
    latitude=38.85,
    longitude=-77.04,
    track=356.0,
    altitude=305.0,
    vertical=-2.0,
    on_ground=False,
    speed=70.0,
    geometric=True,
):
    return Fix(
        identifier=identifier,
        callsign="TEST",
        latitude=latitude,
        longitude=longitude,
        observed_at=NOW - timedelta(minutes=minutes),
        track_deg=track,
        barometric_altitude_m=None if geometric else altitude,
        geometric_altitude_m=altitude if geometric else None,
        vertical_rate_mps=vertical,
        ground_speed_mps=speed,
        on_ground=on_ground,
    )


def assess(fixes, runways=None, *, hours=6, airports=None, airport=AIRPORT):
    return assess_runways(
        airport,
        runways or [RUNWAY],
        fixes,
        now=NOW,
        hours=hours,
        radius_nm=3,
        generated_at=NOW,
        nearby_airports=airports,
    )


def test_supported_aligned_tracks_produce_low_evidence():
    result = assess(
        [
            make_fix("a1", minutes=0),
            make_fix("a1", minutes=10),
            make_fix("a2", minutes=5, latitude=38.855),
        ]
    )
    assert result["evidence_quality"] == "low"
    assert result["candidates"][0]["runway_end"] == "01"
    assert result["candidates"][0]["supporting_observations"] == 3
    assert result["candidates"][0]["distinct_aircraft"] == 2
    assert result["candidates"][0]["altitude_references"] == ["geometric"]
    assert result["directional_inference"]["supported"] is False
    assert "not official runway status" in result["explanation"]


def test_single_nearby_position_is_insufficient_evidence():
    result = assess([make_fix()])
    assert result["evidence_quality"] == "insufficient"
    assert result["candidates"][0]["evidence_quality"] == "insufficient"
    assert "too few" in (result["insufficient_reason"] or "")


def test_incompatible_heading_and_overflights_are_rejected():
    result = assess(
        [
            make_fix("a1", track=90),
            make_fix("a2", track=270),
            make_fix("a3", track=356, altitude=5000),
        ]
    )
    assert result["candidates"] == []
    assert result["conflicts"]["incompatible_heading"] == 2
    assert result["conflicts"]["overflights"] == 1
    assert result["evidence_quality"] == "insufficient"


def test_parallel_runways_produce_ambiguity_instead_of_one_choice():
    result = assess(
        [
            make_fix("a1", minutes=0, longitude=-77.04),
            make_fix("a1", minutes=10, longitude=-77.04),
            make_fix("a2", minutes=5, longitude=-77.04),
        ],
        [PARALLEL, PARALLEL_EAST],
    )
    assert result["ambiguity"]["ambiguous"] is True
    assert len(result["ambiguity"]["candidate_runways"]) == 2
    assert result["evidence_quality"] == "low"


def test_contradictory_altitude_trend_is_rejected_as_conflicting_evidence():
    result = assess(
        [
            make_fix("a1", minutes=2, altitude=305, vertical=-2),
            make_fix("a2", minutes=1),
            make_fix("a2", minutes=3),
            # Same aircraft climbs 1.6 km while both reports claim a descent.
            make_fix("a1", minutes=0, altitude=1900, vertical=-2),
        ]
    )
    assert result["conflicts"]["contradictory_altitude_trend"] >= 1
    assert result["candidates"][0]["supporting_observations"] <= 3


def test_impossible_same_aircraft_jump_is_rejected():
    result = assess(
        [
            make_fix("a1", minutes=0.05, latitude=38.84),
            make_fix("a1", minutes=0.033, latitude=38.849),
            make_fix("a2", minutes=1),
            make_fix("a2", minutes=3),
        ]
    )
    assert result["conflicts"]["impossible_sequence"] >= 1


def test_intersecting_runways_can_support_more_than_one_direction():
    result = assess(
        [
            make_fix("a1", minutes=0, longitude=-77.05, track=100),
            make_fix("a2", minutes=4, longitude=-77.05, track=100),
            make_fix("a3", minutes=8, longitude=-77.05, track=100),
            make_fix("a1", minutes=12, longitude=-77.04, track=356),
            make_fix("a2", minutes=16, longitude=-77.04, track=356),
            make_fix("a3", minutes=20, longitude=-77.04, track=356),
        ],
        [RUNWAY, CROSSING],
    )
    ends = {candidate["runway_end"] for candidate in result["candidates"]}
    assert ends == {"01", "10"}
    assert result["ambiguity"]["ambiguous"] is True


def test_large_time_gaps_and_stale_observations_are_insufficient():
    gap = assess(
        [
            make_fix("a1", minutes=0),
            make_fix("a2", minutes=90),
            make_fix("a1", minutes=180),
        ]
    )
    assert gap["evidence_quality"] == "insufficient"
    stale = assess(
        [
            make_fix("a1", minutes=600),
            make_fix("a2", minutes=610),
            make_fix("a1", minutes=620),
        ],
        hours=6,
    )
    assert stale["candidates"] == []
    assert "No confirmed airborne observations" in stale["insufficient_reason"]


def test_altitude_reference_handling_and_contradictions():
    approximate = assess(
        [
            make_fix("a1", minutes=0, geometric=False),
            make_fix("a2", minutes=5, geometric=False),
            make_fix("a1", minutes=10, geometric=False),
        ]
    )
    candidate = approximate["candidates"][0]
    assert candidate["altitude_references"] == ["barometric_approximate"]
    missing = assess(
        [
            make_fix("a1", minutes=0, altitude=None, geometric=False),
            make_fix("a2", minutes=5, altitude=None, geometric=False),
            make_fix("a1", minutes=10, altitude=None, geometric=False),
        ]
    )
    assert missing["candidates"][0]["altitude_references"] == []
    high_elevation_runway = RunwayContext(
        id=7,
        designation="01/19",
        closed=False,
        le=RunwayEndContext("01", 38.84, -77.04, None, 356.0),
        he=RunwayEndContext("19", 38.87, -77.04, None, 176.0),
    )
    high_airport = assess(
        [
            make_fix("a1", minutes=0, altitude=0, geometric=True),
            make_fix("a2", minutes=5, altitude=0, geometric=True),
        ],
        [high_elevation_runway],
        airport=AirportContext("KTHI", 38.85, -77.04, 400.0),
    )
    assert high_airport["conflicts"]["below_airport_elevation"] >= 1


def test_ground_estimated_and_nearby_airport_observations_are_excluded():
    ground = assess(
        [
            make_fix("a1", minutes=0, on_ground=True),
            make_fix("a2", minutes=5, on_ground=True),
        ]
    )
    assert ground["excluded_ground_observations"] == 2
    assert ground["candidates"] == []
    interfered = assess(
        [
            make_fix("a1", minutes=0, latitude=38.82, longitude=-77.04),
            make_fix("a2", minutes=5, latitude=38.82, longitude=-77.04),
        ],
        airports=[AirportContext("KNEAR", 38.821, -77.04, 5.0)],
    )
    assert interfered["conflicts"]["nearby_airport_interference"] == 2
    assert interfered["candidates"] == []


def test_closed_runways_are_never_inferred_and_are_counted():
    closed = RunwayContext(
        id=9,
        designation="04/22",
        closed=True,
        le=RunwayEndContext("04", 38.84, -77.04, 5.0, 356.0),
        he=RunwayEndContext("22", 38.87, -77.04, 5.0, 176.0),
    )
    result = assess(
        [
            make_fix("a1", minutes=0),
            make_fix("a2", minutes=5),
            make_fix("a1", minutes=10),
        ],
        [closed],
    )
    assert result["candidates"] == []
    assert result["closed_runways"] == ["04/22"]
    assert result["conflicts"]["closed_runway_alignments"] == 3


def test_missing_track_is_reported_as_a_conflict():
    result = assess(
        [
            make_fix("a1", minutes=0, track=None),
            make_fix("a2", minutes=5, track=None),
        ]
    )
    assert result["conflicts"]["missing_track"] == 2
    assert result["candidates"] == []
