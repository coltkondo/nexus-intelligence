import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check_production_env.py"
PASSWORDS = {
    "NEXUS_DB_ADMIN_PASSWORD": "a" * 32,
    "NEXUS_DB_MIGRATOR_PASSWORD": "b" * 32,
    "NEXUS_DB_APP_PASSWORD": "c" * 32,
}
FLAGS = {
    "NEXUS_USGS_ENABLED": "true",
    "NEXUS_SKYLINE_ENABLED": "true",
    "NEXUS_AVIATION_WEATHER_ENABLED": "true",
    "NEXUS_STORM_ENABLED": "true",
    "NEXUS_STORM_NWS_ENABLED": "true",
    "NEXUS_STORM_OPEN_METEO_ENABLED": "true",
    "NEXUS_STORM_RASTER_ENABLED": "true",
    "NEXUS_STORM_ATMOSPHERE_ENABLED": "true",
    "NEXUS_AIRPORTS": "KDCA,KIAD",
    "NEXUS_STORM_STATIONS": "KDCA,KIAD",
    "NEXUS_STORM_ALERT_AREAS": "DC,MD",
}


def run_env(tmp_path: Path, values: dict[str, str], *extra: str):
    path = tmp_path / ".env.production"
    path.write_text(
        "\n".join(f"{key}={value}" for key, value in values.items()) + "\n",
        newline="\n",
    )
    return subprocess.run(
        [sys.executable, str(SCRIPT), str(path), *extra],
        text=True,
        capture_output=True,
        check=False,
    )


def test_activation_preflight_requires_explicit_enabled_collectors(tmp_path):
    result = run_env(tmp_path, PASSWORDS, "--require-activation")
    assert result.returncode == 1
    assert "missing" in result.stdout
    assert "NEXUS_SKYLINE_ENABLED" in result.stdout
    assert "a" * 32 not in result.stdout


def test_activation_preflight_accepts_a_complete_environment(tmp_path):
    result = run_env(tmp_path, {**PASSWORDS, **FLAGS}, "--require-activation")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "explicitly enabled" in result.stdout
    assert "a" * 32 not in result.stdout


def test_activation_preflight_accepts_a_keyless_skyline(tmp_path):
    values = {**PASSWORDS, **FLAGS, "NEXUS_SKYLINE_API_KEY": ""}
    result = run_env(tmp_path, values, "--require-activation")
    assert result.returncode == 0, result.stdout + result.stderr


def test_activation_preflight_rejects_a_disabled_collector(tmp_path):
    values = {**PASSWORDS, **FLAGS, "NEXUS_SKYLINE_ENABLED": "false"}
    result = run_env(tmp_path, values, "--require-activation")
    assert result.returncode == 1
    assert "disabled" in result.stdout
    assert "NEXUS_SKYLINE_ENABLED" in result.stdout


def test_activation_preflight_rejects_crlf_and_does_not_echo_values(tmp_path):
    path = tmp_path / ".env.production"
    path.write_bytes(
        (
            "\r\n".join(
                f"{key}={value}" for key, value in {**PASSWORDS, **FLAGS}.items()
            )
            + "\r\n"
        ).encode()
    )
    result = subprocess.run(
        [sys.executable, str(SCRIPT), str(path), "--require-activation"],
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 2
    assert "CRLF" in result.stdout
    assert "a" * 32 not in result.stdout
