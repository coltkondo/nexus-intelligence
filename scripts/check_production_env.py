#!/usr/bin/env python3
"""Preflight a Compose environment without printing secret or setting values."""

import argparse
import sys
from pathlib import Path

PASSWORD_KEYS = (
    "NEXUS_DB_ADMIN_PASSWORD",
    "NEXUS_DB_MIGRATOR_PASSWORD",
    "NEXUS_DB_APP_PASSWORD",
)
ACTIVATION_KEYS = (
    "NEXUS_USGS_ENABLED",
    "NEXUS_SKYLINE_ENABLED",
    "NEXUS_AVIATION_WEATHER_ENABLED",
    "NEXUS_STORM_ENABLED",
    "NEXUS_STORM_NWS_ENABLED",
    "NEXUS_STORM_OPEN_METEO_ENABLED",
    "NEXUS_STORM_RASTER_ENABLED",
    "NEXUS_STORM_ATMOSPHERE_ENABLED",
)
REQUIRED_NON_SECRET_KEYS = (
    "NEXUS_AIRPORTS",
    "NEXUS_STORM_STATIONS",
    "NEXUS_STORM_ALERT_AREAS",
)
READ_KEYS = (
    PASSWORD_KEYS
    + ACTIVATION_KEYS
    + REQUIRED_NON_SECRET_KEYS
    + ("NEXUS_SKYLINE_API_KEY",)
)
TRUE_VALUES = {"1", "true", "yes", "on"}
FALSE_VALUES = {"0", "false", "no", "off"}


def read_values(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for line_number, raw in enumerate(path.read_bytes().decode("utf-8").split("\n"), 1):
        if "\r" in raw:
            raise ValueError(f"CRLF line ending found on line {line_number}")
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key not in READ_KEYS:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        values[key] = value
    return values


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "env_file", type=Path, nargs="?", default=Path(".env.production")
    )
    parser.add_argument(
        "--require-activation",
        action="store_true",
        help="require explicit enabled collector flags and non-empty targets",
    )
    args = parser.parse_args()
    try:
        values = read_values(args.env_file)
    except (OSError, UnicodeError, ValueError) as error:
        print(f"ERROR: cannot read the protected environment file: {error}")
        return 2

    failures: list[str] = []
    missing = [key for key in PASSWORD_KEYS if not values.get(key)]
    short = [key for key in PASSWORD_KEYS if values.get(key) and len(values[key]) < 24]
    if missing:
        failures.append("missing database passwords: " + ", ".join(missing))
    if short:
        failures.append(
            "database passwords shorter than 24 characters: " + ", ".join(short)
        )
    passwords = [values[key] for key in PASSWORD_KEYS if values.get(key)]
    if len(set(passwords)) != len(passwords):
        failures.append("database role passwords must be distinct")

    if args.require_activation:
        absent = [key for key in ACTIVATION_KEYS if key not in values]
        disabled = [
            key
            for key in ACTIVATION_KEYS
            if key in values and values[key].strip().lower() not in TRUE_VALUES
        ]
        invalid = [
            key
            for key in ACTIVATION_KEYS
            if key in values
            and values[key].strip().lower() not in TRUE_VALUES | FALSE_VALUES
        ]
        if absent:
            failures.append(
                "activation flags must be explicit; missing: " + ", ".join(absent)
            )
        if disabled:
            failures.append(
                "collector activation flags are disabled: " + ", ".join(disabled)
            )
        if invalid:
            failures.append(
                "collector activation flags have invalid boolean values: "
                + ", ".join(invalid)
            )
        empty_targets = [key for key in REQUIRED_NON_SECRET_KEYS if not values.get(key)]
        if empty_targets:
            failures.append(
                "required collector targets are empty: " + ", ".join(empty_targets)
            )
        if not values.get("NEXUS_SKYLINE_API_KEY"):
            failures.append("NEXUS_SKYLINE_API_KEY is not set")

    if failures:
        for failure in failures:
            print(f"ERROR: {failure}")
        print(
            "Configuration delta: set the named keys in the protected environment "
            "file; no values were printed."
        )
        return 1
    print(
        "OK: database passwords are present, distinct, at least 24 characters, "
        "and have no carriage returns"
    )
    if args.require_activation:
        print(
            "OK: ATLAS, SKYLINE, airport weather and STORM activation flags are "
            "explicitly enabled; required targets are configured"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
