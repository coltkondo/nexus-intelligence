"""Configured STORM forecast locations.

Saved locations are operator configuration, not browser state. Phase 5A has no
account system, so the worker collects forecasts only for these configured
locations and their bounded on-demand operator refreshes.
"""

import json
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field


class StormLocationConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    slug: Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]{0,31}$")]
    name: Annotated[str, Field(min_length=1, max_length=96)]
    latitude: Annotated[float, Field(ge=-90, le=90, allow_inf_nan=False)]
    longitude: Annotated[float, Field(ge=-180, le=180, allow_inf_nan=False)]
    timezone: Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_+\-/]{0,63}$")] = "UTC"
    priority: Annotated[int, Field(ge=0, le=100)] = 10


DEFAULT_LOCATIONS = [
    StormLocationConfig(
        slug="washington-dc",
        name="Washington, District of Columbia",
        latitude=38.9072,
        longitude=-77.0369,
        timezone="America/New_York",
        priority=1,
    ),
    StormLocationConfig(
        slug="baltimore",
        name="Baltimore, Maryland",
        latitude=39.2904,
        longitude=-76.6122,
        timezone="America/New_York",
        priority=5,
    ),
    StormLocationConfig(
        slug="dulles",
        name="Dulles, Virginia",
        latitude=38.9531,
        longitude=-77.4565,
        timezone="America/New_York",
        priority=8,
    ),
    StormLocationConfig(
        slug="atlanta",
        name="Atlanta, Georgia",
        latitude=33.7490,
        longitude=-84.3880,
        timezone="America/New_York",
        priority=10,
    ),
]

DEFAULT_STATIONS = ["KDCA", "KIAD", "KBWI", "KATL"]
DEFAULT_ALERT_AREAS = ["DC", "MD", "VA", "GA"]
DEFAULT_USER_AGENT = (
    "NEXUS-Intelligence/0.1 (self-hosted weather intelligence; "
    "set NEXUS_STORM_USER_AGENT with an operator contact)"
)


def parse_locations(value: object) -> object:
    """Decode a Configured location list from JSON, CSV of slugs, or objects."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return DEFAULT_LOCATIONS
    if isinstance(value, str):
        cleaned = value.strip()
        try:
            decoded = json.loads(cleaned)
        except (ValueError, RecursionError) as error:
            raise ValueError("Storm locations must be valid JSON") from error
        if not isinstance(decoded, list):
            raise ValueError("Storm locations must be a JSON list")
        return decoded
    return value


def parse_alert_areas(value: object) -> object:
    if value is None or (isinstance(value, str) and not value.strip()):
        return DEFAULT_ALERT_AREAS
    if isinstance(value, str):
        cleaned = value.strip()
        if cleaned.startswith("["):
            try:
                decoded = json.loads(cleaned)
            except (ValueError, RecursionError) as error:
                raise ValueError("Storm alert areas must be valid JSON") from error
            if not isinstance(decoded, list):
                raise ValueError("Storm alert areas must be a JSON list")
            return decoded
        return [part.strip() for part in cleaned.split(",") if part.strip()]
    return value
