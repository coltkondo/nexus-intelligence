import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlparse

import pytest

ROOT = Path(__file__).resolve().parents[2]
MANIFEST = ROOT / "backend" / "app" / "release_manifest.json"
SPEC = importlib.util.spec_from_file_location(
    "release_tool", ROOT / "scripts" / "release_tool.py"
)
assert SPEC and SPEC.loader
release_tool = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = release_tool
SPEC.loader.exec_module(release_tool)

COMMIT = "a" * 40
MIGRATION = "0008_storm_alert_intelligence"


def make_config(tmp_path: Path, **overrides):
    values = {
        "root": tmp_path,
        "project": "nexus-intelligence",
        "env_file": tmp_path / ".env",
        "compose_file": tmp_path / "compose.yaml",
        "port": 8090,
        "volume": "nexus-intelligence_postgres",
        "backup_dir": tmp_path / "backups",
        "min_free_mib": 1,
        "docker": "docker",
        "git": "git",
        "curl": "curl",
        "python": "python3",
        "check_env_script": tmp_path / "check.py",
        "manifest_path": MANIFEST,
    }
    values.update(overrides)
    return release_tool.Config(**values)


class FakeRuntime:
    def __init__(self):
        self.commit = COMMIT
        self.tags = {"release-test": COMMIT}
        self.dirty = ""
        self.ready = "ready"
        self.storm_state = "ok"
        self.partial = False
        self.storm_providers = [
            {"provider": "nws", "state": "fresh"},
            {"provider": "open_meteo", "state": "fresh"},
        ]
        self.fail_migration = False
        self.fail_restore = False
        self.worker_code = 0
        self.logs = ""
        self.worker_output = "worker ok\n"
        self.migration = MIGRATION
        self.commands: list[list[str]] = []
        self.image_ids = {"backend": "sha256:image", "web": "sha256:image"}
        self.preserved_ids = {
            "backend": "sha256:image",
            "web": "sha256:image",
        }
        self.running_ids: dict[str, str | None] = {"api": None, "web": None}
        self.fail_build = False
        self.build_output = ""

    def stream(self, command, *, cwd, env, timeout, sink):
        self.commands.append(command)
        joined = " ".join(command)
        if " compose " in f" {joined} " and "build api web" in joined:
            for line in self.build_output.splitlines():
                sink(line)
            if self.fail_build:
                return 1
            self.image_ids = {"backend": "sha256:new-b", "web": "sha256:new-w"}
            return 0
        if " compose " in f" {joined} " and " run --rm --no-deps migrate " in joined:
            sink("INFO  [alembic.runtime.migration] Context impl PostgreSQLImpl.")
            if self.fail_migration:
                sink("NEXUS_DB_MIGRATOR_PASSWORD=top-secret-value")
                return 1
            self.migration = MIGRATION
            return 0
        if " compose " in f" {joined} " and "up -d" in joined:
            sink("Container nexus-intelligence-api-1  Started")
            return 0
        return 0

    @staticmethod
    def result(command, code=0, stdout="", stderr=""):
        return subprocess.CompletedProcess(command, code, stdout, stderr)

    def __call__(self, command, **kwargs):
        self.commands.append(command)
        joined = " ".join(command)
        if command[:3] == ["git", "rev-parse", "--verify"]:
            match = re.fullmatch(r"refs/tags/(.+)\^\{commit\}", command[-1])
            tag = match.group(1) if match else None
            commit = self.tags.get(tag) if tag else None
            if not commit:
                return self.result(command, 128, "", "fatal: needed a single revision")
            return self.result(command, stdout=commit + "\n")
        if command[:2] == ["git", "rev-parse"]:
            return self.result(command, stdout=self.commit + "\n")
        if command[:2] == ["git", "status"]:
            return self.result(command, stdout=self.dirty)
        if " docker info " in f" {joined} ":
            return self.result(command, stdout="29.1.3\n")
        if " compose " in f" {joined} " and joined.endswith("config --quiet"):
            return self.result(command)
        if " compose " in f" {joined} " and " port web 8080" in joined:
            return self.result(command, stdout="127.0.0.1:8090\n")
        if " volume inspect " in f" {joined} ":
            return self.result(command)
        if " image inspect " in f" {joined} ":
            if "Labels" in joined:
                return self.result(command, stdout=self.commit + "\n")
            reference = command[3]
            if reference.endswith(":prior-release"):
                name = "backend" if "backend" in reference else "web"
                value = self.preserved_ids[name]
            elif reference == release_tool.BACKEND_IMAGE:
                value = self.image_ids["backend"]
            elif reference == release_tool.WEB_IMAGE:
                value = self.image_ids["web"]
            else:
                value = "sha256:image"
            return self.result(command, stdout=f"{value}\n" if value else "")
        if " compose " in f" {joined} " and " ps -q " in joined:
            service = command[-1]
            return self.result(
                command,
                stdout=f"cid-{service}\n" if self.running_ids.get(service) else "",
            )
        if command[:2] == ["docker", "inspect"] and "--format" in command:
            service = str(command[-1]).removeprefix("cid-")
            value = self.running_ids.get(service)
            return self.result(command, stdout=f"{value}\n" if value else "")
        if command[:2] == ["docker", "tag"]:
            if command[-1].endswith(":prior-release"):
                name = "backend" if "backend" in command[-1] else "web"
                self.preserved_ids[name] = command[-2]
            return self.result(command)
        if " compose " in f" {joined} " and " run --rm --no-deps migrate " in joined:
            if "upgrade head" in joined:
                if self.fail_migration:
                    return self.result(
                        command,
                        1,
                        "",
                        "NEXUS_DB_MIGRATOR_PASSWORD=top-secret-value",
                    )
                self.migration = MIGRATION
                return self.result(command)
            if "alembic current" in joined:
                return self.result(command, stdout=f"{self.migration} (head)\n")
            if "downgrade" in joined:
                self.migration = command[-1]
            return self.result(command)
        if " compose " in f" {joined} " and "exec -T db sh -c" in joined:
            return self.result(command, stdout="1\n")
        if " compose " in f" {joined} " and "exec -T db pg_dump" in joined:
            handle = kwargs.get("stdout")
            if handle is not None:
                handle.write(b"PGDMP-test-archive")
            return self.result(command)
        if " compose " in f" {joined} " and "exec -T db pg_restore -l" in joined:
            if self.fail_restore:
                return self.result(command, 1, "", "invalid archive")
            return self.result(command)
        if " compose " in f" {joined} " and "exec -T worker" in joined:
            return self.result(
                command, code=self.worker_code, stdout=self.worker_output
            )
        if " compose " in f" {joined} " and "logs --no-color" in joined:
            return self.result(command, stdout=self.logs)
        if " compose " in f" {joined} " and "ps --format json" in joined:
            return self.result(command, stdout="")
        if " compose " in f" {joined} " and "psql " in joined:
            return self.result(command, stdout="42 MB\n")
        if " compose " in f" {joined} " and "build api web" in joined:
            return self.result(command)
        if " compose " in f" {joined} " and "up -d" in joined:
            return self.result(command)
        if command[:2] == ["docker", "stats"]:
            return self.result(command, stdout="")
        if command[0] == "curl":
            path = urlparse(command[-1]).path
            payload = {
                "/api/health": {"status": "ok"},
                "/api/ready": {"status": self.ready},
                "/api/storm/status": {
                    "state": self.storm_state,
                    "partial": self.partial,
                },
                "/api/storm/providers": {
                    "state": self.storm_state,
                    "requests_24h": 12,
                    "providers": self.storm_providers,
                },
                "/api/release": {
                    "version": "0.1.0",
                    "commit": self.commit,
                    "build_date": "2026-12-08T12:00:00Z",
                    "migration": self.migration,
                    "modules": ["ATLAS", "SKYLINE", "Airport Intelligence", "STORM"],
                    "required_env": ["NEXUS_DB_APP_PASSWORD"],
                    "recommended_env": [],
                    "known_limitations": [],
                    "source": "image",
                },
                "/api/earthquakes/source": {
                    "state": "fresh",
                    "last_success_at": "2026-12-08T12:00:00Z",
                },
                "/api/skyline/source": {
                    "enabled": True,
                    "state": "fresh",
                    "last_success_at": "2026-12-08T12:00:00Z",
                    "quota_used": 12,
                    "quota_limit": 350,
                },
                "/api/skyline/airports": {"items": [{"icao": "KDCA"}]},
            }.get(path)
            if payload is None:
                return self.result(command, 22, "", "HTTP 404")
            return self.result(command, stdout=json.dumps(payload))
        return self.result(command)


def make_tool(tmp_path: Path, **config_overrides):
    config = make_config(tmp_path, **config_overrides)
    runtime = FakeRuntime()
    config.env_file.touch()
    config.compose_file.write_text("name: nexus-intelligence\n", encoding="utf-8")
    return release_tool.Tool(config, runtime, runtime.stream), runtime


def test_config_uses_existing_operator_environment_names(monkeypatch, tmp_path):
    monkeypatch.setenv("NEXUS_REPO_ROOT", str(tmp_path))
    monkeypatch.setenv("ENV_FILE", ".env.production")
    monkeypatch.setenv("COMPOSE_PROJECT_NAME", "nexus-intelligence")
    config = release_tool.Config.from_env()
    assert config.root == tmp_path
    assert config.project == "nexus-intelligence"
    assert config.env_file == tmp_path / ".env.production"


def test_preflight_rejects_missing_environment(tmp_path):
    tool, _ = make_tool(tmp_path)
    tool.config.env_file.unlink()
    with pytest.raises(release_tool.ToolError, match="protected environment"):
        release_tool.preflight(tool)


def test_preflight_rejects_dirty_checkout(tmp_path):
    tool, runtime = make_tool(tmp_path)
    runtime.dirty = " M backend/app/api.py\n"
    with pytest.raises(release_tool.ToolError, match="clean checkout"):
        release_tool.preflight(tool)


def test_preflight_rejects_insufficient_disk(tmp_path):
    tool, _ = make_tool(tmp_path, min_free_mib=10**9)
    with pytest.raises(release_tool.ToolError, match="disk headroom"):
        release_tool.preflight(tool)


def test_preflight_accepts_an_allowed_upgrade_origin(tmp_path):
    tool, runtime = make_tool(tmp_path)
    runtime.migration = "0007_storm_saved_locations"
    release_tool.preflight(tool)


def test_preflight_rejects_an_unknown_upgrade_origin(tmp_path):
    tool, runtime = make_tool(tmp_path)
    runtime.migration = "9999_unknown"
    with pytest.raises(release_tool.ToolError, match="allowed upgrade origin"):
        release_tool.preflight(tool)


def test_preflight_accepts_the_reviewed_release_tag(tmp_path):
    tool, _ = make_tool(tmp_path)
    release_tool.preflight(tool, expect_tag="release-test")


def test_preflight_rejects_a_release_tag_at_another_commit(tmp_path):
    tool, runtime = make_tool(tmp_path)
    runtime.tags["release-test"] = "b" * 40
    with pytest.raises(release_tool.ToolError, match="points at"):
        release_tool.preflight(tool, expect_tag="release-test")


def test_preflight_rejects_a_missing_release_tag(tmp_path):
    tool, runtime = make_tool(tmp_path)
    runtime.tags = {}
    with pytest.raises(release_tool.ToolError, match="does not exist"):
        release_tool.preflight(tool, expect_tag="release-test")


def test_preflight_rejects_an_unexpected_commit(tmp_path):
    tool, _ = make_tool(tmp_path)
    with pytest.raises(release_tool.ToolError, match="does not match --expect-commit"):
        release_tool.preflight(tool, expect_commit="b" * 40)


def test_manifest_requires_a_known_verification_kind(tmp_path):
    payload = json.loads(MANIFEST.read_text(encoding="utf-8"))
    payload["verification"][0]["kind"] = "unknown-check"
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps(payload), encoding="utf-8")
    tool, _ = make_tool(tmp_path, manifest_path=manifest)
    with pytest.raises(release_tool.ToolError, match="unsupported kind"):
        release_tool.preflight(tool)


def test_verify_runs_only_the_modules_declared_in_the_manifest(tmp_path):
    payload = json.loads(MANIFEST.read_text(encoding="utf-8"))
    payload["verification"] = [
        entry for entry in payload["verification"] if entry["name"] == "atlas"
    ]
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps(payload), encoding="utf-8")
    tool, runtime = make_tool(tmp_path, manifest_path=manifest)
    result = release_tool.verify(tool, wait_seconds=0)
    joined = [" ".join(command) for command in runtime.commands]
    assert "atlas" in result["checks"] and "skyline" not in result["checks"]
    assert not any("/api/skyline/source" in command for command in joined)
    assert not any("/api/storm/providers" in command for command in joined)


def test_release_sequence_initial_subsequent_repeat_failure_recovery(tmp_path):
    tool, runtime = make_tool(tmp_path)
    first = release_tool.deploy(tool, yes=True, wait_seconds=0)
    assert first["status"] == "verified"
    assert first["commit"] == COMMIT

    time.sleep(1.05)
    subsequent_commit = "b" * 40
    runtime.commit = subsequent_commit
    runtime.tags["release-test"] = subsequent_commit
    second = release_tool.deploy(
        tool, yes=True, wait_seconds=0, expect_tag="release-test"
    )
    assert second["commit"] == subsequent_commit
    assert second["release_tag"] == "release-test"

    time.sleep(1.05)
    repeated = release_tool.deploy(tool, yes=True, wait_seconds=0)
    assert repeated["commit"] == subsequent_commit
    last_good = json.loads(
        (tool.config.backup_dir / "last-good.json").read_text(encoding="utf-8")
    )
    assert last_good["commit"] == subsequent_commit

    time.sleep(1.05)
    runtime.worker_code = 1
    with pytest.raises(release_tool.ToolError):
        release_tool.deploy(tool, yes=True, wait_seconds=0)
    assert release_tool._latest_metadata(tool) == last_good
    failed = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in tool.config.backup_dir.glob("deploy-*.json")
    ]
    assert any(record["status"] == "failed" for record in failed)

    runtime.worker_code = 0
    release_tool.rollback(
        tool,
        yes=True,
        downgrade_to=None,
        backup=None,
        confirm_destructive=False,
        wait_seconds=0,
    )
    assert any(":prior-release" in " ".join(c) for c in runtime.commands)


def test_deploy_requires_explicit_confirmation(tmp_path):
    tool, _ = make_tool(tmp_path)
    with pytest.raises(release_tool.ToolError, match="--yes"):
        release_tool.deploy(tool, yes=False)


def test_deploy_records_a_verified_release_and_preserves_prior_images(tmp_path):
    tool, runtime = make_tool(tmp_path)
    metadata = release_tool.deploy(tool, yes=True, wait_seconds=0)
    assert metadata["status"] == "verified"
    assert metadata["version"] == "0.1.0"
    assert metadata["commit"] == COMMIT
    assert list(tool.config.backup_dir.glob("deploy-*.json"))
    assert metadata["previous_images"]["backend"] == "sha256:image"
    tag_targets = [
        command[-1] for command in runtime.commands if command[:2] == ["docker", "tag"]
    ]
    assert "nexus-intelligence-backend:prior-release" in tag_targets
    assert "nexus-intelligence-web:prior-release" in tag_targets
    assert any("build api web" in " ".join(command) for command in runtime.commands)


def test_deploy_stops_on_failed_migration_and_sanitizes_error(tmp_path):
    tool, runtime = make_tool(tmp_path)
    runtime.fail_migration = True
    with pytest.raises(release_tool.ToolError) as error:
        release_tool.deploy(tool, yes=True, wait_seconds=0)
    assert "top-secret-value" not in str(error.value)
    assert not any(" up -d" in f" {' '.join(command)}" for command in runtime.commands)
    assert (tool.config.backup_dir / "latest-backup.json").is_file()


def test_failed_deployment_keeps_running_images_when_the_build_moved_the_tags(tmp_path):
    tool, runtime = make_tool(tmp_path)
    runtime.running_ids = {"api": "sha256:old-b", "web": "sha256:old-w"}
    runtime.image_ids = {"backend": "sha256:old-b", "web": "sha256:old-w"}
    runtime.preserved_ids = {"backend": "sha256:old-b", "web": "sha256:old-w"}
    runtime.fail_migration = True
    with pytest.raises(release_tool.ToolError, match="database migration"):
        release_tool.deploy(tool, yes=True, wait_seconds=0)
    builds = [
        command for command in runtime.commands if "build api web" in " ".join(command)
    ]
    assert builds, "the build must run before the failed migration"
    tags = [command for command in runtime.commands if command[:2] == ["docker", "tag"]]
    assert tags
    assert all(command[-2].startswith("sha256:old") for command in tags)
    record = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in tool.config.backup_dir.glob("deploy-*.json")
    ][-1]
    assert record["status"] == "failed"
    assert record["failed_stage"] == "database migration"
    assert record["previous_images"] == {
        "backend": "sha256:old-b",
        "web": "sha256:old-w",
    }
    assert record["recovery"]["actions"]["backend"] == "tagged the running image"
    log = (tool.config.backup_dir / record["log"]).read_text(encoding="utf-8")
    assert "top-secret-value" not in log
    assert "[redacted]" in log
    assert "==> STAGE: database migration" in log
    assert "FAILED during database migration" in log
    stages = {stage["name"]: stage for stage in record["stages"]}
    assert stages["database migration"]["status"] == "failed"
    assert stages["preflight"]["status"] == "passed"
    assert stages["image build"]["status"] == "passed"
    assert "duration_seconds" in stages["image build"]


def test_retry_never_moves_an_existing_recovery_tag(tmp_path):
    tool, runtime = make_tool(tmp_path)
    runtime.preserved_ids = {"backend": "sha256:good-b", "web": "sha256:good-w"}
    runtime.running_ids = {"api": "sha256:new-b", "web": "sha256:new-w"}
    runtime.image_ids = {"backend": "sha256:new-b", "web": "sha256:new-w"}
    runtime.fail_migration = True
    with pytest.raises(release_tool.ToolError, match="database migration"):
        release_tool.deploy(tool, yes=True, wait_seconds=0)
    assert not [
        command for command in runtime.commands if command[:2] == ["docker", "tag"]
    ]
    record = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in tool.config.backup_dir.glob("deploy-*.json")
    ][-1]
    assert record["previous_images"] == {
        "backend": "sha256:good-b",
        "web": "sha256:good-w",
    }
    assert record["recovery"]["actions"]["web"] == ("kept the existing recovery image")


def test_preflight_reports_replaced_image_tags_without_changing_anything(
    tmp_path, capsys
):
    tool, runtime = make_tool(tmp_path)
    runtime.running_ids = {"api": "sha256:old-b", "web": "sha256:old-w"}
    runtime.image_ids = {"backend": "sha256:new-b", "web": "sha256:new-w"}
    runtime.preserved_ids = {"backend": "sha256:old-b", "web": "sha256:old-w"}
    release_tool.preflight(tool)
    output = capsys.readouterr().out
    assert "PASS recovery images" in output
    assert "application image tags no longer match" in output
    assert not [
        command for command in runtime.commands if command[:2] == ["docker", "tag"]
    ]
    assert not any("up -d" in " ".join(command) for command in runtime.commands)


def test_stream_forwards_real_output_lines_to_the_sink(tmp_path):
    tool = release_tool.Tool(make_config(tmp_path))
    lines: list[str] = []
    tool.stream(
        [
            sys.executable,
            "-c",
            "import sys\n"
            "for index in range(3):\n"
            "    print('build line', index, flush=True)\n"
            "print('warning on stderr', file=sys.stderr, flush=True)\n",
        ],
        sink=lines.append,
        timeout=60,
    )
    assert lines == [
        "build line 0",
        "build line 1",
        "build line 2",
        "warning on stderr",
    ]


def test_stream_reports_a_real_failure_and_names_the_operation(tmp_path):
    tool = release_tool.Tool(make_config(tmp_path))
    with pytest.raises(release_tool.ToolError) as error:
        tool.stream(
            [sys.executable, "-c", "import sys; print('step 1'); sys.exit(9)"],
            sink=lambda line: None,
            timeout=60,
        )
    assert "command failed (9)" in str(error.value)


def test_deployment_log_redacts_a_streamed_secret(tmp_path):
    path = tmp_path / "deploy-test.log"
    log = release_tool.DeploymentLog(path)
    log.sink("NEXUS_DB_MIGRATOR_PASSWORD=very-secret")
    log.command(["docker", "compose", "--project-name", "x", "build", "api"])
    text = path.read_text(encoding="utf-8")
    assert "very-secret" not in text
    assert "[redacted]" in text
    assert "docker compose --project-name x build api" in text


def test_verify_rejects_unhealthy_readiness(tmp_path):
    tool, runtime = make_tool(tmp_path)
    runtime.ready = "unavailable"
    with pytest.raises(release_tool.ToolError, match="did not become ready"):
        release_tool.verify(tool, wait_seconds=0)


def test_verify_rejects_an_unhealthy_worker(tmp_path):
    tool, runtime = make_tool(tmp_path)
    runtime.worker_code = 1
    with pytest.raises(release_tool.ToolError, match="command failed"):
        release_tool.verify(tool, wait_seconds=0)


def test_verify_reports_failing_storm_provider_as_degraded_live_data(tmp_path):
    tool, runtime = make_tool(tmp_path)
    runtime.storm_providers = [{"provider": "nws", "state": "failing"}]
    result = release_tool.verify(tool, wait_seconds=0)
    assert result["checks"]["deployment"]["status"] == "verified"
    assert result["checks"]["live_data"]["status"] == "degraded"
    assert any("STORM providers failing" in warning for warning in result["warnings"])


def test_verify_treats_first_collection_as_pending_not_failure(tmp_path):
    tool, runtime = make_tool(tmp_path)
    runtime.storm_providers = [{"provider": "nws", "state": "never"}]
    result = release_tool.verify(tool, wait_seconds=0)
    assert result["checks"]["deployment"]["status"] == "verified"
    assert result["checks"]["live_data"]["status"] == "pending"
    assert any("awaiting first collection" in warning for warning in result["warnings"])


def test_application_rollback_uses_recorded_images_and_health_checks(tmp_path):
    tool, runtime = make_tool(tmp_path)
    tool.config.backup_dir.mkdir(parents=True)
    (tool.config.backup_dir / "deploy-test.json").write_text(
        json.dumps(
            {
                "status": "verified",
                "commit": COMMIT,
                "from_migration": MIGRATION,
                "target_migration": MIGRATION,
                "compose_sha256": release_tool._sha256(tool.config.compose_file),
                "images": {"backend": "sha256:old-b", "web": "sha256:old-w"},
                "previous_images": {"backend": "sha256:old-b", "web": "sha256:old-w"},
            }
        ),
        encoding="utf-8",
    )
    result = release_tool.rollback(
        tool,
        yes=True,
        downgrade_to=None,
        backup=None,
        confirm_destructive=False,
        wait_seconds=0,
    )
    assert result["checks"]["readiness"] == "ready"
    assert any("sha256:old-b" in " ".join(command) for command in runtime.commands)
    assert any("sha256:old-w" in " ".join(command) for command in runtime.commands)
    assert not any("/api/release" in " ".join(command) for command in runtime.commands)


def test_schema_rollback_requires_a_verified_backup_and_images(tmp_path):
    tool, runtime = make_tool(tmp_path)
    tool.config.backup_dir.mkdir(parents=True)
    (tool.config.backup_dir / "deploy-test.json").write_text(
        json.dumps(
            {
                "status": "verified",
                "commit": COMMIT,
                "from_migration": "0007_storm_saved_locations",
                "target_migration": "0007_storm_saved_locations",
                "compose_sha256": release_tool._sha256(tool.config.compose_file),
                "images": {"backend": "sha256:old-b", "web": "sha256:old-w"},
                "previous_images": {"backend": "sha256:old-b", "web": "sha256:old-w"},
            }
        ),
        encoding="utf-8",
    )
    runtime.migration = "0007_storm_saved_locations"
    archive = tmp_path / "before.pgdump"
    archive.write_bytes(b"verified-test-archive")
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_name(archive.name + ".sha256").write_text(
        f"{digest}  {archive.name}\n", encoding="ascii"
    )
    release_tool.rollback(
        tool,
        yes=True,
        downgrade_to="0007_storm_saved_locations",
        backup=archive,
        confirm_destructive=True,
        wait_seconds=0,
    )
    assert any(
        "alembic downgrade 0007_storm_saved_locations" in " ".join(command)
        for command in runtime.commands
    )


def test_rollback_requires_a_backup_for_schema_downgrade(tmp_path):
    tool, _ = make_tool(tmp_path)
    with pytest.raises(release_tool.ToolError, match="requires --backup"):
        release_tool.rollback(
            tool,
            yes=True,
            downgrade_to="0007_storm_foundation",
            backup=None,
            confirm_destructive=True,
        )


def test_rollback_rejects_a_backup_checksum_mismatch_before_stopping_services(tmp_path):
    tool, runtime = make_tool(tmp_path)
    tool.config.backup_dir.mkdir(parents=True)
    (tool.config.backup_dir / "last-good.json").write_text(
        json.dumps(
            {
                "status": "verified",
                "commit": COMMIT,
                "target_migration": "0007_storm_saved_locations",
                "compose_sha256": release_tool._sha256(tool.config.compose_file),
                "images": {"backend": "sha256:old-b", "web": "sha256:old-w"},
            }
        ),
        encoding="utf-8",
    )
    archive = tmp_path / "before.pgdump"
    archive.write_bytes(b"verified-test-archive")
    archive.with_name(archive.name + ".sha256").write_text(
        f"{'0' * 64}  {archive.name}\n", encoding="ascii"
    )
    with pytest.raises(release_tool.ToolError, match="checksum does not match"):
        release_tool.rollback(
            tool,
            yes=True,
            downgrade_to="0007_storm_saved_locations",
            backup=archive,
            confirm_destructive=True,
            wait_seconds=0,
        )
    assert not any(
        " stop api worker" in " ".join(command) for command in runtime.commands
    )


def test_rollback_rejects_a_missing_backup_archive(tmp_path):
    tool, _ = make_tool(tmp_path)
    with pytest.raises(release_tool.ToolError, match="backup archive is missing"):
        release_tool.rollback(
            tool,
            yes=True,
            downgrade_to="0007_storm_foundation",
            backup=tmp_path / "missing.pgdump",
            confirm_destructive=True,
        )


def test_diagnostics_sanitizes_secrets_and_writes_both_reports(tmp_path):
    tool, runtime = make_tool(tmp_path)
    runtime.logs = (
        "ERROR failed NEXUS_DB_APP_PASSWORD=very-secret\nAuthorization: Bearer abc123\n"
    )
    runtime.worker_output = "token=worker-secret\n"
    data = release_tool.collect_diagnostics(tool)
    text = release_tool.format_diagnostics(data)
    serialized = json.dumps(data)
    for secret in ("very-secret", "abc123", "worker-secret"):
        assert secret not in text
        assert secret not in serialized
    text_path, json_path = release_tool.write_diagnostics(
        data, output_dir=tmp_path / "reports"
    )
    assert "very-secret" not in text_path.read_text(encoding="utf-8")
    assert "very-secret" not in json_path.read_text(encoding="utf-8")


def test_lock_prevents_concurrent_deploy_processes(tmp_path):
    tool, _ = make_tool(tmp_path, lock_timeout_seconds=0)
    with release_tool.deployment_lock(tool):
        with pytest.raises(release_tool.ToolError, match="another deployment"):
            with release_tool.deployment_lock(tool):
                pass
    assert not (tool.config.backup_dir / release_tool.DEPLOY_LOCK_NAME).exists()


def test_failed_backup_validation_leaves_no_valid_looking_archive(tmp_path):
    tool, runtime = make_tool(tmp_path)
    runtime.fail_restore = True
    with pytest.raises(release_tool.ToolError, match="command failed"):
        release_tool.create_backup(tool)
    assert not list(tool.config.backup_dir.glob("*.pgdump"))
    assert not list(tool.config.backup_dir.glob("*.sha256"))
    assert not list(tool.config.backup_dir.glob("backup-*.json"))


def test_retention_is_dry_run_until_apply(tmp_path):
    tool, _ = make_tool(tmp_path)
    tool.config.backup_dir.mkdir(parents=True)
    for index in range(4):
        name = f"nexus-{index}.pgdump"
        dump = tool.config.backup_dir / name
        dump.write_bytes(b"dump")
        (tool.config.backup_dir / f"{name}.sha256").write_text("checksum\n")
        (tool.config.backup_dir / f"backup-{index}.json").write_text(
            json.dumps({"dump": name}), encoding="utf-8"
        )
    dry = release_tool.prune_backups(tool, keep=2, apply=False)
    assert dry["dry_run"] is True
    assert len(dry["planned"]) == 2
    assert len(list(tool.config.backup_dir.glob("*.pgdump"))) == 4
    applied = release_tool.prune_backups(tool, keep=2, apply=True)
    assert len(applied["removed"]) == 2
    assert len(list(tool.config.backup_dir.glob("*.pgdump"))) == 2


def test_retention_refuses_fewer_than_two_backups(tmp_path):
    tool, _ = make_tool(tmp_path)
    with pytest.raises(release_tool.ToolError, match="at least two"):
        release_tool.prune_backups(tool, keep=1)


def test_retention_never_prunes_the_latest_or_last_good_backup(tmp_path):
    tool, _ = make_tool(tmp_path)
    tool.config.backup_dir.mkdir(parents=True)
    for index in range(4):
        name = f"nexus-{index}.pgdump"
        (tool.config.backup_dir / name).write_bytes(b"dump")
        (tool.config.backup_dir / f"{name}.sha256").write_text("checksum\n")
        (tool.config.backup_dir / f"backup-{index}.json").write_text(
            json.dumps({"dump": name}), encoding="utf-8"
        )
    (tool.config.backup_dir / "last-good.json").write_text(
        json.dumps({"dump": "nexus-0.pgdump"}), encoding="utf-8"
    )
    with pytest.raises(release_tool.ToolError, match="last-good or latest"):
        release_tool.prune_backups(tool, keep=2, apply=True)
    assert (tool.config.backup_dir / "nexus-0.pgdump").is_file()


def test_failed_deploy_does_not_replace_the_last_known_good_release(tmp_path):
    tool, runtime = make_tool(tmp_path)
    tool.config.backup_dir.mkdir(parents=True)
    last_good = {
        "status": "verified",
        "commit": "b" * 40,
        "from_migration": MIGRATION,
        "target_migration": MIGRATION,
        "images": {"backend": "sha256:good-b", "web": "sha256:good-w"},
    }
    (tool.config.backup_dir / "last-good.json").write_text(
        json.dumps(last_good), encoding="utf-8"
    )
    runtime.fail_migration = True
    with pytest.raises(release_tool.ToolError):
        release_tool.deploy(tool, yes=True, wait_seconds=0)
    assert release_tool._latest_metadata(tool) == last_good
    failed = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in tool.config.backup_dir.glob("deploy-*.json")
    ]
    assert failed and failed[-1]["status"] == "failed"


def test_rollback_refuses_schema_mismatch_before_stopping_services(tmp_path):
    tool, runtime = make_tool(tmp_path)
    tool.config.backup_dir.mkdir(parents=True)
    (tool.config.backup_dir / "last-good.json").write_text(
        json.dumps(
            {
                "status": "verified",
                "commit": COMMIT,
                "from_migration": "0007_storm_saved_locations",
                "target_migration": MIGRATION,
                "compose_sha256": release_tool._sha256(tool.config.compose_file),
                "images": {"backend": "sha256:old-b", "web": "sha256:old-w"},
            }
        ),
        encoding="utf-8",
    )
    runtime.migration = "0009_newer_schema"
    with pytest.raises(release_tool.ToolError, match="not compatible"):
        release_tool.rollback(
            tool,
            yes=True,
            downgrade_to=None,
            backup=None,
            confirm_destructive=False,
            wait_seconds=0,
        )
    assert not any(
        " stop api worker" in " ".join(command) for command in runtime.commands
    )


def test_rollback_requires_explicit_authorization_for_a_changed_compose_file(tmp_path):
    tool, runtime = make_tool(tmp_path)
    tool.config.backup_dir.mkdir(parents=True)
    (tool.config.backup_dir / "last-good.json").write_text(
        json.dumps(
            {
                "status": "verified",
                "commit": COMMIT,
                "from_migration": MIGRATION,
                "target_migration": MIGRATION,
                "compose_sha256": "0" * 64,
                "images": {"backend": "sha256:old-b", "web": "sha256:old-w"},
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(release_tool.ToolError, match="--allow-compose-change"):
        release_tool.rollback(
            tool,
            yes=True,
            downgrade_to=None,
            backup=None,
            confirm_destructive=False,
            wait_seconds=0,
        )
    release_tool.rollback(
        tool,
        yes=True,
        downgrade_to=None,
        backup=None,
        confirm_destructive=False,
        allow_compose_change=True,
        wait_seconds=0,
    )


def test_rollback_fails_closed_without_a_compose_compatibility_hash(tmp_path):
    tool, _ = make_tool(tmp_path)
    tool.config.backup_dir.mkdir(parents=True)
    (tool.config.backup_dir / "last-good.json").write_text(
        json.dumps(
            {
                "status": "verified",
                "commit": COMMIT,
                "target_migration": MIGRATION,
                "images": {"backend": "sha256:old-b", "web": "sha256:old-w"},
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(release_tool.ToolError, match="compose compatibility hash"):
        release_tool.rollback(
            tool,
            yes=True,
            downgrade_to=None,
            backup=None,
            confirm_destructive=False,
            wait_seconds=0,
        )


def test_rollback_stops_services_and_never_starts_migrate_service(tmp_path):
    tool, runtime = make_tool(tmp_path)
    tool.config.backup_dir.mkdir(parents=True)
    (tool.config.backup_dir / "last-good.json").write_text(
        json.dumps(
            {
                "status": "verified",
                "commit": COMMIT,
                "from_migration": MIGRATION,
                "target_migration": MIGRATION,
                "compose_sha256": release_tool._sha256(tool.config.compose_file),
                "images": {"backend": "sha256:old-b", "web": "sha256:old-w"},
            }
        ),
        encoding="utf-8",
    )
    release_tool.rollback(
        tool,
        yes=True,
        downgrade_to=None,
        backup=None,
        confirm_destructive=False,
        wait_seconds=0,
    )
    joined = [" ".join(command) for command in runtime.commands]
    stop_index = next(
        index for index, command in enumerate(joined) if " stop api worker" in command
    )
    tag_index = next(
        index for index, command in enumerate(joined) if " tag " in command
    )
    assert stop_index < tag_index
    up = next(command for command in joined if " up -d" in command)
    assert "--no-deps" in up and "api worker web" in up
    assert "migrate" not in up


def test_sanitize_redacts_environment_url_and_bearer_values():
    value = release_tool.sanitize(
        "NEXUS_DB_APP_PASSWORD=secret\n"
        "password: another\n"
        "Authorization: Bearer token-value\n"
        '{"token": "json-secret"}\n'
        "https://user:pass@example.test/path"
    )
    for secret in ("secret", "another", "token-value", "json-secret", "user:pass"):
        assert secret not in value


READ_STDIN = (
    "import hashlib, sys\n"
    "data = sys.stdin.buffer.read()\n"
    "print(len(data))\n"
    "print(hashlib.sha256(data).hexdigest())\n"
)


def real_stdin_runner(runtime):
    """Stream the archive into a real subprocess, as pg_restore reads it."""

    def runner(command, **kwargs):
        if "pg_restore -l" in " ".join(command):
            handle = kwargs.get("stdin")
            assert handle is not None, "archive validation must stream through stdin"
            return subprocess.run(
                [sys.executable, "-c", READ_STDIN],
                stdin=handle,
                text=kwargs.get("text", True),
                capture_output=True,
                timeout=kwargs.get("timeout", 30),
            )
        return runtime(command, **kwargs)

    return runner


def test_run_streams_a_binary_file_into_a_real_subprocess(tmp_path):
    tool = release_tool.Tool(make_config(tmp_path))
    payload = bytes(range(256)) * 4096
    archive = tmp_path / "archive.pgdump"
    archive.write_bytes(payload)
    with archive.open("rb") as handle:
        result = tool.run(
            [sys.executable, "-c", READ_STDIN],
            stdin=handle,
            text=False,
            timeout=60,
        )
    lines = result.stdout.decode("utf-8").split()
    assert lines == [str(len(payload)), hashlib.sha256(payload).hexdigest()]


def test_run_forwards_text_input_through_real_stdin(tmp_path):
    tool = release_tool.Tool(make_config(tmp_path))
    result = tool.run(
        [sys.executable, "-c", "import sys; print(sys.stdin.read().strip().upper())"],
        input="streamed",
    )
    assert result.stdout.strip() == "STREAMED"


def test_run_reports_a_real_subprocess_failure_and_sanitizes_stderr(tmp_path):
    tool = release_tool.Tool(make_config(tmp_path))
    secret = "top-secret-value"
    script = (
        "import os, sys; "
        "sys.stderr.write('NEXUS_DB_APP_PASSWORD=' + os.environ['TEST_SECRET'] + '\\n'); "
        "sys.exit(7)"
    )
    with pytest.raises(release_tool.ToolError) as error:
        tool.run(
            [sys.executable, "-c", script],
            env={**os.environ, "TEST_SECRET": secret},
        )
    message = str(error.value)
    assert "command failed (7)" in message
    assert secret not in message
    assert "[redacted]" in message


def test_run_reports_a_real_subprocess_timeout(tmp_path):
    tool = release_tool.Tool(make_config(tmp_path))
    with pytest.raises(release_tool.ToolError, match="command timed out"):
        tool.run([sys.executable, "-c", "import time; time.sleep(30)"], timeout=1)


def test_create_backup_streams_the_archive_into_a_real_subprocess(tmp_path):
    tool, runtime = make_tool(tmp_path)
    tool.runner = real_stdin_runner(runtime)
    metadata = release_tool.create_backup(tool)
    assert metadata["status"] == "verified"
    archive = tool.config.backup_dir / metadata["dump"]
    assert archive.read_bytes() == b"PGDMP-test-archive"
    assert metadata["bytes"] == len(b"PGDMP-test-archive")
    assert archive.with_name(archive.name + ".sha256").is_file()


def test_verify_backup_streams_the_archive_into_a_real_subprocess(tmp_path):
    tool, runtime = make_tool(tmp_path)
    tool.runner = real_stdin_runner(runtime)
    tool.config.backup_dir.mkdir(parents=True)
    archive = tool.config.backup_dir / "nexus-test.pgdump"
    archive.write_bytes(b"PGDMP-verified-archive" * 64)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    archive.with_name(archive.name + ".sha256").write_text(
        f"{digest}  {archive.name}\n", encoding="ascii"
    )
    release_tool._verify_backup(tool, archive)
