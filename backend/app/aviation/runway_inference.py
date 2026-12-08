"""Conservative, explainable runway activity inference.

Only confirmed, persisted aircraft observations are assessed. Client motion
estimates are never stored, so they cannot enter this analysis. The method is
deliberately weak: sparse provider cadence normally produces an
insufficient-evidence result, which is an accepted outcome.
"""

import math
import statistics
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

METHODOLOGY_VERSION = "runway-inference/1"
EARTH_RADIUS_M = 6371008.8
NAUTICAL_MILES_TO_METERS = 1852.0
QUALITY_ORDER = {"insufficient": 0, "low": 1, "moderate": 2, "strong": 3}
Quality = Literal["insufficient", "low", "moderate", "strong"]
MAX_ALIGNMENT_DEG = 35.0
MAX_CROSS_TRACK_M = 800.0
MAX_THRESHOLD_DISTANCE_M = 4000.0
MAX_HEIGHT_M = 2500.0
SUPPORT_POINTS = 4


@dataclass(frozen=True)
class AirportContext:
    icao: str
    latitude: float
    longitude: float
    elevation_m: float | None


@dataclass(frozen=True)
class RunwayEndContext:
    ident: str | None
    latitude: float | None
    longitude: float | None
    elevation_m: float | None
    heading_true_deg: float | None


@dataclass(frozen=True)
class RunwayContext:
    id: int
    designation: str
    closed: bool
    le: RunwayEndContext
    he: RunwayEndContext


@dataclass(frozen=True)
class Fix:
    identifier: str
    callsign: str | None
    latitude: float
    longitude: float
    observed_at: datetime
    track_deg: float | None
    barometric_altitude_m: float | None
    geometric_altitude_m: float | None
    vertical_rate_mps: float | None
    ground_speed_mps: float | None
    on_ground: bool | None


def angular_difference(direction: float, heading: float) -> float:
    difference = (direction - heading) % 360
    return difference - 360 if difference > 180 else difference


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    delta_phi = phi2 - phi1
    delta_lambda = math.radians(lon2 - lon1)
    value = (
        math.sin(delta_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(delta_lambda / 2) ** 2
    )
    return 2 * EARTH_RADIUS_M * math.asin(min(1.0, math.sqrt(value)))


def initial_bearing_deg(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    delta_lambda = math.radians(lon2 - lon1)
    y = math.sin(delta_lambda) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(
        delta_lambda
    )
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def _local_xy(
    latitude: float,
    longitude: float,
    origin_latitude: float,
    origin_longitude: float,
) -> tuple[float, float]:
    """Equirectangular metres around a local origin (valid over a few km)."""
    x = (
        math.radians(longitude - origin_longitude)
        * math.cos(math.radians(origin_latitude))
        * EARTH_RADIUS_M
    )
    y = math.radians(latitude - origin_latitude) * EARTH_RADIUS_M
    return x, y


def segment_metrics(
    latitude: float,
    longitude: float,
    start_latitude: float,
    start_longitude: float,
    end_latitude: float,
    end_longitude: float,
) -> tuple[float, float]:
    """Return distance to the segment and the along-track fraction."""
    ax, ay = _local_xy(start_latitude, start_longitude, start_latitude, start_longitude)
    bx, by = _local_xy(end_latitude, end_longitude, start_latitude, start_longitude)
    px, py = _local_xy(latitude, longitude, start_latitude, start_longitude)
    dx, dy = bx - ax, by - ay
    length_squared = dx * dx + dy * dy
    if length_squared == 0:
        return math.hypot(px - ax, py - ay), 0.0
    fraction = ((px - ax) * dx + (py - ay) * dy) / length_squared
    clamped = max(0.0, min(1.0, fraction))
    closest_x, closest_y = ax + clamped * dx, ay + clamped * dy
    return math.hypot(px - closest_x, py - closest_y), fraction


def _altitude(
    fix: Fix, end: RunwayEndContext, airport: AirportContext
) -> tuple[float | None, str | None]:
    reference_elevation = (
        end.elevation_m if end.elevation_m is not None else airport.elevation_m
    )
    if fix.geometric_altitude_m is not None:
        if reference_elevation is None:
            return None, "missing_airport_elevation"
        return fix.geometric_altitude_m - reference_elevation, "geometric"
    if fix.barometric_altitude_m is not None:
        if reference_elevation is None:
            return None, "missing_airport_elevation"
        # Pressure altitude is not the same reference as surveyed elevation.
        return fix.barometric_altitude_m - reference_elevation, "barometric_approximate"
    return None, "missing_altitude"


def _assess_fix(
    fix: Fix,
    runway: RunwayContext,
    end: RunwayEndContext,
    airport: AirportContext,
) -> dict | None:
    if (
        end.latitude is None
        or end.longitude is None
        or end.heading_true_deg is None
        or fix.track_deg is None
    ):
        return None
    if (
        runway.le.latitude is None
        or runway.le.longitude is None
        or runway.he.latitude is None
        or runway.he.longitude is None
    ):
        return None
    cross_track, fraction = segment_metrics(
        fix.latitude,
        fix.longitude,
        runway.le.latitude,
        runway.le.longitude,
        runway.he.latitude,
        runway.he.longitude,
    )
    threshold_distance = haversine_m(
        fix.latitude, fix.longitude, end.latitude, end.longitude
    )
    alignment = abs(angular_difference(fix.track_deg, end.heading_true_deg))
    height, altitude_reference = _altitude(fix, end, airport)
    if height is not None and height > MAX_HEIGHT_M:
        return {
            "rejected": "overflights",
            "alignment": alignment,
            "height": height,
        }
    if height is not None and height < -300:
        return {
            "rejected": "below_airport_elevation",
            "alignment": alignment,
            "height": height,
            "altitude_reference": altitude_reference,
        }
    in_corridor = cross_track <= MAX_CROSS_TRACK_M and -0.3 <= fraction <= 1.3
    near_threshold = threshold_distance <= MAX_THRESHOLD_DISTANCE_M
    if not in_corridor and not near_threshold:
        return None
    if alignment > MAX_ALIGNMENT_DEG:
        return {"rejected": "incompatible_heading", "alignment": alignment}
    if (
        fix.ground_speed_mps is not None
        and fix.ground_speed_mps < 3
        and height is not None
        and height < 100
    ):
        return {"rejected": "not_moving", "alignment": alignment}

    points = 0
    if cross_track <= 250:
        points += 2
    elif cross_track <= 600:
        points += 1
    if alignment <= 15:
        points += 2
    elif alignment <= 30:
        points += 1
    altitude_points = 0
    if height is not None:
        if height <= 300:
            altitude_points = 2
        elif height <= 800:
            altitude_points = 1
        if altitude_reference == "barometric_approximate":
            altitude_points = min(1, altitude_points)
    points += altitude_points
    if fix.vertical_rate_mps is not None and (
        (fix.vertical_rate_mps <= -1.5 and (height or 0) <= 1000)
        or (fix.vertical_rate_mps >= 1.5 and (height or 0) <= 1500)
    ):
        points += 1
    if points < SUPPORT_POINTS:
        return None
    return {
        "points": points,
        "alignment": alignment,
        "cross_track_m": round(cross_track, 1),
        "threshold_distance_m": round(threshold_distance, 1),
        "height_above_airport_m": None if height is None else round(height, 1),
        "altitude_reference": altitude_reference,
        "fix": fix,
    }


def _quality(
    points: int,
    observations: int,
    aircraft: int,
    span_seconds: float,
    median_alignment: float,
    median_cross_track: float,
    max_gap_seconds: float,
) -> Quality:
    if observations < 3 or aircraft < 2 or max_gap_seconds > 1800:
        return "insufficient"
    if (
        points >= 36
        and observations >= 12
        and aircraft >= 4
        and span_seconds >= 2400
        and max_gap_seconds <= 700
        and median_alignment <= 15
        and median_cross_track <= 300
    ):
        return "strong"
    if (
        points >= 18
        and observations >= 6
        and aircraft >= 3
        and span_seconds >= 1200
        and max_gap_seconds <= 900
        and median_alignment <= 20
        and median_cross_track <= 500
    ):
        return "moderate"
    if points >= 8 and span_seconds >= 180 and max_gap_seconds <= 1800:
        return "low"
    return "insufficient"


def _cadence(fixes: list[Fix]) -> dict:
    by_aircraft: dict[str, list[datetime]] = {}
    for fix in fixes:
        by_aircraft.setdefault(fix.identifier, []).append(fix.observed_at)
    gaps: list[float] = []
    for times in by_aircraft.values():
        times.sort()
        gaps.extend(
            (later - earlier).total_seconds()
            for earlier, later in zip(times, times[1:], strict=False)
        )
    median = statistics.median(gaps) if gaps else None
    supported = median is not None and len(gaps) >= 2 and median <= 240
    reason = None
    if median is not None and median > 240:
        reason = (
            f"Confirmed observations are a median {int(median)} s apart, so "
            "arrival and departure direction cannot be inferred."
        )
    elif median is None:
        reason = (
            "No aircraft was observed more than once in the window, so "
            "arrival and departure direction cannot be inferred."
        )
    return {
        "median_gap_seconds": None if median is None else int(median),
        "gap_count": len(gaps),
        "supported": supported,
        "reason": reason,
    }


def _height_for_continuity(fix: Fix, airport: AirportContext) -> float | None:
    if airport.elevation_m is None:
        return None
    if fix.geometric_altitude_m is not None:
        return fix.geometric_altitude_m - airport.elevation_m
    if fix.barometric_altitude_m is not None:
        return fix.barometric_altitude_m - airport.elevation_m
    return None


def _continuity_filter(
    fixes: list[Fix], airport: AirportContext
) -> tuple[list[Fix], dict[str, set]]:
    """Drop fixes that contradict a same-aircraft trajectory.

    Only clearly impossible movement or an altitude jump opposite to the
    reported vertical rate is rejected. Normal sparse observations remain.
    """
    rejected: dict[str, set] = {
        "impossible_sequence": set(),
        "contradictory_altitude_trend": set(),
    }
    by_aircraft: dict[str, list[Fix]] = {}
    for fix in fixes:
        by_aircraft.setdefault(fix.identifier, []).append(fix)
    blocked: set[tuple[str, datetime]] = set()
    for identifier, sequence in by_aircraft.items():
        sequence.sort(key=lambda item: item.observed_at)
        for earlier, later in zip(sequence, sequence[1:], strict=False):
            seconds = (later.observed_at - earlier.observed_at).total_seconds()
            if seconds <= 0:
                rejected["impossible_sequence"].add((identifier, later.observed_at))
                blocked.add((identifier, later.observed_at))
                continue
            distance = haversine_m(
                earlier.latitude,
                earlier.longitude,
                later.latitude,
                later.longitude,
            )
            if distance / seconds > 400:
                rejected["impossible_sequence"].add((identifier, later.observed_at))
                blocked.add((identifier, later.observed_at))
                continue
            before = _height_for_continuity(earlier, airport)
            after = _height_for_continuity(later, airport)
            rates = [
                rate
                for rate in (earlier.vertical_rate_mps, later.vertical_rate_mps)
                if rate is not None
            ]
            if before is None or after is None or not rates:
                continue
            expected = sum(rates) / len(rates) * seconds
            change = after - before
            if abs(change) >= 300 and abs(expected) >= 120 and change * expected < 0:
                rejected["contradictory_altitude_trend"].add(
                    (identifier, later.observed_at)
                )
                blocked.add((identifier, later.observed_at))
    return [
        fix for fix in fixes if (fix.identifier, fix.observed_at) not in blocked
    ], rejected


def assess_runways(
    airport: AirportContext,
    runways: list[RunwayContext],
    fixes: list[Fix],
    *,
    now: datetime,
    hours: int,
    radius_nm: int,
    generated_at: datetime,
    nearby_airports: list[AirportContext] | None = None,
) -> dict:
    cutoff = now - timedelta(hours=hours)
    radius_m = radius_nm * NAUTICAL_MILES_TO_METERS
    nearby: list[Fix] = []
    ground_excluded = 0
    interfered = 0
    others = [item for item in (nearby_airports or []) if item.icao != airport.icao]
    for fix in fixes:
        distance = haversine_m(
            fix.latitude, fix.longitude, airport.latitude, airport.longitude
        )
        if distance > radius_m:
            continue
        if fix.on_ground is True:
            ground_excluded += 1
            continue
        if fix.observed_at < cutoff:
            continue
        # A tracked aircraft can be linked more plausibly to a different, closer
        # airport. Do not attribute that observation to this airport's runways.
        if any(
            haversine_m(
                fix.latitude,
                fix.longitude,
                other.latitude,
                other.longitude,
            )
            < min(distance, 5 * NAUTICAL_MILES_TO_METERS)
            for other in others
        ):
            interfered += 1
            continue
        nearby.append(fix)
    nearby, continuity_conflicts = _continuity_filter(nearby, airport)
    cadence = _cadence(nearby)
    conflict_fixes: dict[str, set] = {
        "incompatible_heading": set(),
        "overflights": set(),
        "missing_track": set(),
        "missing_altitude": set(),
        "below_airport_elevation": set(),
        "not_moving": set(),
        "closed_runway_alignments": set(),
        "impossible_sequence": continuity_conflicts["impossible_sequence"],
        "contradictory_altitude_trend": continuity_conflicts[
            "contradictory_altitude_trend"
        ],
    }

    def note(kind: str, fix: Fix) -> None:
        conflict_fixes[kind].add((fix.identifier, fix.observed_at))

    assessments: dict[tuple[int, str], list[dict]] = {}
    closed: list[str] = []
    for runway in runways:
        if runway.closed:
            closed.append(runway.designation)
        for end in (runway.le, runway.he):
            if end.ident is None:
                continue
            key = (runway.id, end.ident)
            for fix in nearby:
                if runway.closed:
                    if (
                        fix.track_deg is not None
                        and end.heading_true_deg is not None
                        and abs(angular_difference(fix.track_deg, end.heading_true_deg))
                        <= MAX_ALIGNMENT_DEG
                        and end.latitude is not None
                        and end.longitude is not None
                        and haversine_m(
                            fix.latitude,
                            fix.longitude,
                            end.latitude,
                            end.longitude,
                        )
                        <= MAX_THRESHOLD_DISTANCE_M
                    ):
                        note("closed_runway_alignments", fix)
                    continue
                if fix.track_deg is None:
                    if (
                        haversine_m(
                            fix.latitude,
                            fix.longitude,
                            airport.latitude,
                            airport.longitude,
                        )
                        <= 5000
                    ):
                        note("missing_track", fix)
                    continue
                result = _assess_fix(fix, runway, end, airport)
                if result is None:
                    continue
                if "rejected" in result:
                    kind = result["rejected"]
                    if kind in conflict_fixes:
                        note(kind, fix)
                    continue
                assessments.setdefault(key, []).append(result)

    candidates = []
    for (runway_id, end_ident), results in assessments.items():
        runway = next(item for item in runways if item.id == runway_id)
        end = runway.le if runway.le.ident == end_ident else runway.he
        fixes_for_end = [result["fix"] for result in results]
        aircraft = len({fix.identifier for fix in fixes_for_end})
        points = sum(result["points"] for result in results)
        times = sorted(fix.observed_at for fix in fixes_for_end)
        span = (times[-1] - times[0]).total_seconds() if len(times) > 1 else 0
        gaps = [
            (later - earlier).total_seconds()
            for earlier, later in zip(times, times[1:], strict=False)
        ]
        max_gap = max(gaps, default=0)
        alignments = [result["alignment"] for result in results]
        cross_tracks = [result["cross_track_m"] for result in results]
        median_alignment = statistics.median(alignments)
        median_cross_track = statistics.median(cross_tracks)
        quality = _quality(
            points,
            len(results),
            aircraft,
            span,
            median_alignment,
            median_cross_track,
            max_gap,
        )
        references = {
            result["altitude_reference"]
            for result in results
            if result["altitude_reference"] in {"geometric", "barometric_approximate"}
        }
        candidates.append(
            {
                "runway_id": runway_id,
                "designation": runway.designation,
                "runway_end": end_ident,
                "heading_true_deg": end.heading_true_deg,
                "supporting_observations": len(results),
                "distinct_aircraft": aircraft,
                "points": points,
                "first_observation_at": times[0],
                "last_observation_at": times[-1],
                "temporal_coverage_seconds": int(span),
                "max_gap_seconds": int(max_gap),
                "median_alignment_deg": round(median_alignment, 1),
                "median_cross_track_m": round(median_cross_track, 1),
                "altitude_references": sorted(references),
                "evidence_quality": quality,
                "explanation": (
                    f"{len(results)} confirmed observation(s) from {aircraft} "
                    f"aircraft aligned within {round(median_alignment, 1)}° of "
                    f"true heading {round(end.heading_true_deg or 0, 1)}° "
                    f"with a median {round(median_cross_track, 1)} m from the "
                    f"{runway.designation} centreline."
                ),
            }
        )
    conflicts: dict[str, int] = {
        kind: len(fixes_for_kind) for kind, fixes_for_kind in conflict_fixes.items()
    }
    conflicts.update(
        {
            "ground_observations_excluded": ground_excluded,
            "nearby_airport_interference": interfered,
            "uncertain_ground_status": sum(fix.on_ground is None for fix in nearby),
        }
    )
    candidates.sort(
        key=lambda item: QUALITY_ORDER[item["evidence_quality"]], reverse=True
    )
    candidates.sort(key=lambda item: item["points"], reverse=True)
    supported = [
        candidate
        for candidate in candidates
        if candidate["evidence_quality"] != "insufficient"
    ]
    ambiguity = {"ambiguous": False, "note": None, "candidate_runways": []}
    if len(supported) > 1:
        first, second = supported[0], supported[1]
        parallel = (
            first["designation"].split("/")[0][:2]
            == second["designation"].split("/")[0][:2]
        )
        close = second["points"] >= first["points"] * 0.75
        if close or parallel:
            ambiguity = {
                "ambiguous": True,
                "note": (
                    "More than one runway end has comparable supporting "
                    "evidence. The data cannot distinguish them."
                ),
                "candidate_runways": [
                    candidate["designation"] for candidate in supported[:3]
                ],
            }
    quality: Quality = supported[0]["evidence_quality"] if supported else "insufficient"
    if not nearby:
        reason = (
            "No confirmed airborne observations were stored within the radius "
            "and window."
        )
    elif not supported and not candidates:
        reason = (
            "No confirmed track met the alignment, proximity and altitude "
            "requirements. Nearby aircraft may be overflights or taxiing."
        )
    elif not supported:
        reason = (
            "Supporting observations were too few or too close together in "
            "time to report runway-related activity."
        )
    else:
        reason = None
    return {
        "methodology_version": METHODOLOGY_VERSION,
        "generated_at": generated_at,
        "window": {"hours": hours, "from": cutoff, "to": now},
        "radius_nm": radius_nm,
        "evidence_quality": quality,
        "insufficient_reason": reason,
        "directional_inference": {
            "supported": cadence["supported"],
            "reason": cadence["reason"],
        },
        "observation_cadence": cadence,
        "candidates": candidates,
        "ambiguity": ambiguity,
        "conflicts": conflicts,
        "closed_runways": closed,
        "excluded_ground_observations": ground_excluded,
        "explanation": (
            "Experimental observed-track inference — not official runway "
            "status. Only confirmed stored positions are assessed; client "
            "estimates and interpolated paths are excluded. Wind direction is "
            "not used as evidence. Labels are qualitative, not calibrated "
            "probabilities."
        ),
    }
