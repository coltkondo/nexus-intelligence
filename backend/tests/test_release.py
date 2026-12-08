import json
import re
from pathlib import Path

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory

from app.release import load_release_info

BACKEND = Path(__file__).resolve().parents[1]
MANIFEST = BACKEND / "app" / "release_manifest.json"
COMPOSE = BACKEND.parent / "compose.yaml"


@pytest.fixture(autouse=True)
def clear_release_cache():
    load_release_info.cache_clear()
    yield
    load_release_info.cache_clear()


def test_manifest_matches_alembic_head():
    payload = json.loads(MANIFEST.read_text(encoding="utf-8"))
    script = ScriptDirectory.from_config(Config(str(BACKEND / "alembic.ini")))
    assert payload["migration"] == script.get_current_head()
    assert payload["upgrade_from"]
    assert payload["migration"] not in payload["upgrade_from"]
    assert re.fullmatch(r"\d+\.\d+\.\d+", payload["version"])


def test_manifest_declares_a_check_for_each_verifiable_module():
    payload = json.loads(MANIFEST.read_text(encoding="utf-8"))
    verification = payload["verification"]
    names = {entry["name"] for entry in verification}
    assert {"atlas", "skyline", "airports", "storm"} <= names
    for entry in verification:
        assert entry["kind"] in {
            "source_state",
            "collection_present",
            "provider_states",
        }
        assert entry["path"].startswith("/api/")


def test_manifest_environment_names_are_forwarded_by_compose():
    payload = json.loads(MANIFEST.read_text(encoding="utf-8"))
    compose = COMPOSE.read_text(encoding="utf-8")
    for name in payload["required_env"]:
        assert name in compose
    for name in payload["recommended_env"]:
        assert name in compose


def test_build_metadata_marks_an_image_build(monkeypatch):
    monkeypatch.setenv("NEXUS_GIT_COMMIT", "A" * 40)
    monkeypatch.setenv("NEXUS_BUILD_DATE", "2026-12-08T12:34:56+00:00")
    info = load_release_info()
    assert info.commit == "a" * 40
    assert info.build_date == "2026-12-08T12:34:56Z"
    assert info.source == "image"


def test_invalid_build_metadata_stays_a_development_source(monkeypatch):
    monkeypatch.setenv("NEXUS_GIT_COMMIT", "not-a-commit")
    monkeypatch.setenv("NEXUS_BUILD_DATE", "not-a-date")
    info = load_release_info()
    assert info.commit is None
    assert info.build_date is None
    assert info.source == "development"
