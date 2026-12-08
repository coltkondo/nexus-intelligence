import hashlib
import importlib.util
import json
import subprocess
import sys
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
        self.dirty = ""
        self.ready = "ready"
        self.storm_state = "ok"
        self.partial = False
        self.storm_providers = [
            {"provider": "nws", "state": "fresh"},
            {"provider": "open_meteo", "state": "fresh"},
        ]
        self.fail_migration = False
        self.worker_code = 0
        self.logs = ""
        self.worker_output = "worker ok\n"
        self.migration = MIGRATION
        self.commands: list[list[str]] = []

    @staticmethod
    def result(command, code=0, stdout="", stderr=""):
        return subprocess.CompletedProcess(command, code, stdout, stderr)

    def __call__(self, command, **kwargs):
        self.commands.append(command)
        joined = " ".join(command)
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
            return self.result(command, stdout="sha256:image\n")
        if command[:2] == ["docker", "tag"]:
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
                return self.result(command)
            if "alembic current" in joined:
                return self.result(command, stdout=f"{self.migration} (head)\n")
            return self.result(command)
        if " compose " in f" {joined} " and "exec -T db sh -c" in joined:
            return self.result(command, stdout="1\n")
        if " compose " in f" {joined} " and "exec -T db pg_dump" in joined:
            handle = kwargs.get("stdout")
            if handle is not None:
                handle.write(b"PGDMP-test-archive")
            return self.result(command)
        if " compose " in f" {joined} " and "exec -T db pg_restore -l" in joined:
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
    return release_tool.Tool(config, runtime), runtime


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
    assert any(
        " tag " in " ".join(command) and ":prior-release" in " ".join(command)
        for command in runtime.commands
    )
    assert any("build api web" in " ".join(command) for command in runtime.commands)


def test_deploy_stops_on_failed_migration_and_sanitizes_error(tmp_path):
    tool, runtime = make_tool(tmp_path)
    runtime.fail_migration = True
    with pytest.raises(release_tool.ToolError) as error:
        release_tool.deploy(tool, yes=True, wait_seconds=0)
    assert "top-secret-value" not in str(error.value)
    assert not any(" up -d" in f" {' '.join(command)}" for command in runtime.commands)
    assert (tool.config.backup_dir / "latest-backup.json").is_file()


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


def test_verify_rejects_failing_storm_provider(tmp_path):
    tool, runtime = make_tool(tmp_path)
    runtime.storm_providers = [{"provider": "nws", "state": "failing"}]
    with pytest.raises(release_tool.ToolError, match="STORM providers failing"):
        release_tool.verify(tool, wait_seconds=0)


def test_application_rollback_uses_recorded_images_and_health_checks(tmp_path):
    tool, runtime = make_tool(tmp_path)
    tool.config.backup_dir.mkdir(parents=True)
    (tool.config.backup_dir / "deploy-test.json").write_text(
        json.dumps(
            {"previous_images": {"backend": "sha256:old-b", "web": "sha256:old-w"}}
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
            {"previous_images": {"backend": "sha256:old-b", "web": "sha256:old-w"}}
        ),
        encoding="utf-8",
    )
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
