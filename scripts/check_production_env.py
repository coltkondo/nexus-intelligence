#!/usr/bin/env python3
"""Preflight an existing Compose environment without printing secret values."""

import argparse
import sys
from pathlib import Path

PASSWORD_KEYS = (
    "NEXUS_DB_ADMIN_PASSWORD",
    "NEXUS_DB_MIGRATOR_PASSWORD",
    "NEXUS_DB_APP_PASSWORD",
)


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
        if key not in PASSWORD_KEYS:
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
    args = parser.parse_args()
    try:
        values = read_values(args.env_file)
    except (OSError, UnicodeError, ValueError) as error:
        print(f"ERROR: cannot read the protected environment file: {error}")
        return 2
    missing = [key for key in PASSWORD_KEYS if not values.get(key)]
    short = [key for key in PASSWORD_KEYS if values.get(key) and len(values[key]) < 24]
    if missing:
        print("ERROR: missing database passwords: " + ", ".join(missing))
    if short:
        print(
            "ERROR: database passwords shorter than 24 characters: " + ", ".join(short)
        )
    if len(set(values.values())) != len(values):
        print("ERROR: database role passwords must be distinct")
    if missing or short or len(set(values.values())) != len(values):
        return 1
    print(
        "OK: all three database passwords are present, distinct, at least 24 "
        "characters, and have no carriage returns"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
