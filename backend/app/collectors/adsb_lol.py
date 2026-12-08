import math
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import batched

from geoalchemy2 import WKTElement
from sqlalchemy import Connection, delete, func
from sqlalchemy.dialects.postgresql import insert

from app.collectors.base import Batch, CollectionError
from app.skyline_config import ORIGIN, PROVIDER, RegionConfig
from app.skyline_models import SkylineAircraft, SkylineLatest, SkylinePosition

IDENTIFIER = re.compile(r"~?[0-9a-f]{6}")
FEET_TO_METERS = 0.3048
KNOTS_TO_MPS = 1852 / 3600


@dataclass(frozen=True)
class AircraftObservation:
    identifier: str
    observed_at: datetime
    longitude: float
    latitude: float
    callsign: str | None
    aircraft_type: str | None
    position_source: str | None
    barometric_altitude_m: float | None
    geometric_altitude_m: float | None
    ground_speed_mps: float | None
    ground_track_deg: float | None
    vertical_rate_mps: float | None
    vertical_rate_source: str | None
    on_ground: bool | None


def finite(value: object, minimum: float, maximum: float) -> float | None:
    # Compare bounds first so huge JSON integers need no float conversion.
    if type(value) in (int, float) and minimum <= value <= maximum:
        return float(value)
    return None


def short_text(value: object, length: int) -> str | None:
    if not isinstance(value, str):
        return None
    cleaned = value.strip().upper()
    if 0 < len(cleaned) <= length and cleaned.isascii() and cleaned.isprintable():
        return cleaned
    return None


def scaled(
    value: object, minimum: float, maximum: float, factor: float
) -> float | None:
    number = finite(value, minimum, maximum)
    return None if number is None else round(number * factor, 4)


def normalize_aircraft(
    row: dict, generated_seconds: float
) -> AircraftObservation | None:
    address = row.get("hex")
    if not isinstance(address, str) or not IDENTIFIER.fullmatch(address.lower()):
        return None
    longitude = finite(row.get("lon"), -180, 180)
    latitude = finite(row.get("lat"), -90, 90)
    age = finite(row.get("seen_pos"), 0, 120)
    if longitude is None or latitude is None or age is None:
        return None

    baro = row.get("alt_baro")
    barometric_altitude = scaled(baro, -6000, 150000, FEET_TO_METERS)
    baro_rate = scaled(row.get("baro_rate"), -30000, 30000, FEET_TO_METERS / 60)
    geom_rate = scaled(row.get("geom_rate"), -30000, 30000, FEET_TO_METERS / 60)
    source = short_text(row.get("type"), 32)
    track = finite(row.get("track"), 0, 360)
    return AircraftObservation(
        identifier=address.lower(),
        observed_at=datetime.fromtimestamp(
            math.floor(generated_seconds - age + 0.5), UTC
        ),
        longitude=longitude,
        latitude=latitude,
        callsign=short_text(row.get("flight"), 32),
        aircraft_type=short_text(row.get("t"), 12),
        position_source=source.lower() if source else None,
        barometric_altitude_m=barometric_altitude,
        geometric_altitude_m=scaled(row.get("alt_geom"), -6000, 150000, FEET_TO_METERS),
        ground_speed_mps=scaled(row.get("gs"), 0, 1500, KNOTS_TO_MPS),
        ground_track_deg=track % 360 if track is not None else None,
        vertical_rate_mps=baro_rate if baro_rate is not None else geom_rate,
        vertical_rate_source="barometric"
        if baro_rate is not None
        else "geometric"
        if geom_rate is not None
        else None,
        on_ground=True
        if baro == "ground"
        else False
        if barometric_altitude is not None
        else None,
    )


@dataclass(frozen=True)
class AdsbLolAdapter:
    region: RegionConfig
    interval_seconds: int
    source_name = PROVIDER

    @property
    def url(self) -> str:
        return f"{ORIGIN}/v2/point/{self.region.latitude}/{self.region.longitude}/{self.region.radius_nm}"

    def normalize(self, payload: object) -> Batch[AircraftObservation]:
        if not isinstance(payload, dict) or payload.get("msg") != "No error":
            raise CollectionError("invalid_adsb_response")
        # The versioned v2 endpoint reports `now` in Unix milliseconds.
        generated = finite(payload.get("now"), 946684800000, 4102444800000)
        rows = payload.get("ac")
        total = payload.get("total")
        if (
            generated is None
            or not isinstance(rows, list)
            or len(rows) > 5000
            or type(total) is not int
            or total != len(rows)
        ):
            raise CollectionError("invalid_adsb_response")

        accepted: dict[str, AircraftObservation] = {}
        invalid = 0
        structurally_valid = 0
        for raw in rows:
            identifier = raw.get("hex") if isinstance(raw, dict) else None
            if not isinstance(identifier, str) or not IDENTIFIER.fullmatch(
                identifier.lower()
            ):
                invalid += 1
                continue
            structurally_valid += 1
            entry = normalize_aircraft(raw, generated / 1000)
            if entry is None:
                invalid += 1
                continue
            prior = accepted.get(entry.identifier)
            if prior is None or entry.observed_at > prior.observed_at:
                accepted[entry.identifier] = entry
        if rows and not structurally_valid:
            raise CollectionError("invalid_adsb_aircraft")
        if rows and not accepted:
            raise CollectionError("no_usable_positions")
        return Batch(
            list(accepted.values()),
            datetime.fromtimestamp(generated / 1000, UTC),
            invalid,
        )

    def store(
        self,
        connection: Connection,
        records: list[AircraftObservation],
        collected_at: datetime,
    ) -> None:
        aircraft = SkylineAircraft.__table__
        positions = SkylinePosition.__table__
        latest = SkylineLatest.__table__
        connection.execute(
            delete(latest).where(latest.c.region_slug == self.region.slug)
        )
        for group in batched(records, 200, strict=False):
            identities = insert(aircraft).values(
                [
                    {
                        "identifier": item.identifier,
                        "first_collected_at": collected_at,
                        "last_collected_at": collected_at,
                    }
                    for item in group
                ]
            )
            connection.execute(
                identities.on_conflict_do_update(
                    index_elements=[aircraft.c.identifier],
                    set_={
                        "last_collected_at": func.greatest(
                            aircraft.c.last_collected_at,
                            identities.excluded.last_collected_at,
                        )
                    },
                )
            )
            connection.execute(
                insert(positions)
                .values(
                    [
                        dict(
                            identifier=item.identifier,
                            observed_at=item.observed_at,
                            collected_at=collected_at,
                            location=WKTElement(
                                f"POINT({item.longitude} {item.latitude})", srid=4326
                            ),
                            callsign=item.callsign,
                            aircraft_type=item.aircraft_type,
                            position_source=item.position_source,
                            barometric_altitude_m=item.barometric_altitude_m,
                            geometric_altitude_m=item.geometric_altitude_m,
                            ground_speed_mps=item.ground_speed_mps,
                            ground_track_deg=item.ground_track_deg,
                            vertical_rate_mps=item.vertical_rate_mps,
                            vertical_rate_source=item.vertical_rate_source,
                            on_ground=item.on_ground,
                        )
                        for item in group
                    ]
                )
                .on_conflict_do_nothing(
                    index_elements=[positions.c.identifier, positions.c.observed_at]
                )
            )
            connection.execute(
                insert(latest),
                [
                    {
                        "region_slug": self.region.slug,
                        "identifier": item.identifier,
                        "observed_at": item.observed_at,
                    }
                    for item in group
                ],
            )
