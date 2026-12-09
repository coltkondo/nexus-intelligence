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
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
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
DEFAULT_RETENTION = 14
VERIFICATION_KINDS = ("collection_present", "provider_states", "source_state")
DEPLOY_LOCK_NAME = ".deployment.lock"
STALE_LOCK_SECONDS = 6 * 60 * 60
COMPOSE_GLOBAL_OPTIONS = frozenset(
    {"--project-name", "--env-file", "-f", "--file", "--profile", "--project-directory"}
)
STREAMED_STAGES = frozenset({"image build", "database migration", "startup"})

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


def _popen_stream(
    command: list[str],
    *,
    cwd: Path,
    env: dict[str, str] | None,
    timeout: int,
    sink: Callable[[str], None],
) -> int:
    """Run a command and forward merged stdout and stderr line by line."""
    process = subprocess.Popen(
        command,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        errors="replace",
    )
    expired = threading.Event()

    def stop() -> None:
        expired.set()
        process.kill()

    timer = threading.Timer(max(int(timeout), 1), stop)
    timer.daemon = True
    timer.start()
    try:
        if process.stdout is None:
            raise ToolError("command produced no output stream")
        for line in process.stdout:
            sink(line.rstrip("\n"))
        returncode = process.wait()
    finally:
        timer.cancel()
        if process.stdout is not None:
            process.stdout.close()
    if expired.is_set():
        raise subprocess.TimeoutExpired(command, timeout)
    return returncode


def utc_now() -> str:
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def sanitize(text: str, *, line_limit: int = 500) -> str:
    """Remove credential-like values before output or diagnostics storage."""
    cleaned = text
    for pattern, replacement in REDACTIONS:
        cleaned = pattern.sub(replacement, cleaned)
    return "\n".join(line[:line_limit] for line in cleaned.splitlines())


def command_label(command: Sequence[str]) -> str:
    """Name the operation an operator must understand, not only the prefix.

    Docker Compose puts the project, environment and file options before the
    subcommand. A failure message that stops at ``docker compose
    --project-name`` hides what failed, so skip those options here.
    """
    parts = [str(part) for part in command]
    if not parts:
        return "command"
    if parts[0].endswith("docker") and len(parts) > 1 and parts[1] == "compose":
        index = 2
        while index + 1 < len(parts) and parts[index] in COMPOSE_GLOBAL_OPTIONS:
            index += 2
        return "docker compose " + " ".join(parts[index : index + 5])
    if parts[0].endswith("docker"):
        return " ".join(parts[:4])
    return " ".join(parts[:3])


class DeploymentLog:
    """Protected, sanitized record of a deployment attempt.

    The log is written as each line arrives, so an interrupted build still
    leaves the operator the output that explains the failure.
    """

    def __init__(self, path: Path):
        self.path = path
        _write_private_bytes(path, b"")

    def write(self, text: str) -> None:
        if not text.endswith("\n"):
            text += "\n"
        with self.path.open("a", encoding="utf-8", newline="\n") as handle:
            handle.write(text)

    def command(self, args: Sequence[object]) -> None:
        self.write("$ " + sanitize(" ".join(str(part) for part in args)))

    def output(self, value: str) -> None:
        for line in str(value or "").splitlines():
            cleaned = sanitize(line)
            if cleaned.strip():
                print(cleaned, flush=True)
                self.write(cleaned)

    def sink(self, line: str) -> None:
        self.output(str(line))


def _json_bytes(payload: Any) -> bytes:
    return (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _write_private(path: Path, payload: Any) -> None:
    _write_private_bytes(path, _json_bytes(payload))


def _write_private_bytes(path: Path, payload: bytes) -> None:
    temporary = path.with_name(path.name + f".{os.getpid()}.tmp")
    temporary.write_bytes(payload)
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
    retention: int = DEFAULT_RETENTION
    lock_timeout_seconds: int = 30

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
            retention=int(os.environ.get("NEXUS_BACKUP_RETENTION", DEFAULT_RETENTION)),
            lock_timeout_seconds=int(
                os.environ.get("NEXUS_DEPLOY_LOCK_TIMEOUT_SECONDS", "30")
            ),
        )


class Tool:
    def __init__(
        self,
        config: Config | None = None,
        runner: Callable[..., subprocess.CompletedProcess[Any]] | None = None,
        streamer: Callable[..., int] | None = None,
    ):
        self.config = config or Config.from_env()
        self.runner = runner or subprocess.run
        self.streamer = streamer

    def run(
        self,
        args: Sequence[object],
        *,
        allow_failure: bool = False,
        text: bool = True,
        input: Any = None,
        stdin: Any = None,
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
        # A binary file handle must go to stdin. subprocess.run(input=...) only
        # accepts str or bytes, so an open archive fails with a memoryview error
        # and must never be read into memory to work around that.
        if stdin is not None:
            kwargs["stdin"] = stdin
        elif input is not None:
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
                f"command failed ({result.returncode}): {command_label(command)}"
                + (f"\n{detail}" if detail else "")
            )
        return result

    def stream(
        self,
        args: Sequence[object],
        *,
        sink: Callable[[str], None],
        env: dict[str, str] | None = None,
        timeout: int = 1800,
        allow_failure: bool = False,
    ) -> None:
        """Run a command and pass each output line to ``sink`` as it arrives.

        Build and migration output is long. Capturing it until exit hides the
        progress and can lose everything when the command is interrupted.
        """
        command = [str(part) for part in args]
        streamer = self.streamer or _popen_stream
        try:
            returncode = streamer(
                command,
                cwd=self.config.root,
                env=env,
                timeout=timeout,
                sink=sink,
            )
        except FileNotFoundError as error:
            raise ToolError(f"command not found: {command[0]}") from error
        except subprocess.TimeoutExpired as error:
            raise ToolError(f"command timed out: {command[0]}") from error
        if returncode and not allow_failure:
            raise ToolError(f"command failed ({returncode}): {command_label(command)}")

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
        value = self.output(self.git("rev-parse", "HEAD")).strip().lower()
        if not re.fullmatch(r"[0-9a-f]{40}", value):
            raise ToolError("cannot determine the full repository commit")
        return value

    def image_id(self, image: str) -> str | None:
        result = self.run(
            self.docker("image", "inspect", image, "--format", "{{.Id}}"),
            allow_failure=True,
        )
        value = str(result.stdout or "").strip()
        return value or None

    def tag_image_id(self, reference: str) -> str | None:
        result = self.run(
            self.docker("image", "inspect", reference, "--format", "{{.Id}}"),
            allow_failure=True,
        )
        value = str(result.stdout or "").strip()
        return value or None

    def running_image_id(self, service: str) -> str | None:
        """Return the image ID that a running container uses.

        An image tag is mutable. After a failed build the tag can name a new,
        untested image while the container still runs the known-working image.
        Only the container's image ID proves what is running.
        """
        result = self.run(self.compose("ps", "-q", service), allow_failure=True)
        containers = str(result.stdout or "").strip().splitlines()
        if not containers:
            return None
        inspect = self.run(
            self.docker("inspect", "--format", "{{.Image}}", containers[0]),
            allow_failure=True,
        )
        value = str(inspect.stdout or "").strip()
        return value or None

    def recovery_report(self) -> dict[str, dict[str, str | None]]:
        report: dict[str, dict[str, str | None]] = {
            "running": {},
            "current": {},
            "preserved": {},
        }
        for name, image, service in (
            ("backend", BACKEND_IMAGE, "api"),
            ("web", WEB_IMAGE, "web"),
        ):
            repository = image.rsplit(":", 1)[0]
            report["running"][name] = self.running_image_id(service)
            report["current"][name] = self.image_id(image)
            report["preserved"][name] = self.tag_image_id(f"{repository}:{PRIOR_TAG}")
        return report

    def check_recovery_images(self) -> dict[str, dict[str, str | None]]:
        """Report a replaced image tag while the old container still runs.

        This check is read-only. It never changes the database, so the normal
        schema compatibility check still runs afterwards.
        """
        report = self.recovery_report()
        replaced = [
            name
            for name, current in report["current"].items()
            if current
            and report["running"].get(name)
            and current != report["running"][name]
        ]
        if replaced:
            print(
                "NOTICE: application image tags no longer match the running "
                f"containers for {', '.join(sorted(replaced))}."
            )
            print(
                "NOTICE: a previous build replaced the tags and the old "
                "containers are still running. The deployment preserves the "
                f"running image IDs and will not overwrite an existing "
                f"{PRIOR_TAG} tag."
            )
        elif any(report["preserved"].values()):
            print(f"NOTICE: recovery images are tagged {PRIOR_TAG}.")
        return report

    def image_revision(self, image: str) -> str | None:
        result = self.run(
            self.docker(
                "image",
                "inspect",
                image,
                "--format",
                '{{ index .Config.Labels "org.opencontainers.image.revision" }}',
            ),
            allow_failure=True,
        )
        value = str(result.stdout or "").strip().lower()
        return value if re.fullmatch(r"[0-9a-f]{40}", value) else None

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
        verification = payload.get("verification")
        if not isinstance(verification, list) or not verification:
            raise ToolError("release manifest has no module verification registry")
        names: set[str] = set()
        for entry in verification:
            if not isinstance(entry, dict):
                raise ToolError("release manifest verification entry is not an object")
            name = entry.get("name")
            if not isinstance(name, str) or not re.fullmatch(
                r"[a-z][a-z0-9_]{0,31}", name
            ):
                raise ToolError(
                    "release manifest verification entry has an invalid name"
                )
            if name in names:
                raise ToolError(f"release manifest verification repeats {name}")
            names.add(name)
            if entry.get("kind") not in VERIFICATION_KINDS:
                raise ToolError(f"verification {name} has an unsupported kind")
            path = entry.get("path")
            if not isinstance(path, str) or not path.startswith("/api/"):
                raise ToolError(f"verification {name} has an invalid API path")
            label = entry.get("label", name)
            if not isinstance(label, str) or not label.strip():
                raise ToolError(f"verification {name} has an invalid label")
        return payload

    def check_clean_tree(self) -> None:
        # Untracked files can change a Docker build even when every tracked file
        # is committed. Include them so the reviewed commit is the built commit.
        dirty = self.output(self.git("status", "--porcelain", "--untracked-files=all"))
        if dirty:
            raise ToolError(
                "working tree has tracked or untracked changes; commit or remove "
                "them before deploying"
            )

    def check_identity(
        self, expect_commit: str | None = None, expect_tag: str | None = None
    ) -> None:
        """Require the deployed HEAD to be the reviewed revision."""
        head = self.git_commit()
        if expect_commit:
            wanted = str(expect_commit).strip().lower()
            if not re.fullmatch(r"[0-9a-f]{7,40}", wanted):
                raise ToolError("--expect-commit must be a hexadecimal commit")
            if not head.startswith(wanted):
                raise ToolError(
                    f"HEAD {head[:12]} does not match --expect-commit {wanted[:12]}"
                )
        if expect_tag:
            tag = str(expect_tag).strip()
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._/-]{0,127}", tag):
                raise ToolError("--expect-tag is not a valid tag name")
            resolved = (
                self.output(
                    self.git("rev-parse", "--verify", f"refs/tags/{tag}^{{commit}}"),
                    allow_failure=True,
                )
                .strip()
                .lower()
            )
            if not re.fullmatch(r"[0-9a-f]{40}", resolved):
                raise ToolError(f"release tag {tag} does not exist in this checkout")
            if resolved != head:
                raise ToolError(
                    f"release tag {tag} points at {resolved[:12]}, not HEAD {head[:12]}"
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
                "--require-activation",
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


def preflight(
    tool: Tool,
    *,
    expect_commit: str | None = None,
    expect_tag: str | None = None,
) -> dict[str, Any]:
    checks = (
        ("release manifest", tool.check_manifest),
        (
            "release identity",
            lambda: tool.check_identity(expect_commit, expect_tag),
        ),
        ("clean checkout", tool.check_clean_tree),
        ("protected environment", tool.check_environment),
        ("docker daemon", tool.check_docker),
        ("compose rendering", tool.check_compose),
        ("loopback port", tool.check_port),
        ("database volume", tool.check_volume),
        ("recovery images", tool.check_recovery_images),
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


@contextmanager
def deployment_lock(tool: Tool) -> Iterator[None]:
    """Reject concurrent deploy/rollback operations with an atomic lock.

    The lock is a file created with O_EXCL, so it also works on the Windows
    development host. A lock older than six hours is treated as abandoned; a
    live process must otherwise remove it explicitly.
    """
    directory = tool.config.backup_dir
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    directory.chmod(0o700)
    path = directory / DEPLOY_LOCK_NAME
    deadline = time.monotonic() + max(tool.config.lock_timeout_seconds, 0)
    while True:
        try:
            descriptor = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            try:
                age = time.time() - path.stat().st_mtime
            except OSError:
                age = 0
            if age > STALE_LOCK_SECONDS:
                path.unlink(missing_ok=True)
                continue
            if time.monotonic() >= deadline:
                raise ToolError(
                    f"another deployment is active ({path.name}); remove it only "
                    "after confirming no release process is running"
                ) from None
            time.sleep(0.25)
            continue
        try:
            os.write(descriptor, f"{os.getpid()} {utc_now()}\n".encode("ascii"))
        finally:
            os.close(descriptor)
        break
    try:
        yield
    finally:
        path.unlink(missing_ok=True)


def create_backup(tool: Tool, *, label: str = "manual") -> dict[str, Any]:
    tool.check_environment()
    tool.check_disk()
    backup_dir = tool.config.backup_dir
    backup_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    backup_dir.chmod(0o700)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    dump = backup_dir / f"nexus-{stamp}.pgdump"
    partial = backup_dir / f".nexus-{stamp}.partial"
    checksum = dump.with_name(dump.name + ".sha256")
    metadata_path = backup_dir / f"backup-{stamp}.json"
    if dump.exists() or checksum.exists() or metadata_path.exists():
        raise ToolError(f"backup already exists: {dump.name}")
    try:
        descriptor = os.open(partial, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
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
        # Validate while still hidden under the dot-prefixed partial name. A
        # truncated archive must never become a valid-looking backup.
        with partial.open("rb") as handle:
            tool.run(
                tool.compose("exec", "-T", "db", "pg_restore", "-l"),
                stdin=handle,
                text=False,
                timeout=120,
            )
        digest = _sha256(partial)
        partial.chmod(0o600)
        partial.replace(dump)
        dump.chmod(0o600)
        _write_private_bytes(checksum, f"{digest}  {dump.name}\n".encode("ascii"))
        metadata = {
            "label": label,
            "status": "verified",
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
        _write_private(metadata_path, metadata)
        _write_private(backup_dir / "latest-backup.json", metadata)
    except Exception:
        # Do not leave a complete archive without its checksum/metadata. Such
        # an orphan is exactly what an operator could mistake for a valid backup.
        partial.unlink(missing_ok=True)
        dump.unlink(missing_ok=True)
        checksum.unlink(missing_ok=True)
        metadata_path.unlink(missing_ok=True)
        raise
    print(f"Backup archive: {dump}")
    print(f"Backup checksum: {checksum}")
    print(f"Backup metadata: {metadata_path}")
    print(f"Restore listing verified; migration {metadata['migration']}")
    return metadata


def prune_backups(
    tool: Tool, *, keep: int | None = None, apply: bool = False
) -> dict[str, Any]:
    """Apply a guarded retention policy, dry-run unless explicitly asked."""
    keep_count = keep if keep is not None else tool.config.retention
    if keep_count < 2:
        raise ToolError("retention must keep at least two backups")
    directory = tool.config.backup_dir
    protected: set[str] = set()
    protected_names = ["last-good.json", "latest-backup.json"]
    protected_names.extend(path.name for path in directory.glob("deploy-*.json"))
    for metadata_name in protected_names:
        path = directory / metadata_name
        if not path.is_file():
            continue
        payload = _read_json(path)
        if not isinstance(payload, dict):
            continue
        if metadata_name.startswith("deploy-") and payload.get("status") == "failed":
            continue
        # A deployment record points at its pre-deploy archive with "backup";
        # a backup record uses "dump". Protect either form.
        for key in ("backup", "dump"):
            if isinstance(payload.get(key), str):
                protected.add(str(payload[key]))
    candidates = sorted(
        directory.glob("backup-*.json"),
        key=lambda path: path.stat().st_mtime,
        reverse=True,
    )
    removed: list[str] = []
    planned: list[str] = []
    for metadata_path in candidates[keep_count:]:
        metadata = _read_json(metadata_path)
        if not isinstance(metadata, dict):
            raise ToolError(f"invalid backup metadata: {metadata_path.name}")
        name = metadata.get("dump")
        if (
            not isinstance(name, str)
            or Path(name).name != name
            or not name.endswith(".pgdump")
        ):
            raise ToolError(f"unsafe backup metadata: {metadata_path.name}")
        dump = directory / name
        checksum = dump.with_name(dump.name + ".sha256")
        if not dump.is_file() or not checksum.is_file():
            raise ToolError(
                f"refusing retention while {name} or its checksum is missing"
            )
        if name in protected:
            raise ToolError(
                f"refusing retention: {name} is referenced by last-good or latest backup"
            )
        planned.append(name)
        if apply:
            dump.unlink()
            checksum.unlink()
            metadata_path.unlink()
            removed.append(name)
    result = {
        "keep": keep_count,
        "dry_run": not apply,
        "planned": planned,
        "removed": removed,
    }
    for name in planned:
        print(f"{'DELETE' if apply else 'WOULD DELETE'} {name}")
    if not planned:
        print(f"Retention: nothing to prune (keep {keep_count})")
    return result


def _preserve_previous_images(
    tool: Tool, metadata: dict[str, Any], log: DeploymentLog
) -> dict[str, str | None]:
    """Preserve the images that are actually running, not the mutable tags.

    A failed build can move ``0.1.0`` to a new image while the old containers
    keep running. Tagging the mutable name in that state would destroy the only
    known-working recovery image. The running container image ID wins, and an
    existing ``prior-release`` image is never replaced by a later attempt.
    """
    report = tool.recovery_report()
    images: dict[str, str | None] = {}
    actions: dict[str, str] = {}
    for name, image in (("backend", BACKEND_IMAGE), ("web", WEB_IMAGE)):
        repository = image.rsplit(":", 1)[0]
        running = report["running"][name]
        current = report["current"][name]
        preserved = report["preserved"][name]
        target = running or current
        if preserved and target and preserved != target:
            actions[name] = "kept the existing recovery image"
            images[name] = preserved
            log.write(
                f"Recovery image {repository}:{PRIOR_TAG} stays at {preserved}; "
                f"the image tag currently names {target}."
            )
            continue
        if target:
            tool.run(tool.docker("tag", target, f"{repository}:{PRIOR_TAG}"))
            actions[name] = (
                "tagged the running image" if running else "tagged the existing image"
            )
            images[name] = target
            log.write(f"Recovery image {repository}:{PRIOR_TAG} -> {target}")
        else:
            actions[name] = "no image available yet"
            images[name] = preserved
    metadata["previous_images"] = images
    metadata["recovery"] = {
        "tag": PRIOR_TAG,
        "running_images": report["running"],
        "image_tags_at_start": report["current"],
        "existing_recovery_images": report["preserved"],
        "actions": actions,
    }
    return images


def _begin_stage(
    metadata: dict[str, Any], metadata_path: Path, log: DeploymentLog, name: str
) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "name": name,
        "status": "running",
        "started_at": utc_now(),
    }
    metadata.setdefault("stages", []).append(entry)
    _write_private(metadata_path, metadata)
    log.write("")
    log.write(f"==> STAGE: {name}")
    print(f"==> Stage: {name}", flush=True)
    return entry


def _end_stage(
    metadata: dict[str, Any],
    metadata_path: Path,
    log: DeploymentLog,
    entry: dict[str, Any],
    *,
    status: str = "passed",
) -> None:
    entry["status"] = status
    entry["finished_at"] = utc_now()
    try:
        started = datetime.fromisoformat(entry["started_at"].replace("Z", "+00:00"))
        entry["duration_seconds"] = round(
            (datetime.now(UTC) - started).total_seconds(), 3
        )
    except ValueError:
        entry["duration_seconds"] = None
    _write_private(metadata_path, metadata)
    log.write(f"<== STAGE: {entry['name']} {status} ({entry['duration_seconds']}s)")
    print(
        f"<== Stage complete: {entry['name']} ({entry['duration_seconds']}s)",
        flush=True,
    )


def _stage_command(
    tool: Tool,
    log: DeploymentLog,
    entry: dict[str, Any],
    args: Sequence[object],
    *,
    env: dict[str, str] | None = None,
    timeout: int = 180,
) -> None:
    """Run a stage command and report its name when it fails."""
    log.command(args)
    try:
        if entry["name"] in STREAMED_STAGES:
            tool.stream(args, sink=log.sink, env=env, timeout=timeout)
        else:
            result = tool.run(args, env=env, timeout=timeout)
            log.output(str(result.stdout or ""))
            if result.stderr:
                log.output(str(result.stderr))
    except ToolError as error:
        raise ToolError(f"{entry['name']} failed: {error}") from error


def _wait_for_ready(
    tool: Tool, *, wait_seconds: int, require_storm: bool = False
) -> None:
    """Wait for deployment health only, never for live provider freshness.

    Provider data is intentionally assessed later by :func:`verify`. Treating a
    provider in its first collection cycle as a deployment failure makes a
    healthy release look broken and encourages repeated upstream requests.
    """
    deadline = time.monotonic() + max(wait_seconds, 0)
    last_error = ""
    while True:
        try:
            health = tool.http_json("/api/health")
            ready = tool.http_json("/api/ready")
            if health.get("status") == "ok" and ready.get("status") == "ready":
                return
            last_error = f"health={health.get('status')} ready={ready.get('status')}"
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


def _verification_label(entry: dict[str, Any]) -> str:
    return str(entry.get("label") or entry["name"])


def _check_source_state(
    tool: Tool, entry: dict[str, Any], warnings: list[str]
) -> tuple[dict[str, Any], Any, dict[str, Any]]:
    label = _verification_label(entry)
    data = tool.http_json(str(entry["path"]))
    if entry.get("require_enabled") and not data.get("enabled"):
        raise ToolError(f"{label} collection is disabled in production configuration")
    state = data.get("state")
    payload: dict[str, Any] = {
        "state": state,
        "last_success_at": data.get("last_success_at"),
    }
    for key in ("quota_used", "quota_limit"):
        if key in data:
            payload[key] = data.get(key)
    issue = False
    if state in {"fresh", "stale"}:
        if state == "stale":
            warnings.append(f"{label} source is stale")
            issue = True
    else:
        warnings.append(f"{label} live data is {state or 'unavailable'}")
        issue = True
    normalized = str(state) if state else "unavailable"
    status = {"state": normalized, "issue": issue, "pending": False}
    return payload, normalized, status


def _check_collection_present(
    tool: Tool, entry: dict[str, Any], warnings: list[str]
) -> tuple[dict[str, Any], Any, dict[str, Any]]:
    label = _verification_label(entry)
    data = tool.http_json(str(entry["path"]))
    field = str(entry.get("field") or "items")
    rows = data.get(field)
    count = len(rows) if isinstance(rows, list) else 0
    if count == 0:
        warnings.append(f"{label} list is empty")
    status = {"state": None, "issue": count == 0, "pending": False}
    return {"count": count}, None, status


def _check_provider_states(
    tool: Tool, entry: dict[str, Any], warnings: list[str]
) -> tuple[dict[str, Any], Any, dict[str, Any]]:
    label = _verification_label(entry)
    data = tool.http_json(str(entry["path"]))
    field = str(entry.get("field") or "providers")
    rows = data.get(field)
    if not isinstance(rows, list) or not rows:
        raise ToolError(f"{label} provider report is empty or malformed")
    provider_states = {
        str(row.get("provider", "unknown")): str(row.get("state", "unavailable"))
        for row in rows
        if isinstance(row, dict)
    }
    if not provider_states:
        raise ToolError(f"{label} provider report has no provider rows")
    failing = [name for name, state in provider_states.items() if state == "failing"]
    pending = [name for name, state in provider_states.items() if state == "never"]
    attention = [
        name
        for name, state in provider_states.items()
        if state in {"stale", "cooldown"}
    ]
    if failing:
        warnings.append(f"{label} providers failing: " + ", ".join(sorted(failing)))
    if pending:
        warnings.append(
            f"{label} providers awaiting first collection: "
            + ", ".join(sorted(pending))
        )
    if attention:
        warnings.append(
            f"{label} providers needing attention: " + ", ".join(sorted(attention))
        )
    payload = {
        "state": data.get("state"),
        "requests_24h": data.get("requests_24h"),
        "providers": provider_states,
    }
    status = {
        "state": None,
        "issue": bool(failing or attention),
        "pending": bool(pending),
    }
    return payload, provider_states, status


VERIFICATION_HANDLERS: dict[
    str, Callable[..., tuple[dict[str, Any], Any, dict[str, Any]]]
] = {
    "collection_present": _check_collection_present,
    "provider_states": _check_provider_states,
    "source_state": _check_source_state,
}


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
    image_revisions = {
        "backend": tool.image_revision(BACKEND_IMAGE),
        "web": tool.image_revision(WEB_IMAGE),
    }
    mismatched = {
        name: revision
        for name, revision in image_revisions.items()
        if revision != expected_commit
    }
    if mismatched:
        raise ToolError(
            "application image revision labels do not match the deployed commit: "
            + ", ".join(
                f"{name}={revision or 'missing'}"
                for name, revision in sorted(mismatched.items())
            )
        )
    checks["deployment"] = {
        "status": "verified",
        "version": release.get("version"),
        "commit": running_commit,
        "migration": release.get("migration"),
        "image_revisions": image_revisions,
    }

    # Live-data checks come from the release manifest registry, so a future
    # module adds its endpoint there instead of editing this control flow.
    # Live state is reported separately and never turns a healthy deployment
    # into a failed one; a provider awaiting its first cycle is "pending".
    module_live: dict[str, Any] = {}
    live_states: dict[str, str] = {}
    issues = False
    pending = False
    for entry in manifest["verification"]:
        name = str(entry["name"])
        handler = VERIFICATION_HANDLERS[str(entry["kind"])]
        payload, live_value, status = handler(tool, entry, warnings)
        checks[name] = payload
        if live_value is not None:
            module_live[name] = live_value
        if status["state"] is not None:
            live_states[name] = str(status["state"])
        issues = issues or bool(status["issue"])
        pending = pending or bool(status["pending"])

    tool.worker_check()
    checks["infrastructure"] = {
        "health": "ok",
        "readiness": "ready",
        "worker": "fresh",
    }

    if live_states and not set(live_states.values()).intersection({"fresh", "stale"}):
        live_status = "unavailable"
    elif issues:
        live_status = "degraded"
    elif pending:
        live_status = "pending"
    else:
        live_status = "fresh"
    checks["live_data"] = {
        "status": live_status,
        **module_live,
        "note": "Live state is separate from deployment health.",
    }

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


def deploy(
    tool: Tool,
    *,
    yes: bool,
    wait_seconds: int = 120,
    expect_commit: str | None = None,
    expect_tag: str | None = None,
) -> dict[str, Any]:
    if not yes:
        raise ToolError("refusing to deploy without --yes")
    with deployment_lock(tool):
        return _deploy_locked(
            tool,
            wait_seconds=wait_seconds,
            expect_commit=expect_commit,
            expect_tag=expect_tag,
        )


def _deploy_locked(
    tool: Tool,
    *,
    wait_seconds: int,
    expect_commit: str | None = None,
    expect_tag: str | None = None,
) -> dict[str, Any]:
    backup_dir = tool.config.backup_dir
    backup_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    backup_dir.chmod(0o700)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    metadata_path = backup_dir / f"deploy-{stamp}.json"
    log_path = backup_dir / f"deploy-{stamp}.log"
    log = DeploymentLog(log_path)
    metadata: dict[str, Any] = {
        "status": "started",
        "created_at": utc_now(),
        "release_ref": expect_tag or expect_commit,
        "release_tag": expect_tag,
        "stages": [],
        "log": log_path.name,
    }
    # Persist intent before changing images or the database. A process failure
    # must not erase the evidence needed to recover or diagnose the attempt.
    _write_private(metadata_path, metadata)
    current_stage: dict[str, Any] | None = None
    print(f"Deployment log: {log_path}", flush=True)
    try:
        current_stage = _begin_stage(metadata, metadata_path, log, "preflight")
        manifest = preflight(tool, expect_commit=expect_commit, expect_tag=expect_tag)
        _end_stage(metadata, metadata_path, log, current_stage)
        current_stage = None

        current_stage = _begin_stage(metadata, metadata_path, log, "database backup")
        backup = create_backup(tool, label="pre-deploy")
        commit = tool.git_commit()
        build_date = utc_now()
        previous_release = _safe_api(tool, "/api/release")
        from_migration = tool.migration_current()
        metadata.update(
            {
                "version": manifest["version"],
                "commit": commit,
                "git_describe": tool.output(
                    tool.git("describe", "--tags", "--always"),
                    allow_failure=True,
                ),
                "build_date": build_date,
                "from_migration": from_migration,
                "target_migration": manifest["migration"],
                "compose_sha256": _sha256(tool.config.compose_file),
                "previous_release": previous_release,
                "backup": backup["dump"],
                "backup_sha256": backup["sha256"],
                "backup_metadata": backup,
            }
        )
        _end_stage(metadata, metadata_path, log, current_stage)
        current_stage = None

        current_stage = _begin_stage(
            metadata, metadata_path, log, "preserve previous images"
        )
        _preserve_previous_images(tool, metadata, log)
        _end_stage(metadata, metadata_path, log, current_stage)
        current_stage = None

        environment = os.environ.copy()
        environment["NEXUS_GIT_COMMIT"] = commit
        environment["NEXUS_BUILD_DATE"] = build_date

        current_stage = _begin_stage(metadata, metadata_path, log, "image build")
        _stage_command(
            tool,
            log,
            current_stage,
            tool.compose("build", "api", "web"),
            env=environment,
            timeout=1800,
        )
        metadata["images"] = {
            "backend": tool.image_id(BACKEND_IMAGE),
            "web": tool.image_id(WEB_IMAGE),
        }
        _end_stage(metadata, metadata_path, log, current_stage)
        current_stage = None

        current_stage = _begin_stage(metadata, metadata_path, log, "database migration")
        _stage_command(
            tool,
            log,
            current_stage,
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
        _end_stage(metadata, metadata_path, log, current_stage)
        current_stage = None

        current_stage = _begin_stage(metadata, metadata_path, log, "startup")
        _stage_command(
            tool,
            log,
            current_stage,
            tool.compose("up", "-d", "--wait", "--wait-timeout", "180"),
            env=environment,
            timeout=360,
        )
        _end_stage(metadata, metadata_path, log, current_stage)
        current_stage = None

        current_stage = _begin_stage(metadata, metadata_path, log, "verification")
        verify_result = verify(tool, wait_seconds=wait_seconds)
        _end_stage(metadata, metadata_path, log, current_stage)
        current_stage = None
    except Exception as error:
        failed_stage = current_stage["name"] if current_stage else "unknown"
        if current_stage is not None and current_stage.get("status") == "running":
            _end_stage(metadata, metadata_path, log, current_stage, status="failed")
        metadata["status"] = "failed"
        metadata["failed_stage"] = failed_stage
        metadata["error"] = sanitize(str(error))[:1000]
        metadata["failed_at"] = utc_now()
        _write_private(metadata_path, metadata)
        log.write(f"FAILED during {failed_stage}: {sanitize(str(error))}")
        print(
            f"Deployment failed during stage: {failed_stage}\n"
            f"Reason: {sanitize(str(error))}\n"
            f"Deployment log: {log_path}\n"
            f"Deployment metadata: {metadata_path}",
            file=sys.stderr,
        )
        print(
            f"Previous images that ran before this attempt are tagged "
            f"{PRIOR_TAG} and are not replaced by a retry. Inspect logs with "
            "scripts/diagnostics.sh; do not run a destructive rollback without "
            "a verified backup.",
            file=sys.stderr,
        )
        raise
    metadata["status"] = "verified"
    metadata["verified_at"] = utc_now()
    metadata["verification"] = verify_result
    _write_private(metadata_path, metadata)
    _write_private(backup_dir / "last-good.json", metadata)
    log.write("Deployment verified; last-good.json recorded.")
    print(f"Deployment metadata: {metadata_path}")
    print(f"Deployment log: {log_path}")
    print("Known-good release recorded in last-good.json")
    return metadata


def _latest_metadata(tool: Tool) -> dict[str, Any]:
    """Return only a verified known-good record, never a failed attempt."""
    last_good = tool.config.backup_dir / "last-good.json"
    if last_good.is_file():
        payload = _read_json(last_good)
        if not isinstance(payload, dict) or payload.get("status") not in {
            None,
            "verified",
        }:
            raise ToolError("last-good deployment metadata is invalid")
        return payload
    for path in sorted(
        tool.config.backup_dir.glob("deploy-*.json"),
        key=lambda item: item.stat().st_mtime,
        reverse=True,
    ):
        payload = _read_json(path)
        if (
            isinstance(payload, dict)
            and payload.get("status", "verified") == "verified"
        ):
            return payload
    raise ToolError("no verified deployment or backup metadata found")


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
            stdin=handle,
            text=False,
            timeout=120,
        )


def _schema_compatibility(
    tool: Tool, metadata: dict[str, Any], downgrade_to: str | None
) -> tuple[str, str | None]:
    """Fail closed unless the database can serve the recorded release."""
    current = tool.migration_current()
    # A known-good release is compatible with its own target schema, not the
    # schema that happened to exist before it was first deployed.
    compatible = (
        metadata.get("target_migration")
        or metadata.get("migration")
        or metadata.get("from_migration")
    )
    target = metadata.get("target_migration")
    if not isinstance(compatible, str) or not re.fullmatch(
        r"[0-9a-z_]{1,64}", compatible
    ):
        raise ToolError(
            "recorded release has no schema compatibility metadata; refusing "
            "to guess whether the database matches its images"
        )
    if downgrade_to:
        if not re.fullmatch(r"[0-9a-z_]{1,64}", downgrade_to):
            raise ToolError("invalid --downgrade-to migration identifier")
        if downgrade_to != compatible:
            raise ToolError(
                f"target migration {downgrade_to} is not the recorded compatible "
                f"revision {compatible}; refusing unverified schema downgrade"
            )
        return current, downgrade_to
    if current != compatible:
        raise ToolError(
            f"database migration {current} is not compatible with the recorded "
            f"release schema {compatible}; supply --downgrade-to {compatible} "
            "with an explicit destructive confirmation"
            + (f" (recorded target was {target})" if target else "")
        )
    return current, None


def rollback(
    tool: Tool,
    *,
    yes: bool,
    downgrade_to: str | None,
    backup: Path | None,
    confirm_destructive: bool,
    allow_compose_change: bool = False,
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
    with deployment_lock(tool):
        return _rollback_locked(
            tool,
            downgrade_to=downgrade_to,
            backup=backup,
            allow_compose_change=allow_compose_change,
            wait_seconds=wait_seconds,
        )


def _rollback_locked(
    tool: Tool,
    *,
    downgrade_to: str | None,
    backup: Path | None,
    allow_compose_change: bool,
    wait_seconds: int,
) -> dict[str, Any]:
    metadata = _latest_metadata(tool)
    recorded_compose = metadata.get("compose_sha256")
    if not isinstance(recorded_compose, str) or not tool.config.compose_file.is_file():
        raise ToolError(
            "recorded release has no compose compatibility hash; refusing to "
            "restore images against an unverified configuration"
        )
    current_compose = _sha256(tool.config.compose_file)
    if current_compose != recorded_compose and not allow_compose_change:
        raise ToolError(
            "compose.yaml differs from the verified release; inspect the change "
            "and pass --allow-compose-change only after confirming old images "
            "can start with the current configuration"
        )
    images = metadata.get("images") or metadata.get("previous_images") or {}
    backend = images.get("backend")
    web = images.get("web")
    if not backend or not web:
        raise ToolError("no preserved application images are recorded")
    current, requested_downgrade = _schema_compatibility(tool, metadata, downgrade_to)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    state_path = tool.config.backup_dir / f"rollback-{stamp}.json"
    state: dict[str, Any] = {
        "status": "started",
        "started_at": utc_now(),
        "from_migration": current,
        "target_migration": requested_downgrade or current,
        "release_commit": metadata.get("commit"),
        "images": {"backend": backend, "web": web},
        "backup": backup.name if backup else None,
    }
    _write_private(state_path, state)
    try:
        # Stop consumers before any schema change and before swapping images.
        tool.run(tool.compose("stop", "api", "worker"), timeout=120)
        if requested_downgrade:
            tool.run(
                tool.compose(
                    "run",
                    "--rm",
                    "--no-deps",
                    "migrate",
                    "alembic",
                    "downgrade",
                    requested_downgrade,
                ),
                timeout=600,
            )
            actual = tool.migration_current()
            if actual != requested_downgrade:
                raise ToolError(
                    f"schema downgrade ended at {actual}, expected {requested_downgrade}"
                )
        tool.run(tool.docker("tag", backend, BACKEND_IMAGE))
        tool.run(tool.docker("tag", web, WEB_IMAGE))
        # Explicit services and --no-deps prevent the one-shot migrate service
        # from re-upgrading a deliberately downgraded database. Retaining the
        # existing db container also avoids touching its volume.
        tool.run(
            tool.compose(
                "up",
                "-d",
                "--no-build",
                "--no-deps",
                "--force-recreate",
                "api",
                "worker",
                "web",
                "--wait",
                "--wait-timeout",
                "180",
            ),
            timeout=360,
        )
        result = health_check(tool, wait_seconds=wait_seconds)
    except Exception as error:
        state["status"] = "failed"
        state["error"] = sanitize(str(error))[:1000]
        state["failed_at"] = utc_now()
        _write_private(state_path, state)
        raise
    state["status"] = "verified"
    state["verified_at"] = utc_now()
    state["result"] = result
    _write_private(state_path, state)
    print(f"Rollback metadata: {state_path}")
    return result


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
        (
            f"Git: {data.get('git', {}).get('commit')} "
            f"dirty={data.get('git', {}).get('dirty')}"
        ),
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
            (
                f"  SKYLINE state: "
                f"{(data.get('providers', {}).get('skyline') or {}).get('state')}"
            ),
            (
                f"  ATLAS state: "
                f"{(data.get('providers', {}).get('atlas') or {}).get('state')}"
            ),
            f"  STORM requests 24h: {data.get('providers', {}).get('storm_requests_24h')}",
            (
                f"  SKYLINE quota: "
                f"{(data.get('providers', {}).get('skyline') or {}).get('quota_used')}"
                f"/{(data.get('providers', {}).get('skyline') or {}).get('quota_limit')}"
            ),
            (
                f"  Airport aircraft quota: "
                f"{((data.get('providers', {}).get('airports') or {}).get('aircraft') or {}).get('quota_used')}"
                f"/{((data.get('providers', {}).get('airports') or {}).get('aircraft') or {}).get('quota_limit')}"
            ),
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
    preflight_parser = subcommands.add_parser(
        "preflight", help="validate the production checkout"
    )
    subcommands.add_parser("backup", help="create and verify a database backup")
    deploy_parser = subcommands.add_parser("deploy", help="build and deploy")
    deploy_parser.add_argument("--yes", action="store_true")
    deploy_parser.add_argument("--wait-seconds", type=int, default=120)
    for identity_parser in (preflight_parser, deploy_parser):
        identity_parser.add_argument(
            "--expect-commit",
            help="refuse unless HEAD matches this reviewed commit",
        )
        identity_parser.add_argument(
            "--expect-tag",
            help="refuse unless this tag exists and points at HEAD",
        )
    verify_parser = subcommands.add_parser("verify", help="verify live services")
    verify_parser.add_argument("--wait-seconds", type=int, default=120)
    verify_parser.add_argument("--json", type=Path, dest="json_path")
    rollback_parser = subcommands.add_parser("rollback", help="roll back")
    rollback_parser.add_argument("--yes", action="store_true")
    rollback_parser.add_argument("--downgrade-to")
    rollback_parser.add_argument("--backup", type=Path)
    rollback_parser.add_argument("--confirm-destructive", action="store_true")
    rollback_parser.add_argument("--allow-compose-change", action="store_true")
    rollback_parser.add_argument("--wait-seconds", type=int, default=120)
    diagnostics_parser = subcommands.add_parser(
        "diagnostics", help="collect a sanitized operator report"
    )
    diagnostics_parser.add_argument("--output-dir", type=Path)
    prune_parser = subcommands.add_parser(
        "prune-backups", help="apply the guarded backup retention policy"
    )
    prune_parser.add_argument("--keep", type=int)
    prune_parser.add_argument(
        "--apply",
        action="store_true",
        help="delete old archives; without this flag the command is a dry run",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    tool = Tool()
    try:
        if args.command == "preflight":
            preflight(
                tool,
                expect_commit=args.expect_commit,
                expect_tag=args.expect_tag,
            )
        elif args.command == "backup":
            create_backup(tool)
        elif args.command == "deploy":
            deploy(
                tool,
                yes=args.yes,
                wait_seconds=args.wait_seconds,
                expect_commit=args.expect_commit,
                expect_tag=args.expect_tag,
            )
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
                allow_compose_change=args.allow_compose_change,
                wait_seconds=args.wait_seconds,
            )
        elif args.command == "diagnostics":
            data = collect_diagnostics(tool)
            text_path, json_path = write_diagnostics(data, output_dir=args.output_dir)
            print(format_diagnostics(data))
            print(f"\nReport: {text_path}")
            print(f"JSON: {json_path}")
        elif args.command == "prune-backups":
            prune_backups(tool, keep=args.keep, apply=args.apply)
        return 0
    except ToolError as error:
        print(f"ERROR: {sanitize(str(error))}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
