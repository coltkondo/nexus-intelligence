#!/usr/bin/env python3
"""NEXUS release and deployment tooling.

The commands operate on the existing production Compose project and named
database volume. Read-only commands are safe to run at any time. Deploy,
backup and rollback only act when their explicit confirmation flags are given.

No command reads or prints the protected environment file. Docker Compose
receives the file path and passes values to containers without this tool
exposing them.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
BACKEND_IMAGE = "nexus-intelligence-backend:0.1.0"
WEB_IMAGE = "nexus-intelligence-web:0.1.0"
PRIOR_TAG = "prior-release"
DEFAULT_BACKUP_DIR = Path("/var/backups/nexus-intelligence")
DEFAULT_MIN_FREE_MIB = 15360
HTTP_TIMEOUT_SECONDS = 15

REDACTIONS = (
    (
        re.compile(r"(?i)(NEXUS_[A-Z0-9_]*(?:PASSWORD|KEY|TOKEN)\s*=\s*)\S+"),
        r"\1[redacted]",
    ),
    (
        re.compile(r"(?i)(authorization\s*[:=]\s*)(?:bearer\s+|basic\s+)?[^\s,;]+"),
        r"\1[redacted]",
    ),
    (
        re.compile(
            r"(?i)((?:password|passwd|secret|api[_-]?key|token)"
            r"[\"']?\s*[:=]\s*[\"']?)[^\"'\s,;}]+"
        ),
        r"\1[redacted]",
    ),
    (re.compile(r"(?i)(Bearer\s+)[A-Za-z0-9._~+/=-]+"), r"\1[redacted]"),
    (re.compile(r"(https?://)[^/\s:@]+:[^/\s@]+@"), r"\1[redacted]@"),
)


class ToolError(RuntimeError):
    """A deployment check or command failed with a safe message."""


def utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def sanitize(text: str, *, line_limit: int = 500) -> str:
    """Remove credential-like values before output or diagnostics storage."""
    cleaned = text
    for pattern, replacement in REDACTIONS:
        cleaned = pattern.sub(replacement, cleaned)
    return "\n".join(line[:line_limit] for line in cleaned.splitlines())


def _json_bytes(payload: Any) -> bytes:
    return (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _write_private(path: Path, payload: Any) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_bytes(_json_bytes(payload))
    temporary.chmod(0o600)
    temporary.replace(path)


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ToolError(f"cannot read {path.name}: {sanitize(str(error))}") from error


@dataclass(frozen=True)
class Config:
    root: Path
    project: str
    env_file: Path
    compose_file: Path
    port: int
    volume: str
    backup_dir: Path
    min_free_mib: int
    docker: str
    git: str
    curl: str
    python: str
    check_env_script: Path
    manifest_path: Path

    @classmethod
    def from_env(cls) -> Config:
        root = Path(os.environ.get("NEXUS_REPO_ROOT", ROOT)).expanduser().resolve()

        def path_value(name: str, default: str) -> Path:
            value = Path(os.environ.get(name, default)).expanduser()
            return value if value.is_absolute() else root / value

        return cls(
            root=root,
            project=os.environ.get(
                "NEXUS_COMPOSE_PROJECT",
                os.environ.get("COMPOSE_PROJECT_NAME", "nexus-intelligence"),
            ),
            env_file=path_value("NEXUS_ENV_FILE", os.environ.get("ENV_FILE", ".env")),
            compose_file=path_value("NEXUS_COMPOSE_FILE", "compose.yaml"),
            port=int(os.environ.get("NEXUS_PORT", "8090")),
            volume=os.environ.get("NEXUS_DB_VOLUME", "nexus-intelligence_postgres"),
            backup_dir=path_value("NEXUS_BACKUP_DIR", str(DEFAULT_BACKUP_DIR)),
            min_free_mib=int(
                os.environ.get("NEXUS_MIN_FREE_MIB", str(DEFAULT_MIN_FREE_MIB))
            ),
            docker=os.environ.get("NEXUS_DOCKER_BIN", "docker"),
            git=os.environ.get("NEXUS_GIT_BIN", "git"),
            curl=os.environ.get("NEXUS_CURL_BIN", "curl"),
            python=os.environ.get("NEXUS_PYTHON_BIN", sys.executable),
            check_env_script=path_value(
                "NEXUS_CHECK_ENV_SCRIPT", "scripts/check_production_env.py"
            ),
            manifest_path=path_value(
                "NEXUS_RELEASE_MANIFEST", "backend/app/release_manifest.json"
            ),
        )


class Tool:
    def __init__(
        self,
        config: Config | None = None,
        runner: Callable[..., subprocess.CompletedProcess[Any]] | None = None,
    ):
        self.config = config or Config.from_env()
        self.runner = runner or subprocess.run

    def run(
        self,
        args: Sequence[object],
        *,
        allow_failure: bool = False,
        text: bool = True,
        input: Any = None,
        stdout: Any = None,
        env: dict[str, str] | None = None,
        timeout: int = 180,
    ) -> subprocess.CompletedProcess[Any]:
        command = [str(part) for part in args]
        kwargs: dict[str, Any] = {
            "cwd": self.config.root,
            "check": False,
            "timeout": timeout,
        }
        if env is not None:
            kwargs["env"] = env
        if input is not None:
            kwargs["input"] = input
        if stdout is None:
            kwargs["capture_output"] = True
            kwargs["text"] = text
        else:
            kwargs["stdout"] = stdout
            kwargs["stderr"] = subprocess.PIPE
            kwargs["text"] = False
        try:
            result = self.runner(command, **kwargs)
        except FileNotFoundError as error:
            raise ToolError(f"command not found: {command[0]}") from error
        except subprocess.TimeoutExpired as error:
            raise ToolError(f"command timed out: {command[0]}") from error
        if result.returncode and not allow_failure:
            stderr = result.stderr
            if isinstance(stderr, bytes):
                stderr = stderr.decode("utf-8", "replace")
            detail = sanitize(str(stderr or result.stdout or "")).strip()
            raise ToolError(
                f"command failed ({result.returncode}): {' '.join(command[:3])}"
                + (f"\n{detail}" if detail else "")
            )
        return result

    def compose(self, *args: object) -> list[object]:
        return [
            self.config.docker,
            "compose",
            "--project-name",
            self.config.project,
            "--env-file",
            self.config.env_file,
            "-f",
            self.config.compose_file,
            *args,
        ]

    def git(self, *args: object) -> list[object]:
        return [self.config.git, *args]

    def docker(self, *args: object) -> list[object]:
        return [self.config.docker, *args]

    def output(self, args: Sequence[object], **kwargs: Any) -> str:
        return str(self.run(args, **kwargs).stdout or "").strip()

    def git_commit(self) -> str:
        value = self.output(self.git("rev-parse", "HEAD")).strip()
        if not re.fullmatch(r"[0-9a-f]{7,40}", value):
            raise ToolError("cannot determine the repository commit")
        return value

    def image_id(self, image: str) -> str | None:
        result = self.run(
            self.docker("image", "inspect", image, "--format", "{{.Id}}"),
            allow_failure=True,
        )
        value = str(result.stdout or "").strip()
        return value or None

    def free_mib(self) -> int:
        return shutil.disk_usage(self.config.root).free // (1024 * 1024)

    def manifest(self) -> dict[str, Any]:
        payload = _read_json(self.config.manifest_path)
        if not isinstance(payload, dict):
            raise ToolError("release manifest is not an object")
        for key in ("version", "migration", "modules", "required_env"):
            if key not in payload:
                raise ToolError(f"release manifest is missing {key}")
        if not isinstance(payload["modules"], list) or not payload["modules"]:
            raise ToolError("release manifest has no included modules")
        if not isinstance(payload["required_env"], list):
            raise ToolError("release manifest has invalid required_env")
        if "upgrade_from" in payload and not isinstance(payload["upgrade_from"], list):
            raise ToolError("release manifest has invalid upgrade_from")
        return payload

    def check_clean_tree(self) -> None:
        dirty = self.output(self.git("status", "--porcelain", "--untracked-files=no"))
        if dirty:
            raise ToolError(
                "working tree has tracked changes; commit or revert them before "
                "deploying"
            )

    def check_environment(self) -> None:
        if not self.config.env_file.is_file():
            raise ToolError(
                f"protected environment file is missing: {self.config.env_file.name}"
            )
        result = self.run(
            [
                self.config.python,
                self.config.check_env_script,
                self.config.env_file,
            ],
            allow_failure=True,
        )
        if result.returncode:
            detail = sanitize(str(result.stdout or result.stderr or "")).strip()
            raise ToolError(
                "environment validation failed" + (f": {detail}" if detail else "")
            )

    def check_manifest(self) -> dict[str, Any]:
        manifest = self.manifest()
        if not re.fullmatch(r"[0-9a-z_]{1,64}", str(manifest["migration"])):
            raise ToolError("release manifest has an invalid migration identifier")
        return manifest

    def check_docker(self) -> None:
        self.run(self.docker("info", "--format", "{{.ServerVersion}}"))

    def check_compose(self) -> None:
        self.run(self.compose("config", "--quiet"))

    def check_port(self) -> None:
        actual = self.output(self.compose("port", "web", "8080"))
        expected = f"127.0.0.1:{self.config.port}"
        if actual != expected:
            raise ToolError(
                f"web port is {actual or 'unpublished'}, expected {expected}"
            )

    def check_volume(self) -> None:
        self.run(self.docker("volume", "inspect", self.config.volume))

    def check_disk(self) -> None:
        available = self.free_mib()
        if available < self.config.min_free_mib:
            raise ToolError(
                f"only {available} MiB free; {self.config.min_free_mib} MiB required"
            )

    def check_database(self, role: str) -> None:
        value = role.upper()
        command = (
            f'PGPASSWORD="$NEXUS_DB_{value}_PASSWORD" '
            f"psql -h 127.0.0.1 -U nexus_{role.lower()} -d nexus -Atc 'select 1'"
        )
        output = self.output(
            self.compose("exec", "-T", "db", "sh", "-c", command), timeout=30
        )
        if output != "1":
            raise ToolError(f"{role.lower()} database login did not return 1")

    def migration_current(self) -> str:
        output = self.output(
            self.compose(
                "run",
                "--rm",
                "--no-deps",
                "migrate",
                "alembic",
                "current",
            ),
            timeout=120,
        )
        for line in output.splitlines():
            cleaned = line.strip()
            if not cleaned:
                continue
            match = re.search(r"([0-9a-z_]+)\s+\(head\)", cleaned)
            if match:
                return match.group(1)
            if " " not in cleaned and cleaned != "INFO":
                return cleaned
        raise ToolError("cannot determine the database migration revision")

    def check_migration(self, expected: str | None = None) -> str:
        current = self.migration_current()
        manifest = self.check_manifest()
        wanted = expected or str(manifest["migration"])
        if current == wanted:
            return current
        allowed = {str(revision) for revision in manifest.get("upgrade_from", [])}
        if current not in allowed:
            raise ToolError(
                f"database migration {current} is not an allowed upgrade origin "
                f"for {wanted}"
            )
        print(f"Upgrade path: {current} -> {wanted}")
        return current

    def http_json(self, path: str) -> dict[str, Any]:
        url = f"http://127.0.0.1:{self.config.port}{path}"
        result = self.run(
            [
                self.config.curl,
                "-fsS",
                "--max-time",
                str(HTTP_TIMEOUT_SECONDS),
                url,
            ],
            allow_failure=True,
            timeout=HTTP_TIMEOUT_SECONDS + 5,
        )
        if result.returncode:
            raise ToolError(
                f"request failed for {path}: "
                + sanitize(str(result.stderr or result.stdout or "")).strip()
            )
        try:
            payload = json.loads(str(result.stdout or ""))
        except ValueError as error:
            raise ToolError(f"invalid JSON from {path}") from error
        if not isinstance(payload, dict):
            raise ToolError(f"unexpected JSON from {path}")
        return payload

    def worker_check(self) -> None:
        self.run(
            self.compose(
                "exec",
                "-T",
                "worker",
                "python",
                "-m",
                "app.worker",
                "--check",
            ),
            timeout=30,
        )


def preflight(tool: Tool) -> dict[str, Any]:
    checks = (
        ("release manifest", tool.check_manifest),
        ("clean checkout", tool.check_clean_tree),
        ("protected environment", tool.check_environment),
        ("docker daemon", tool.check_docker),
        ("compose rendering", tool.check_compose),
        ("loopback port", tool.check_port),
        ("database volume", tool.check_volume),
        ("disk headroom", tool.check_disk),
        ("application database login", lambda: tool.check_database("app")),
        ("migration database login", lambda: tool.check_database("migrator")),
        ("database migration", tool.check_migration),
    )
    for name, check in checks:
        try:
            check()
        except ToolError as error:
            raise ToolError(f"{name}: {error}") from error
        print(f"PASS {name}")
    manifest = tool.check_manifest()
    print(
        f"Preflight passed: NEXUS {manifest['version']} "
        f"at migration {manifest['migration']}"
    )
    return manifest


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def create_backup(tool: Tool, *, label: str = "manual") -> dict[str, Any]:
    tool.check_environment()
    tool.check_disk()
    backup_dir = tool.config.backup_dir
    backup_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    backup_dir.chmod(0o700)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    dump = backup_dir / f"nexus-{stamp}.pgdump"
    partial = backup_dir / f".nexus-{stamp}.partial"
    if dump.exists():
        raise ToolError(f"backup already exists: {dump.name}")
    try:
        with partial.open("wb") as handle:
            tool.run(
                tool.compose(
                    "exec",
                    "-T",
                    "db",
                    "pg_dump",
                    "-U",
                    "nexus_admin",
                    "-d",
                    "nexus",
                    "-Fc",
                ),
                text=False,
                stdout=handle,
                timeout=900,
            )
        if not partial.is_file() or partial.stat().st_size == 0:
            raise ToolError("pg_dump produced an empty archive")
        partial.replace(dump)
        dump.chmod(0o600)
    finally:
        if partial.exists():
            partial.unlink(missing_ok=True)
    digest = _sha256(dump)
    checksum = dump.with_name(dump.name + ".sha256")
    checksum.write_text(f"{digest}  {dump.name}\n", encoding="ascii")
    checksum.chmod(0o600)
    with dump.open("rb") as handle:
        tool.run(
            tool.compose("exec", "-T", "db", "pg_restore", "-l"),
            input=handle,
            text=False,
            timeout=120,
        )
    metadata = {
        "label": label,
        "created_at": utc_now(),
        "commit": tool.git_commit(),
        "migration": tool.migration_current(),
        "dump": dump.name,
        "sha256": digest,
        "bytes": dump.stat().st_size,
        "images": {
            "backend": tool.image_id(BACKEND_IMAGE),
            "web": tool.image_id(WEB_IMAGE),
        },
    }
    metadata_path = backup_dir / f"backup-{stamp}.json"
    _write_private(metadata_path, metadata)
    _write_private(backup_dir / "latest-backup.json", metadata)
    print(f"Backup archive: {dump}")
    print(f"Backup checksum: {checksum}")
    print(f"Backup metadata: {metadata_path}")
    print(f"Restore listing verified; migration {metadata['migration']}")
    return metadata


def _tag_previous_images(tool: Tool, metadata: dict[str, Any]) -> dict[str, str | None]:
    previous = {
        "backend": tool.image_id(BACKEND_IMAGE),
        "web": tool.image_id(WEB_IMAGE),
    }
    for name, image in (("backend", BACKEND_IMAGE), ("web", WEB_IMAGE)):
        identifier = previous[name]
        if identifier:
            tool.run(tool.docker("tag", identifier, f"{image}:{PRIOR_TAG}"))
    metadata["images"] = previous
    return previous


def _wait_for_ready(
    tool: Tool, *, wait_seconds: int, require_storm: bool = True
) -> None:
    deadline = time.monotonic() + max(wait_seconds, 0)
    last_error = ""
    while True:
        try:
            health = tool.http_json("/api/health")
            ready = tool.http_json("/api/ready")
            storm_ok = True
            storm_detail = ""
            if require_storm:
                storm = tool.http_json("/api/storm/status")
                storm_ok = storm.get("state") == "ok" and storm.get("partial") is False
                storm_detail = (
                    f"storm={storm.get('state')} partial={storm.get('partial')}"
                )
            if (
                health.get("status") == "ok"
                and ready.get("status") == "ready"
                and storm_ok
            ):
                return
            last_error = (
                f"health={health.get('status')} ready={ready.get('status')} "
                f"{storm_detail}"
            )
        except ToolError as error:
            last_error = str(error)
        if time.monotonic() >= deadline:
            raise ToolError(
                f"deployment did not become ready within {wait_seconds}s ({last_error})"
            )
        time.sleep(5)


def health_check(tool: Tool, *, wait_seconds: int = 120) -> dict[str, Any]:
    """Verify a rollback without requiring the new release manifest route."""
    _wait_for_ready(tool, wait_seconds=wait_seconds, require_storm=False)
    tool.worker_check()
    result = {
        "checks": {
            "health": "ok",
            "readiness": "ready",
            "worker": "fresh",
        },
        "generated_at": utc_now(),
    }
    print("Rollback health passed")
    return result


def verify(
    tool: Tool,
    *,
    wait_seconds: int = 120,
    json_path: Path | None = None,
) -> dict[str, Any]:
    _wait_for_ready(tool, wait_seconds=wait_seconds)

    warnings: list[str] = []
    checks: dict[str, Any] = {}
    manifest = tool.check_manifest()
    release = tool.http_json("/api/release")
    if release.get("version") != manifest["version"]:
        raise ToolError(
            f"running version {release.get('version')} does not match "
            f"{manifest['version']}"
        )
    if release.get("migration") != manifest["migration"]:
        raise ToolError(
            f"running migration {release.get('migration')} does not match "
            f"{manifest['migration']}"
        )
    if release.get("source") != "image":
        raise ToolError(
            "backend image has no release build metadata; build with deploy.sh"
        )
    running_commit = release.get("commit")
    expected_commit = tool.git_commit()
    if running_commit and running_commit != expected_commit:
        raise ToolError(
            f"running commit {running_commit[:12]} does not match "
            f"{expected_commit[:12]}"
        )
    checks["release"] = {
        "version": release.get("version"),
        "commit": running_commit,
        "migration": release.get("migration"),
    }

    atlas = tool.http_json("/api/earthquakes/source")
    atlas_state = atlas.get("state")
    if atlas_state not in {"fresh", "stale"}:
        raise ToolError(f"ATLAS source is {atlas_state}")
    if atlas_state == "stale":
        warnings.append("ATLAS source is stale")
    checks["atlas"] = {
        "state": atlas_state,
        "last_success_at": atlas.get("last_success_at"),
    }

    skyline = tool.http_json("/api/skyline/source")
    if not skyline.get("enabled"):
        raise ToolError("SKYLINE collection is disabled")
    skyline_state = skyline.get("state")
    if skyline_state not in {"fresh", "stale"}:
        raise ToolError(f"SKYLINE source is {skyline_state}")
    if skyline_state == "stale":
        warnings.append("SKYLINE source is stale")
    checks["skyline"] = {
        "state": skyline_state,
        "last_success_at": skyline.get("last_success_at"),
        "quota_used": skyline.get("quota_used"),
        "quota_limit": skyline.get("quota_limit"),
    }

    airports = tool.http_json("/api/skyline/airports")
    if not isinstance(airports.get("items"), list) or not airports["items"]:
        raise ToolError("airport list is empty")
    checks["airports"] = {"count": len(airports["items"])}

    providers = tool.http_json("/api/storm/providers")
    provider_rows = providers.get("providers")
    if not isinstance(provider_rows, list):
        raise ToolError("STORM provider report is malformed")
    failing = [
        row.get("provider", "unknown")
        for row in provider_rows
        if row.get("state") in {"failing", "never"}
    ]
    if failing:
        raise ToolError("STORM providers failing: " + ", ".join(sorted(failing)))
    stale = [
        row.get("provider", "unknown")
        for row in provider_rows
        if row.get("state") in {"stale", "cooldown"}
    ]
    if stale:
        warnings.append(
            "STORM providers needing attention: " + ", ".join(sorted(stale))
        )
    checks["storm"] = {
        "state": providers.get("state"),
        "requests_24h": providers.get("requests_24h"),
        "providers": {
            row.get("provider", "unknown"): row.get("state") for row in provider_rows
        },
    }

    tool.worker_check()
    checks["worker"] = {"heartbeat": "fresh"}

    result = {"checks": checks, "warnings": warnings, "generated_at": utc_now()}
    if json_path:
        json_path.write_bytes(_json_bytes(result))
        json_path.chmod(0o600)
    print("Verification passed")
    for name, value in checks.items():
        print(f"  {name}: {value}")
    for warning in warnings:
        print(f"  WARNING: {warning}")
    return result


def deploy(tool: Tool, *, yes: bool, wait_seconds: int = 120) -> dict[str, Any]:
    if not yes:
        raise ToolError("refusing to deploy without --yes")
    manifest = preflight(tool)
    backup = create_backup(tool, label="pre-deploy")
    commit = tool.git_commit()
    build_date = utc_now()
    previous = _tag_previous_images(tool, {})
    environment = os.environ.copy()
    environment["NEXUS_GIT_COMMIT"] = commit
    environment["NEXUS_BUILD_DATE"] = build_date
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    metadata_path = tool.config.backup_dir / f"deploy-{stamp}.json"
    metadata = {
        "created_at": utc_now(),
        "version": manifest["version"],
        "commit": commit,
        "build_date": build_date,
        "backup": backup["dump"],
        "previous_images": previous,
    }
    try:
        tool.run(
            tool.compose("build", "api", "web"),
            env=environment,
            timeout=1800,
        )
        tool.run(
            tool.compose(
                "run",
                "--rm",
                "--no-deps",
                "migrate",
                "alembic",
                "upgrade",
                "head",
            ),
            timeout=600,
        )
        tool.run(
            tool.compose("up", "-d", "--wait", "--wait-timeout", "180"),
            env=environment,
            timeout=360,
        )
        verify_result = verify(tool, wait_seconds=wait_seconds)
    except ToolError:
        metadata["status"] = "failed"
        _write_private(metadata_path, metadata)
        print(
            "Deployment did not complete. Previous images are tagged "
            f"{PRIOR_TAG}. Inspect logs with scripts/diagnostics.sh; do not run "
            "a destructive rollback without a verified backup.",
            file=sys.stderr,
        )
        raise
    metadata["status"] = "verified"
    metadata["verification"] = verify_result
    _write_private(metadata_path, metadata)
    print(f"Deployment metadata: {metadata_path}")
    return metadata


def _latest_metadata(tool: Tool) -> dict[str, Any]:
    deploys = sorted(
        tool.config.backup_dir.glob("deploy-*.json"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    candidates = deploys or sorted(
        tool.config.backup_dir.glob("backup-*.json"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    if not candidates:
        raise ToolError("no deployment or backup metadata found")
    payload = _read_json(candidates[0])
    if not isinstance(payload, dict):
        raise ToolError("deployment metadata is invalid")
    return payload


def _verify_backup(tool: Tool, backup: Path) -> None:
    if not backup.is_file():
        raise ToolError(f"backup archive is missing: {backup}")
    checksum = backup.with_name(backup.name + ".sha256")
    if not checksum.is_file():
        raise ToolError(f"backup checksum is missing: {checksum.name}")
    expected = checksum.read_text(encoding="ascii").split()[0]
    actual = _sha256(backup)
    if expected != actual:
        raise ToolError("backup checksum does not match")
    with backup.open("rb") as handle:
        tool.run(
            tool.compose("exec", "-T", "db", "pg_restore", "-l"),
            input=handle,
            text=False,
            timeout=120,
        )


def rollback(
    tool: Tool,
    *,
    yes: bool,
    downgrade_to: str | None,
    backup: Path | None,
    confirm_destructive: bool,
    wait_seconds: int = 120,
) -> dict[str, Any]:
    if not yes:
        raise ToolError("refusing to roll back without --yes")
    if downgrade_to:
        if not confirm_destructive:
            raise ToolError("schema downgrade requires --confirm-destructive")
        if backup is None:
            raise ToolError("schema downgrade requires --backup")
        _verify_backup(tool, backup)
    metadata = _latest_metadata(tool)
    images = metadata.get("images") or metadata.get("previous_images") or {}
    backend = images.get("backend")
    web = images.get("web")
    if not backend or not web:
        raise ToolError("no preserved application images are recorded")
    if downgrade_to:
        tool.run(
            tool.compose(
                "run",
                "--rm",
                "--no-deps",
                "migrate",
                "alembic",
                "downgrade",
                downgrade_to,
            ),
            timeout=600,
        )
    tool.run(tool.docker("tag", backend, BACKEND_IMAGE))
    tool.run(tool.docker("tag", web, WEB_IMAGE))
    tool.run(
        tool.compose(
            "up",
            "-d",
            "--no-build",
            "--force-recreate",
            "--wait",
            "--wait-timeout",
            "180",
        ),
        timeout=360,
    )
    return health_check(tool, wait_seconds=wait_seconds)


def _parse_json_lines(value: str) -> list[dict[str, Any]]:
    cleaned = value.strip()
    if not cleaned:
        return []
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, list):
            return [item for item in parsed if isinstance(item, dict)]
        if isinstance(parsed, dict):
            return [parsed]
    except ValueError:
        pass
    rows: list[dict[str, Any]] = []
    for line in cleaned.splitlines():
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict):
            rows.append(item)
    return rows


def _safe_api(tool: Tool, path: str) -> dict[str, Any]:
    try:
        return tool.http_json(path)
    except ToolError as error:
        return {"error": sanitize(str(error))}


def _host_memory() -> dict[str, int] | None:
    path = Path("/proc/meminfo")
    if not path.is_file():
        return None
    values: dict[str, int] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        key, _, rest = line.partition(":")
        if key in {"MemTotal", "MemAvailable"}:
            values[key] = int(rest.strip().split()[0]) // 1024
    if "MemTotal" not in values:
        return None
    return {
        "total_mib": values["MemTotal"],
        "available_mib": values.get("MemAvailable", 0),
    }


def _host_load() -> list[float] | None:
    try:
        return [round(value, 2) for value in os.getloadavg()]
    except AttributeError:
        return None
    except OSError:
        return None


def _disk_usage(root: Path) -> dict[str, int]:
    usage = shutil.disk_usage(root)
    return {
        "total_mib": usage.total // (1024 * 1024),
        "used_mib": usage.used // (1024 * 1024),
        "free_mib": usage.free // (1024 * 1024),
    }


def _sanitize_value(value: Any) -> Any:
    if isinstance(value, str):
        return sanitize(value)
    if isinstance(value, list):
        return [_sanitize_value(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _sanitize_value(item) for key, item in value.items()}
    return value


def collect_diagnostics(tool: Tool) -> dict[str, Any]:
    containers = _parse_json_lines(
        tool.output(
            tool.compose("ps", "--format", "json"),
            allow_failure=True,
        )
    )
    stats = _parse_json_lines(
        tool.output(
            tool.docker("stats", "--no-stream", "--format", "json"),
            allow_failure=True,
        )
    )
    db_size = tool.output(
        tool.compose(
            "exec",
            "-T",
            "db",
            "psql",
            "-U",
            "nexus_admin",
            "-d",
            "nexus",
            "-Atc",
            "select pg_size_pretty(pg_database_size('nexus'))",
        ),
        allow_failure=True,
    )
    try:
        migration = tool.migration_current()
    except ToolError as error:
        migration = sanitize(str(error))
    worker = tool.run(
        tool.compose(
            "exec",
            "-T",
            "worker",
            "python",
            "-m",
            "app.worker",
            "--check",
        ),
        allow_failure=True,
        timeout=30,
    )
    logs = tool.run(
        tool.compose("logs", "--no-color", "--tail=200", "api", "worker"),
        allow_failure=True,
    )
    log_lines = sanitize(str(logs.stdout or logs.stderr or "")).splitlines()
    errors = [
        line
        for line in log_lines
        if re.search(r"(?i)\b(error|exception|traceback|failed|critical)\b", line)
    ][:40]
    backups = []
    if tool.config.backup_dir.is_dir():
        for path in sorted(
            tool.config.backup_dir.glob("*"),
            key=lambda item: item.stat().st_mtime,
            reverse=True,
        )[:20]:
            backups.append(
                {
                    "name": path.name,
                    "bytes": path.stat().st_size,
                    "modified_at": datetime.fromtimestamp(
                        path.stat().st_mtime, UTC
                    ).isoformat(),
                }
            )
    latest_backup = tool.config.backup_dir / "latest-backup.json"
    if latest_backup.is_file():
        backups_meta: Any = _read_json(latest_backup)
    else:
        backups_meta = None
    release = _safe_api(tool, "/api/release")
    storm = _safe_api(tool, "/api/storm/status")
    storm_providers = _safe_api(tool, "/api/storm/providers")
    skyline = _safe_api(tool, "/api/skyline/source")
    atlas = _safe_api(tool, "/api/earthquakes/source")
    airports = _safe_api(tool, "/api/skyline/airports/sources")
    data = {
        "generated_at": utc_now(),
        "release": release,
        "git": {
            "commit": tool.output(
                tool.git("rev-parse", "HEAD"), allow_failure=True
            ).strip()
            or None,
            "dirty": bool(
                tool.output(
                    tool.git("status", "--porcelain", "--untracked-files=no"),
                    allow_failure=True,
                ).strip()
            ),
        },
        "containers": containers,
        "container_stats": stats,
        "host": {
            "memory": _host_memory(),
            "load": _host_load(),
            "disk": _disk_usage(tool.config.root),
        },
        "database": {"size": db_size or None, "migration": migration},
        "worker": {
            "heartbeat": worker.returncode == 0,
            "output": sanitize(str(worker.stdout or worker.stderr or "")).strip(),
        },
        "providers": {
            "storm": storm,
            "storm_requests_24h": storm_providers.get("requests_24h"),
            "skyline": skyline,
            "atlas": atlas,
            "airports": airports,
        },
        "latest_collections": {
            "atlas": atlas.get("last_success_at"),
            "skyline": skyline.get("last_success_at"),
            "storm": {
                row.get("provider", "unknown"): row.get("last_success_at")
                for row in storm_providers.get("providers", [])
                if isinstance(row, dict)
            }
            if isinstance(storm_providers.get("providers"), list)
            else {},
        },
        "errors": errors,
        "backups": {"files": backups, "latest": backups_meta},
    }
    return _sanitize_value(data)


def format_diagnostics(data: dict[str, Any]) -> str:
    release = data.get("release") or {}
    lines = [
        "NEXUS DIAGNOSTICS",
        f"Generated: {data.get('generated_at')}",
        (
            "Release: "
            f"{release.get('version', 'unknown')} "
            f"{release.get('commit') or '(development build)'} "
            f"source={release.get('source', 'unknown')}"
        ),
        f"Git: {data.get('git', {}).get('commit')} "
        f"dirty={data.get('git', {}).get('dirty')}",
        "",
        "Containers:",
    ]
    for row in data.get("containers", []):
        lines.append(
            "  "
            f"{row.get('Service') or row.get('Name')}: "
            f"{row.get('State')} {row.get('Health') or ''}"
        )
    lines.extend(["", "Container resources:"])
    for row in data.get("container_stats", []):
        lines.append(
            f"  {row.get('Name')}: CPU={row.get('CPUPerc')} MEM={row.get('MemUsage')}"
        )
    host = data.get("host", {})
    lines.extend(
        [
            "",
            "Host:",
            f"  memory: {host.get('memory')}",
            f"  load: {host.get('load')}",
            f"  disk: {host.get('disk')}",
            "",
            "Database:",
            f"  size: {data.get('database', {}).get('size')}",
            f"  migration: {data.get('database', {}).get('migration')}",
            "",
            f"Worker heartbeat: {data.get('worker', {}).get('heartbeat')}",
            "",
            "Providers:",
            f"  STORM state: {(data.get('providers', {}).get('storm') or {}).get('state')}",
            f"  SKYLINE state: "
            f"{(data.get('providers', {}).get('skyline') or {}).get('state')}",
            f"  ATLAS state: "
            f"{(data.get('providers', {}).get('atlas') or {}).get('state')}",
            f"  STORM requests 24h: {data.get('providers', {}).get('storm_requests_24h')}",
            f"  SKYLINE quota: "
            f"{(data.get('providers', {}).get('skyline') or {}).get('quota_used')}"
            f"/{(data.get('providers', {}).get('skyline') or {}).get('quota_limit')}",
            f"  Airport aircraft quota: "
            f"{((data.get('providers', {}).get('airports') or {}).get('aircraft') or {}).get('quota_used')}"
            f"/{((data.get('providers', {}).get('airports') or {}).get('aircraft') or {}).get('quota_limit')}",
            "",
            "Latest collections:",
            f"  {data.get('latest_collections')}",
            "",
            "Recent sanitized errors:",
        ]
    )
    errors = data.get("errors", [])
    lines.extend([f"  {line}" for line in errors] if errors else ["  none"])
    lines.extend(["", "Backups:"])
    files = data.get("backups", {}).get("files", [])
    lines.extend(
        [
            f"  {row.get('name')} ({row.get('bytes')} bytes, {row.get('modified_at')})"
            for row in files
        ]
        or ["  none"]
    )
    return "\n".join(lines)


def write_diagnostics(
    data: dict[str, Any], *, output_dir: Path | None = None
) -> tuple[Path, Path]:
    directory = output_dir or Path(tempfile.gettempdir()) / "nexus-diagnostics"
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    directory.chmod(0o700)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    text_path = directory / f"nexus-diagnostics-{stamp}.txt"
    json_path = directory / f"nexus-diagnostics-{stamp}.json"
    text_path.write_text(format_diagnostics(data) + "\n", encoding="utf-8")
    text_path.chmod(0o600)
    json_path.write_bytes(_json_bytes(data))
    json_path.chmod(0o600)
    return text_path, json_path


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="NEXUS release tooling")
    subcommands = parser.add_subparsers(dest="command", required=True)
    subcommands.add_parser("preflight", help="validate the production checkout")
    subcommands.add_parser("backup", help="create and verify a database backup")
    deploy_parser = subcommands.add_parser("deploy", help="build and deploy")
    deploy_parser.add_argument("--yes", action="store_true")
    deploy_parser.add_argument("--wait-seconds", type=int, default=120)
    verify_parser = subcommands.add_parser("verify", help="verify live services")
    verify_parser.add_argument("--wait-seconds", type=int, default=120)
    verify_parser.add_argument("--json", type=Path, dest="json_path")
    rollback_parser = subcommands.add_parser("rollback", help="roll back")
    rollback_parser.add_argument("--yes", action="store_true")
    rollback_parser.add_argument("--downgrade-to")
    rollback_parser.add_argument("--backup", type=Path)
    rollback_parser.add_argument("--confirm-destructive", action="store_true")
    rollback_parser.add_argument("--wait-seconds", type=int, default=120)
    diagnostics_parser = subcommands.add_parser(
        "diagnostics", help="collect a sanitized operator report"
    )
    diagnostics_parser.add_argument("--output-dir", type=Path)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    tool = Tool()
    try:
        if args.command == "preflight":
            preflight(tool)
        elif args.command == "backup":
            create_backup(tool)
        elif args.command == "deploy":
            deploy(tool, yes=args.yes, wait_seconds=args.wait_seconds)
        elif args.command == "verify":
            verify(
                tool,
                wait_seconds=args.wait_seconds,
                json_path=args.json_path,
            )
        elif args.command == "rollback":
            rollback(
                tool,
                yes=args.yes,
                downgrade_to=args.downgrade_to,
                backup=args.backup,
                confirm_destructive=args.confirm_destructive,
                wait_seconds=args.wait_seconds,
            )
        elif args.command == "diagnostics":
            data = collect_diagnostics(tool)
            text_path, json_path = write_diagnostics(data, output_dir=args.output_dir)
            print(format_diagnostics(data))
            print(f"\nReport: {text_path}")
            print(f"JSON: {json_path}")
        return 0
    except ToolError as error:
        print(f"ERROR: {sanitize(str(error))}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
