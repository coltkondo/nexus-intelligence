"""Reproducible OurAirports reference ingestion.

The bundled extract is generated from the public OurAirports CSVs. Downloads are
validated in full before any row is written, so a failed or truncated download
cannot delete or replace valid reference data.
"""

import argparse
import csv
import hashlib
import json
import sys
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import urlparse

import httpx
from geoalchemy2 import WKTElement
from sqlalchemy import Connection, Engine, delete, select, text, update
from sqlalchemy.dialects.postgresql import insert

from app.aviation.models import Airport, AirportDataset, AirportRunway
from app.config import Settings
from app.db import make_engine

SOURCE = "OurAirports"
SOURCE_URL = "https://ourairports.com/data/"
DICTIONARY_URL = "https://ourairports.com/help/data-dictionary.html"
LICENSE = "Public Domain"
AIRPORTS_URL = "https://davidmegginson.github.io/ourairports-data/airports.csv"
RUNWAYS_URL = "https://davidmegginson.github.io/ourairports-data/runways.csv"
BUNDLED = Path(__file__).resolve().parents[1] / "data" / "airports-2026-12-07.json"
MAX_DOWNLOAD_BYTES = 64 * 1024 * 1024
AIRPORT_TYPES = {
    "large_airport",
    "medium_airport",
    "small_airport",
    "heliport",
    "seaplane_base",
    "balloonport",
    "closed",
}
AIRPORT_COLUMNS = {
    "id",
    "ident",
    "type",
    "name",
    "latitude_deg",
    "longitude_deg",
    "elevation_ft",
    "iso_country",
    "iso_region",
    "municipality",
    "scheduled_service",
    "iata_code",
    "home_link",
    "wikipedia_link",
}
RUNWAY_COLUMNS = {
    "id",
    "airport_ident",
    "length_ft",
    "width_ft",
    "surface",
    "lighted",
    "closed",
    "le_ident",
    "le_latitude_deg",
    "le_longitude_deg",
    "le_elevation_ft",
    "le_heading_degT",
    "le_displaced_threshold_ft",
    "he_ident",
    "he_latitude_deg",
    "he_longitude_deg",
    "he_elevation_ft",
    "he_heading_degT",
    "he_displaced_threshold_ft",
}
FEET_TO_METERS = 0.3048


class ReferenceDataError(Exception):
    """A safe description of invalid or unavailable reference data."""


@dataclass(frozen=True)
class ReferenceDataset:
    source: str
    source_url: str
    dictionary_url: str | None
    license: str
    version: str
    retrieved_at: datetime
    airports_sha256: str | None
    runways_sha256: str | None


@dataclass(frozen=True)
class RunwayEnd:
    ident: str | None
    latitude: float | None
    longitude: float | None
    elevation_m: float | None
    heading_true_deg: float | None
    displaced_threshold_m: float | None


@dataclass(frozen=True)
class AirportRecord:
    icao: str
    iata: str | None
    name: str
    municipality: str | None
    iso_country: str
    country: str
    iso_region: str | None
    latitude: float
    longitude: float
    elevation_m: float | None
    airport_type: str
    timezone: str | None
    scheduled_service: bool
    home_link: str | None
    wikipedia_link: str | None
    source_id: str


@dataclass(frozen=True)
class RunwayRecord:
    airport_icao: str
    source_id: str
    designation: str
    length_m: float | None
    width_m: float | None
    surface: str | None
    lighted: bool
    closed: bool
    le: RunwayEnd
    he: RunwayEnd

    @property
    def geometry_available(self) -> bool:
        return (
            self.le.latitude is not None
            and self.le.longitude is not None
            and self.he.latitude is not None
            and self.he.longitude is not None
        )


@dataclass
class ReferenceReport:
    dataset: ReferenceDataset
    airports: list[AirportRecord] = field(default_factory=list)
    runways: list[RunwayRecord] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)

    def summary(self) -> dict:
        return {
            "source": self.dataset.source,
            "version": self.dataset.version,
            "retrieved_at": self.dataset.retrieved_at.isoformat(),
            "airports": len(self.airports),
            "runways": len(self.runways),
            "runways_without_geometry": sum(
                not runway.geometry_available for runway in self.runways
            ),
            "missing": self.missing,
            "problems": self.problems[:20],
            "problem_count": len(self.problems),
        }


def _text(value: object, limit: int) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip()
    if not cleaned or len(cleaned) > limit or not cleaned.isprintable():
        return None
    return cleaned


def _number(value: object, minimum: float, maximum: float) -> float | None:
    if isinstance(value, str):
        try:
            value = float(value.strip())
        except ValueError:
            return None
    if type(value) not in (int, float):
        return None
    number = float(value)
    if not minimum <= number <= maximum:
        return None
    return number


def _feet(value: object, minimum: float, maximum: float) -> float | None:
    number = _number(value, minimum, maximum)
    return None if number is None else round(number * FEET_TO_METERS, 1)


def _link(value: object) -> str | None:
    cleaned = _text(value, 255)
    if cleaned is None:
        return None
    parsed = urlparse(cleaned)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    if parsed.username or parsed.password:
        return None
    return cleaned


def _timezone(value: object) -> str | None:
    cleaned = _text(value, 64)
    if cleaned is None:
        return None
    allowed = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_+-/")
    if cleaned[0] in "+-/ " or any(character not in allowed for character in cleaned):
        return None
    if "//" in cleaned or cleaned.endswith("/"):
        return None
    return cleaned


def _heading(value: object) -> float | None:
    number = _number(value, 0, 360)
    if number is None:
        return None
    return round(number % 360, 2)


def _displaced(value: object, length_m: float | None) -> float | None:
    number = _feet(value, 0, 4000)
    if number is None:
        return None
    if length_m is not None and number > length_m:
        return None
    return number


def _truthy_flag(value: object) -> bool | None:
    if value in (True, 1, "1"):
        return True
    if value in (False, 0, "0"):
        return False
    return None


def parse_airport(
    row: dict, dataset: ReferenceDataset, problems: list[str]
) -> AirportRecord | None:
    source_id = _text(row.get("id"), 32)
    icao = _text(row.get("ident"), 4)
    if source_id is None or icao is None or not icao.isalnum():
        problems.append("airport row without a usable identifier was skipped")
        return None
    icao = icao.upper()
    latitude = _number(row.get("latitude_deg"), -90, 90)
    longitude = _number(row.get("longitude_deg"), -180, 180)
    name = _text(row.get("name"), 160)
    if latitude is None or longitude is None or name is None:
        problems.append(f"{icao}: invalid coordinates or missing name")
        return None
    iata = _text(row.get("iata_code"), 3)
    if iata is not None:
        iata = iata.upper()
        if len(iata) != 3 or not iata.isalpha():
            problems.append(f"{icao}: invalid IATA code ignored")
            iata = None
    iso_country = (_text(row.get("iso_country"), 2) or "").upper()
    if len(iso_country) != 2:
        problems.append(f"{icao}: missing country code")
        return None
    airport_type = _text(row.get("type"), 32) or "unknown"
    if airport_type not in AIRPORT_TYPES:
        problems.append(f"{icao}: unknown airport type stored as unknown")
        airport_type = "unknown"
    scheduled = row.get("scheduled_service")
    scheduled_service = scheduled == "yes" if isinstance(scheduled, str) else False
    return AirportRecord(
        icao=icao,
        iata=iata,
        name=name,
        municipality=_text(row.get("municipality"), 96),
        iso_country=iso_country,
        country=_text(row.get("country"), 96) or iso_country,
        iso_region=_text(row.get("iso_region"), 16),
        latitude=latitude,
        longitude=longitude,
        elevation_m=_feet(row.get("elevation_ft"), -3000, 30000),
        airport_type=airport_type,
        timezone=_timezone(row.get("timezone")),
        scheduled_service=scheduled_service,
        home_link=_link(row.get("home_link")),
        wikipedia_link=_link(row.get("wikipedia_link")),
        source_id=source_id,
    )


def parse_runway(
    row: dict, dataset: ReferenceDataset, problems: list[str]
) -> RunwayRecord | None:
    source_id = _text(row.get("id"), 32)
    airport_icao = _text(row.get("airport_ident"), 4)
    if source_id is None or airport_icao is None:
        problems.append("runway row without a usable identifier was skipped")
        return None
    le_ident = _text(row.get("le_ident"), 8)
    he_ident = _text(row.get("he_ident"), 8)
    if le_ident is None and he_ident is None:
        problems.append(f"runway {source_id}: no published end identifiers")
        return None
    length_m = _feet(row.get("length_ft"), 0, 15000)
    width_m = _feet(row.get("width_ft"), 0, 400)

    def end(prefix: str, ident: str | None) -> RunwayEnd:
        return RunwayEnd(
            ident=ident,
            latitude=_number(row.get(prefix + "latitude_deg"), -90, 90),
            longitude=_number(row.get(prefix + "longitude_deg"), -180, 180),
            elevation_m=_feet(row.get(prefix + "elevation_ft"), -3000, 30000),
            heading_true_deg=_heading(row.get(prefix + "heading_degT")),
            displaced_threshold_m=_displaced(
                row.get(prefix + "displaced_threshold_ft"), length_m
            ),
        )

    designation = "/".join(part for part in (le_ident, he_ident) if part)
    lighted = _truthy_flag(row.get("lighted"))
    closed = _truthy_flag(row.get("closed"))
    if lighted is None:
        problems.append(f"runway {source_id}: invalid lighted flag stored false")
    if closed is None:
        problems.append(f"runway {source_id}: invalid closed flag stored false")
    surface = _text(row.get("surface"), 32)
    return RunwayRecord(
        airport_icao=airport_icao.upper(),
        source_id=source_id,
        designation=designation[:12],
        length_m=length_m or None,
        width_m=width_m or None,
        surface=surface.upper() if surface else None,
        lighted=bool(lighted),
        closed=bool(closed),
        le=end("le_", le_ident),
        he=end("he_", he_ident),
    )


def parse_dataset(document: dict) -> ReferenceDataset:
    raw = document.get("dataset")
    if not isinstance(raw, dict):
        raise ReferenceDataError("reference document has no dataset metadata")
    retrieved = raw.get("retrieved_at")
    try:
        retrieved_at = datetime.fromisoformat(str(retrieved).replace("Z", "+00:00"))
    except ValueError as error:
        raise ReferenceDataError("invalid retrieved_at in reference dataset") from error
    if retrieved_at.tzinfo is None:
        retrieved_at = retrieved_at.replace(tzinfo=UTC)
    version = _text(raw.get("version"), 96)
    source = _text(raw.get("source"), 32)
    if version is None or source is None:
        raise ReferenceDataError("reference dataset metadata is incomplete")
    return ReferenceDataset(
        source=source,
        source_url=_text(raw.get("source_url"), 255) or SOURCE_URL,
        dictionary_url=_text(raw.get("dictionary_url"), 255) or DICTIONARY_URL,
        license=_text(raw.get("license"), 64) or LICENSE,
        version=version,
        retrieved_at=retrieved_at.astimezone(UTC),
        airports_sha256=_text(raw.get("airports_sha256"), 64),
        runways_sha256=_text(raw.get("runways_sha256"), 64),
    )


def _flatten_bundled_airport(row: dict) -> dict:
    """Convert the bundled airport record to the CSV field shape."""

    elevation_ft = (
        round(float(row["elevation_m"]) / FEET_TO_METERS, 3)
        if isinstance(row.get("elevation_m"), (int, float))
        else None
    )
    return {
        "id": row.get("source_id"),
        "ident": row.get("icao"),
        "type": row.get("airport_type"),
        "name": row.get("name"),
        "latitude_deg": row.get("latitude"),
        "longitude_deg": row.get("longitude"),
        "elevation_ft": elevation_ft,
        "iso_country": row.get("iso_country"),
        "iso_region": row.get("iso_region"),
        "municipality": row.get("municipality"),
        "scheduled_service": "yes" if row.get("scheduled_service") else "no",
        "iata_code": row.get("iata"),
        "home_link": row.get("home_link"),
        "wikipedia_link": row.get("wikipedia_link"),
        "timezone": row.get("timezone"),
    }


def _flatten_bundled_runway(row: dict) -> dict:
    """Convert the bundled nested runway record to the CSV field shape."""

    def feet(value: object) -> object:
        return (
            round(float(value) / FEET_TO_METERS, 3)
            if isinstance(value, (int, float))
            else None
        )

    flat = {
        "id": row.get("source_id"),
        "airport_ident": row.get("airport_icao"),
        "length_ft": feet(row.get("length_m")),
        "width_ft": feet(row.get("width_m")),
        "surface": row.get("surface"),
        "lighted": "1" if row.get("lighted") else "0",
        "closed": "1" if row.get("closed") else "0",
    }
    for prefix, key in (("le_", "le"), ("he_", "he")):
        end = row.get(key) if isinstance(row.get(key), dict) else {}
        flat[prefix + "ident"] = end.get("ident")
        flat[prefix + "latitude_deg"] = end.get("latitude")
        flat[prefix + "longitude_deg"] = end.get("longitude")
        flat[prefix + "elevation_ft"] = feet(end.get("elevation_m"))
        flat[prefix + "heading_degT"] = end.get("heading_true_deg")
        flat[prefix + "displaced_threshold_ft"] = feet(end.get("displaced_threshold_m"))
    return flat


def load_bundled(path: Path = BUNDLED) -> ReferenceReport:
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ReferenceDataError("bundled reference dataset is unreadable") from error
    dataset = parse_dataset(document)
    rows = document.get("airports")
    runways = document.get("runways")
    if not isinstance(rows, list) or not isinstance(runways, list):
        raise ReferenceDataError("bundled reference dataset has an invalid schema")
    report = ReferenceReport(dataset)
    timezones = {
        row.get("icao"): row.get("timezone") for row in rows if isinstance(row, dict)
    }
    for row in rows:
        if not isinstance(row, dict):
            report.problems.append("non-object airport record was skipped")
            continue
        if row.get("timezone") is None and isinstance(row.get("icao"), str):
            row = {**row, "timezone": timezones.get(row["icao"])}
        record = parse_airport(_flatten_bundled_airport(row), dataset, report.problems)
        if record is not None:
            report.airports.append(record)
    selected = {airport.icao for airport in report.airports}
    for row in runways:
        if not isinstance(row, dict):
            report.problems.append("non-object runway record was skipped")
            continue
        record = parse_runway(_flatten_bundled_runway(row), dataset, report.problems)
        if record is not None and record.airport_icao in selected:
            report.runways.append(record)
        elif record is not None:
            report.problems.append(
                f"runway {record.source_id}: airport is not in the bundled extract"
            )
    report.missing = sorted(set(document.get("configured") or selected) - selected)
    return report


def parse_csv_rows(text_value: str, required: set[str]) -> list[dict]:
    reader = csv.DictReader(text_value.splitlines())
    header = set(reader.fieldnames or [])
    missing = required - header
    if missing:
        raise ReferenceDataError(
            "source schema changed; missing columns: " + ", ".join(sorted(missing))
        )
    return list(reader)


def load_download(
    airports_text: str,
    runways_text: str,
    codes: list[str],
    *,
    retrieved_at: datetime | None = None,
) -> ReferenceReport:
    retrieved_at = (retrieved_at or datetime.now(UTC)).astimezone(UTC)
    airports_bytes = airports_text.encode("utf-8")
    runways_bytes = runways_text.encode("utf-8")
    version = "ourairports-" + retrieved_at.strftime("%Y-%m-%d") + "+"
    version += hashlib.sha256(airports_bytes).hexdigest()[:12]
    dataset = ReferenceDataset(
        source=SOURCE,
        source_url=SOURCE_URL,
        dictionary_url=DICTIONARY_URL,
        license=LICENSE,
        version=version,
        retrieved_at=retrieved_at.replace(microsecond=0),
        airports_sha256=hashlib.sha256(airports_bytes).hexdigest(),
        runways_sha256=hashlib.sha256(runways_bytes).hexdigest(),
    )
    report = ReferenceReport(dataset)
    wanted = {code.upper() for code in codes}
    found = {
        (row.get("ident") or "").upper()
        for row in parse_csv_rows(airports_text, AIRPORT_COLUMNS)
    }
    report.missing = sorted(wanted - found)
    for row in parse_csv_rows(airports_text, AIRPORT_COLUMNS):
        if (row.get("ident") or "").upper() not in wanted:
            continue
        record = parse_airport(row, dataset, report.problems)
        if record is not None and record.icao in wanted:
            report.airports.append(record)
    selected = {airport.icao for airport in report.airports}
    for row in parse_csv_rows(runways_text, RUNWAY_COLUMNS):
        if (row.get("airport_ident") or "").upper() not in selected:
            continue
        record = parse_runway(row, dataset, report.problems)
        if record is not None:
            report.runways.append(record)
    return report


def download_reference(
    codes: list[str],
    *,
    client: httpx.Client | None = None,
    timeout: float = 60,
) -> ReferenceReport:
    own = client is None
    transport = client or httpx.Client(
        timeout=timeout, follow_redirects=False, trust_env=False
    )
    try:
        responses = []
        for url in (AIRPORTS_URL, RUNWAYS_URL):
            response = transport.get(
                url,
                headers={
                    "User-Agent": "NEXUS-Intelligence/0.1 (self-hosted reference import)"
                },
            )
            response.raise_for_status()
            if len(response.content) > MAX_DOWNLOAD_BYTES:
                raise ReferenceDataError("reference download is unexpectedly large")
            responses.append(response.text)
    except httpx.HTTPError as error:
        raise ReferenceDataError("reference download failed") from error
    finally:
        if own:
            transport.close()
    return load_download(responses[0], responses[1], codes)


def upsert_reference(connection: Connection, report: ReferenceReport) -> dict[str, int]:
    if not report.airports:
        raise ReferenceDataError("no selected airports to import")
    now = connection.execute(select(text("now()"))).scalar_one()
    datasets = AirportDataset.__table__
    airports = Airport.__table__
    runways = AirportRunway.__table__
    connection.execute(
        insert(datasets)
        .values(
            source=report.dataset.source,
            source_url=report.dataset.source_url,
            dictionary_url=report.dataset.dictionary_url,
            license=report.dataset.license,
            version=report.dataset.version,
            retrieved_at=report.dataset.retrieved_at,
            airports_sha256=report.dataset.airports_sha256,
            runways_sha256=report.dataset.runways_sha256,
            airport_count=len(report.airports),
            runway_count=len(report.runways),
            updated_at=now,
        )
        .on_conflict_do_update(
            index_elements=[datasets.c.source],
            set_={
                "source_url": report.dataset.source_url,
                "dictionary_url": report.dataset.dictionary_url,
                "license": report.dataset.license,
                "version": report.dataset.version,
                "retrieved_at": report.dataset.retrieved_at,
                "airports_sha256": report.dataset.airports_sha256,
                "runways_sha256": report.dataset.runways_sha256,
                "airport_count": len(report.airports),
                "runway_count": len(report.runways),
                "updated_at": now,
            },
        )
    )
    for record in report.airports:
        values = {
            "icao": record.icao,
            "iata": record.iata,
            "name": record.name,
            "municipality": record.municipality,
            "iso_country": record.iso_country,
            "country": record.country,
            "iso_region": record.iso_region,
            "location": WKTElement(
                f"POINT({record.longitude} {record.latitude})", srid=4326
            ),
            "elevation_m": record.elevation_m,
            "airport_type": record.airport_type,
            "timezone": record.timezone,
            "scheduled_service": record.scheduled_service,
            "home_link": record.home_link,
            "wikipedia_link": record.wikipedia_link,
            "source_name": report.dataset.source,
            "source_id": record.source_id,
            "dataset_version": report.dataset.version,
            "retrieved_at": report.dataset.retrieved_at,
            "updated_at": now,
            "enabled": True,
        }
        connection.execute(
            insert(airports)
            .values(**values)
            .on_conflict_do_update(
                index_elements=[airports.c.icao],
                set_={
                    key: value
                    for key, value in values.items()
                    if key not in {"icao", "enabled"}
                },
            )
        )
    codes = [record.icao for record in report.airports]
    connection.execute(
        update(airports).where(airports.c.icao.not_in(codes)).values(enabled=False)
    )
    keep = [(record.airport_icao, record.source_id) for record in report.runways]
    stale = delete(runways).where(
        runways.c.airport_icao.in_(codes),
        ~runways.c.source_id.in_([record.source_id for record in report.runways]),
    )
    removed = connection.execute(stale).rowcount
    for record in report.runways:
        values = {
            "airport_icao": record.airport_icao,
            "source_id": record.source_id,
            "designation": record.designation,
            "length_m": record.length_m,
            "width_m": record.width_m,
            "surface": record.surface,
            "lighted": record.lighted,
            "closed": record.closed,
            "le_ident": record.le.ident,
            "le_latitude": record.le.latitude,
            "le_longitude": record.le.longitude,
            "le_elevation_m": record.le.elevation_m,
            "le_heading_true_deg": record.le.heading_true_deg,
            "le_displaced_threshold_m": record.le.displaced_threshold_m,
            "he_ident": record.he.ident,
            "he_latitude": record.he.latitude,
            "he_longitude": record.he.longitude,
            "he_elevation_m": record.he.elevation_m,
            "he_heading_true_deg": record.he.heading_true_deg,
            "he_displaced_threshold_m": record.he.displaced_threshold_m,
            "source_name": report.dataset.source,
            "updated_at": now,
        }
        connection.execute(
            insert(runways)
            .values(**values)
            .on_conflict_do_update(
                index_elements=[runways.c.airport_icao, runways.c.source_id],
                set_={
                    key: value
                    for key, value in values.items()
                    if key not in {"airport_icao", "source_id"}
                },
            )
        )
    return {
        "airports": len(report.airports),
        "runways": len(report.runways),
        "runways_removed": removed,
        "pairs": len(keep),
    }


def apply_reference(engine: Engine, report: ReferenceReport) -> dict[str, int]:
    with engine.begin() as connection:
        connection.execute(text("SET LOCAL statement_timeout = '20s'"))
        return upsert_reference(connection, report)


def ensure_bundled_reference(engine: Engine, codes: list[str]) -> bool:
    """Idempotently install the bundled extract without any network request."""
    report = load_bundled()
    wanted = {code.upper() for code in codes}
    report.airports = [airport for airport in report.airports if airport.icao in wanted]
    if not report.airports:
        return False
    selected = {airport.icao for airport in report.airports}
    report.runways = [
        runway for runway in report.runways if runway.airport_icao in selected
    ]
    apply_reference(engine, report)
    return True


def parse_icao_codes(value: str) -> list[str]:
    codes = [part.strip().upper() for part in value.split(",") if part.strip()]
    for code in codes:
        if len(code) != 4 or not code.isalnum():
            raise ReferenceDataError(f"invalid ICAO identifier: {code}")
    if not codes:
        raise ReferenceDataError("at least one ICAO identifier is required")
    return sorted(set(codes))


def main(argv: Annotated[list[str] | None, "command line arguments"] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Import OurAirports airport and runway reference records"
    )
    parser.add_argument(
        "--download",
        action="store_true",
        help="download the current public CSVs instead of using the bundled extract",
    )
    parser.add_argument("--airports-file", type=Path)
    parser.add_argument("--runways-file", type=Path)
    parser.add_argument("--codes", help="comma-separated ICAO overrides")
    parser.add_argument(
        "--dry-run", action="store_true", help="validate and report without writing"
    )
    args = parser.parse_args(argv)
    if bool(args.airports_file) != bool(args.runways_file):
        parser.error("--airports-file and --runways-file must be supplied together")
    settings = Settings()
    try:
        codes = parse_icao_codes(args.codes) if args.codes else list(settings.airports)
        if args.airports_file and args.runways_file:
            report = load_download(
                args.airports_file.read_text(encoding="utf-8-sig"),
                args.runways_file.read_text(encoding="utf-8-sig"),
                codes,
            )
        elif args.download:
            report = download_reference(codes)
        else:
            report = load_bundled()
            wanted = set(codes)
            report.airports = [
                airport for airport in report.airports if airport.icao in wanted
            ]
            report.runways = [
                runway for runway in report.runways if runway.airport_icao in wanted
            ]
            report.missing = sorted(wanted - {item.icao for item in report.airports})
        summary = report.summary()
        if not args.dry_run:
            engine = make_engine(settings)
            try:
                summary["written"] = apply_reference(engine, report)
            finally:
                engine.dispose()
        print(json.dumps(summary, indent=2))
        return 0 if report.airports and not report.missing else 2
    except (ReferenceDataError, OSError) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
