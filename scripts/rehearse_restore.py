#!/usr/bin/env python3
"""Rehearse a NEXUS backup restore in a disposable PostgreSQL container.

The production volume name is never accepted as an argument. The script creates
a unique temporary volume, restores the archive into it, checks the Alembic
revision and representative row counts, then removes the container and volume.
It is safe to run on a development machine that has Docker.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import secrets
import subprocess
import sys
import time
from pathlib import Path

DEFAULT_IMAGE = (
    "postgis/postgis:18-3.7@"
    "sha256:50e0ff06abeb94b6722ec9b64ae06adea4271b0c7f200934b81be72a2d7a827a"
)
TABLES = (
    "nexus.worker_runs",
    "nexus.earthquakes",
    "nexus.airports",
    "nexus.storm_stations",
    "nexus.storm_raster_frames",
    "nexus.storm_alerts",
)


class RehearsalError(RuntimeError):
    pass


def run(
    args: list[str], *, check: bool = True, stdin=None, **kwargs
) -> subprocess.CompletedProcess:
    # A file handle must be forwarded as stdin; input= only accepts str or
    # bytes. Text mode still applies to captured stdout and stderr.
    if stdin is not None:
        kwargs.setdefault("stdin", stdin)
    kwargs.setdefault("text", True)
    result = subprocess.run(args, capture_output=True, check=False, **kwargs)
    if check and result.returncode:
        detail = (result.stderr or result.stdout or "").strip().splitlines()
        tail = " | ".join(line[-300:] for line in detail[-4:])
        raise RehearsalError(
            f"command failed: {' '.join(args[:3])}" + (f" ({tail})" if tail else "")
        )
    return result


def docker(*args: str, **kwargs) -> subprocess.CompletedProcess:
    return run(["docker", *args], **kwargs)


def verify_checksum(backup: Path) -> str:
    checksum = backup.with_name(backup.name + ".sha256")
    if not backup.is_file():
        raise RehearsalError(f"backup archive is missing: {backup}")
    if not checksum.is_file():
        raise RehearsalError(f"backup checksum is missing: {checksum.name}")
    expected = checksum.read_text(encoding="ascii").split()[0]
    digest = hashlib.sha256()
    with backup.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    actual = digest.hexdigest()
    if expected != actual:
        raise RehearsalError("backup checksum does not match")
    return actual


def wait_ready(container: str) -> None:
    """Wait past the image's temporary initialization server.

    pg_isready alone is true while the entrypoint's short-lived initialization
    server is accepting connections, then that server shuts down. Require a
    real query after the restart and a short settle period.
    """
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        result = docker(
            "exec",
            container,
            "pg_isready",
            "-U",
            "postgres",
            "-d",
            "nexus",
            check=False,
        )
        if result.returncode == 0:
            query = docker(
                "exec",
                container,
                "psql",
                "-U",
                "postgres",
                "-d",
                "nexus",
                "-Atc",
                "select 1",
                check=False,
            )
            if query.returncode == 0 and query.stdout.strip() == "1":
                time.sleep(2)
                return
        time.sleep(1)
    raise RehearsalError("temporary PostgreSQL did not become ready")


def existing_tables(container: str) -> set[str]:
    result = docker(
        "exec",
        container,
        "psql",
        "-U",
        "postgres",
        "-d",
        "nexus",
        "-Atc",
        "select tablename from pg_tables where schemaname = 'nexus'",
    )
    return set(result.stdout.split())


def counts(container: str) -> dict[str, int]:
    """Count representative tables that the archived revision actually has.

    A backup taken before a later migration cannot contain that migration's
    tables, so absence is reported by omission, not as a failed count.
    """
    present = existing_tables(container)
    found: dict[str, int] = {}
    for table in TABLES:
        if table.removeprefix("nexus.") not in present:
            continue
        query = f"select count(*) from {table}"
        result = docker(
            "exec", container, "psql", "-U", "postgres", "-d", "nexus", "-Atc", query
        )
        value = result.stdout.strip()
        if not re.fullmatch(r"\d+", value):
            raise RehearsalError(f"count query failed for {table}")
        found[table] = int(value)
    return found


def migration(container: str) -> str:
    result = docker(
        "exec",
        container,
        "psql",
        "-U",
        "postgres",
        "-d",
        "nexus",
        "-Atc",
        "select version_num from nexus.alembic_version",
    )
    value = result.stdout.strip()
    if not re.fullmatch(r"[0-9a-z_]{1,64}", value):
        raise RehearsalError("restored database has an invalid Alembic revision")
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backup", type=Path)
    parser.add_argument("--image", default=DEFAULT_IMAGE)
    parser.add_argument("--expect-migration")
    parser.add_argument(
        "--expect-count",
        action="append",
        default=[],
        metavar="TABLE=MIN",
        help="require at least MIN rows in a representative table",
    )
    args = parser.parse_args()
    if args.image == "":
        raise SystemExit("ERROR: image is empty")
    digest = verify_checksum(args.backup)

    suffix = secrets.token_hex(6)
    container = f"nexus-restore-rehearsal-{suffix}"
    volume = f"nexus-restore-rehearsal-{suffix}"
    created = False
    try:
        docker("volume", "create", volume)
        created = True
        docker(
            "run",
            "-d",
            "--name",
            container,
            "-e",
            f"POSTGRES_PASSWORD={secrets.token_urlsafe(32)}",
            "-e",
            "POSTGRES_DB=nexus",
            "-v",
            f"{volume}:/var/lib/postgresql",
            args.image,
        )
        wait_ready(container)
        # The production archive contains the PostGIS extension and its system
        # schemas. The rehearsal image already provides those; restore only the
        # application's nexus schema so system-schema ownership cannot cause a
        # false failure (or touch anything outside the disposable database).
        docker(
            "exec",
            container,
            "psql",
            "-U",
            "postgres",
            "-d",
            "nexus",
            "-v",
            "ON_ERROR_STOP=1",
            "-c",
            "CREATE EXTENSION IF NOT EXISTS postgis; CREATE SCHEMA IF NOT EXISTS nexus",
        )
        docker("cp", str(args.backup), f"{container}:/tmp/nexus.pgdump")
        docker(
            "exec",
            container,
            "pg_restore",
            "-U",
            "postgres",
            "-d",
            "nexus",
            "--schema=nexus",
            "--no-owner",
            "--no-privileges",
            "--exit-on-error",
            "/tmp/nexus.pgdump",
        )
        actual = migration(container)
        if args.expect_migration and actual != args.expect_migration:
            raise RehearsalError(
                f"restored migration {actual} does not match {args.expect_migration}"
            )
        found = counts(container)
        for requirement in args.expect_count:
            table, _, raw = requirement.partition("=")
            if table not in TABLES or not raw.isdigit():
                raise RehearsalError(f"invalid --expect-count: {requirement}")
            if found[table] < int(raw):
                raise RehearsalError(
                    f"{table} restored {found[table]} rows, expected at least {raw}"
                )
        print(
            json.dumps(
                {
                    "restored": True,
                    "migration": actual,
                    "counts": found,
                    "archive_sha256": digest,
                },
                indent=2,
                sort_keys=True,
            )
        )
    finally:
        docker("rm", "-f", container, check=False)
        if created:
            docker("volume", "rm", "-f", volume, check=False)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, RehearsalError, subprocess.SubprocessError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1) from error
