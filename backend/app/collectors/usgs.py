import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from itertools import batched

from geoalchemy2 import WKTElement
from sqlalchemy import Connection, case, func, or_
from sqlalchemy.dialects.postgresql import insert

from app.collectors.base import Batch, CollectionError
from app.models import Earthquake

USGS_SOURCE = "usgs"
USGS_ORIGIN = "https://earthquake.usgs.gov"
USGS_FEED = f"{USGS_ORIGIN}/earthquakes/feed/v1.0/summary/all_day.geojson"
ID_PATTERN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
EPOCH = datetime(1970, 1, 1, tzinfo=UTC)
MIN_TIME = -2208988800000  # 1900-01-01 UTC
MAX_TIME = 4102444800000  # 2100-01-01 UTC


@dataclass(frozen=True)
class Observation:
    source_event_id: str
    title: str
    place: str | None
    longitude: float
    latitude: float
    depth_km: float | None
    magnitude: float | None
    occurred_at: datetime
    source_updated_at: datetime | None
    source_url: str
    source_metadata: dict[str, str | int | float]


def timestamp(value: object) -> datetime | None:
    if type(value) is int and MIN_TIME <= value <= MAX_TIME:
        return EPOCH + timedelta(milliseconds=value)
    return None


def number(value: object, low: float, high: float) -> float | None:
    if type(value) in (float, int) and low <= value <= high:
        return float(value)
    return None


def source_text(value: object, limit: int = 512) -> str | None:
    if not isinstance(value, str):
        return None
    return (
        " ".join(value.replace("\0", "").encode("utf-8", "replace").decode().split())[
            :limit
        ]
        or None
    )


def raw_metadata(properties: dict) -> dict:
    result = {}
    for key in (
        "net",
        "code",
        "magType",
        "status",
        "alert",
        "felt",
        "cdi",
        "mmi",
        "tsunami",
        "sig",
        "nst",
        "dmin",
        "rms",
        "gap",
    ):
        value = properties.get(key)
        if type(value) is int and -(2**53) <= value <= 2**53:
            result[key] = value
        elif type(value) is float and math.isfinite(value):
            result[key] = value
        elif (cleaned := source_text(value, 128)) is not None:
            result[key] = cleaned
    return result


def parse_feature(feature: dict, properties: dict) -> Observation | None:
    source_id = feature.get("id")
    geometry = feature.get("geometry")
    occurred_at = timestamp(properties.get("time"))
    if (
        feature.get("type") != "Feature"
        or not isinstance(source_id, str)
        or not ID_PATTERN.fullmatch(source_id)
        or not isinstance(geometry, dict)
        or geometry.get("type") != "Point"
        or occurred_at is None
    ):
        return None
    coords = geometry.get("coordinates")
    if not isinstance(coords, list) or len(coords) not in (2, 3):
        return None
    longitude, latitude = number(coords[0], -180, 180), number(coords[1], -90, 90)
    if longitude is None or latitude is None:
        return None
    place = source_text(properties.get("place"))
    event_url = f"{USGS_ORIGIN}/earthquakes/eventpage/{source_id}"
    provider_url = properties.get("url")
    if provider_url == f"{event_url}/executive":
        event_url = provider_url
    return Observation(
        source_event_id=source_id,
        title=source_text(properties.get("title")) or place or "Earthquake",
        place=place,
        longitude=longitude,
        latitude=latitude,
        depth_km=number(coords[2], -20, 1000) if len(coords) == 3 else None,
        magnitude=number(properties.get("mag"), -10, 15),
        occurred_at=occurred_at,
        source_updated_at=timestamp(properties.get("updated")),
        source_url=event_url,
        source_metadata=raw_metadata(properties),
    )


@dataclass(frozen=True)
class UsgsAdapter:
    interval_seconds: int = 300
    source_name = USGS_SOURCE
    url = USGS_FEED

    def normalize(self, payload: object) -> Batch[Observation]:
        if not isinstance(payload, dict) or payload.get("type") != "FeatureCollection":
            raise CollectionError("invalid_feature_collection")
        features, metadata = payload.get("features"), payload.get("metadata")
        if not isinstance(features, list) or len(features) > 10000:
            raise CollectionError("invalid_features")
        if isinstance(metadata, dict) and metadata.get("status", 200) != 200:
            raise CollectionError("feed_reports_error")
        records: dict[str, Observation] = {}
        invalid = 0
        for feature in features:
            properties = (
                feature.get("properties") if isinstance(feature, dict) else None
            )
            if not isinstance(properties, dict) or not isinstance(
                properties.get("type"), str
            ):
                invalid += 1
                continue
            if properties["type"] != "earthquake":
                continue
            observation = parse_feature(feature, properties)
            if observation is None:
                invalid += 1
                continue
            existing = records.get(observation.source_event_id)
            if existing is None or (
                observation.source_updated_at or datetime.min.replace(tzinfo=UTC)
            ) >= (existing.source_updated_at or datetime.min.replace(tzinfo=UTC)):
                records[observation.source_event_id] = observation
        if invalid and invalid == len(features):
            raise CollectionError("no_valid_features")
        generated = (
            timestamp(metadata.get("generated")) if isinstance(metadata, dict) else None
        )
        return Batch(list(records.values()), generated, invalid)

    def store(
        self, connection: Connection, records: list[Observation], observed_at: datetime
    ) -> None:
        table = Earthquake.__table__
        for group in batched(records, 200, strict=False):
            statement = insert(table).values(
                [
                    dict(
                        source_event_id=event.source_event_id,
                        source_name=self.source_name,
                        event_type="earthquake",
                        title=event.title,
                        place=event.place,
                        magnitude=event.magnitude,
                        depth_km=event.depth_km,
                        location=WKTElement(
                            f"POINT({event.longitude} {event.latitude})", srid=4326
                        ),
                        occurred_at=event.occurred_at,
                        source_updated_at=event.source_updated_at,
                        first_observed_at=observed_at,
                        last_observed_at=observed_at,
                        source_url=event.source_url,
                        source_metadata=event.source_metadata,
                    )
                    for event in group
                ]
            )
            incoming = statement.excluded
            replace = or_(
                table.c.source_updated_at.is_(None),
                incoming.source_updated_at >= table.c.source_updated_at,
            )
            fields = (
                "title",
                "place",
                "magnitude",
                "depth_km",
                "location",
                "occurred_at",
                "source_updated_at",
                "source_url",
                "source_metadata",
            )
            connection.execute(
                statement.on_conflict_do_update(
                    constraint="uq_earthquakes_source_event",
                    set_={
                        **{
                            field: case(
                                (replace, incoming[field]), else_=table.c[field]
                            )
                            for field in fields
                        },
                        "last_observed_at": func.greatest(
                            table.c.last_observed_at, incoming.last_observed_at
                        ),
                    },
                )
            )
