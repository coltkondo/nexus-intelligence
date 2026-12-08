import pytest
from pydantic import ValidationError

from app.config import Settings


def test_database_password_is_required(monkeypatch):
    monkeypatch.delenv("NEXUS_DB_PASSWORD", raising=False)
    with pytest.raises(ValidationError, match="db_password"):
        Settings()


def test_password_punctuation_is_preserved_and_redacted(monkeypatch):
    password = "test-only-punctuation-@:/?&%#"
    monkeypatch.setenv("NEXUS_DB_PASSWORD", password)
    settings = Settings()
    assert settings.database_url.password == password
    assert password not in repr(settings)
    assert password not in str(settings.database_url)


def test_scheduler_interval_is_validated(monkeypatch):
    monkeypatch.setenv("NEXUS_DB_PASSWORD", "test-only-valid-password-value")
    monkeypatch.setenv("NEXUS_WORKER_INTERVAL_SECONDS", "0")
    with pytest.raises(ValidationError, match="worker_interval_seconds"):
        Settings()


def test_empty_skyline_regions_use_defaults(monkeypatch):
    monkeypatch.setenv("NEXUS_DB_PASSWORD", "test-only-valid-password-value")
    monkeypatch.setenv("NEXUS_SKYLINE_REGIONS", "")
    settings = Settings()
    assert [region.slug for region in settings.skyline_regions] == [
        "washington-dc",
        "atlanta",
    ]


def test_skyline_regions_accept_json(monkeypatch):
    monkeypatch.setenv("NEXUS_DB_PASSWORD", "test-only-valid-password-value")
    monkeypatch.setenv(
        "NEXUS_SKYLINE_REGIONS",
        '[{"slug":"test-area","name":"Test area","latitude":1,"longitude":2,"radius_nm":10}]',
    )
    settings = Settings()
    assert [region.slug for region in settings.skyline_regions] == ["test-area"]


def test_airports_accept_json_and_comma_lists(monkeypatch):
    monkeypatch.setenv("NEXUS_DB_PASSWORD", "test-only-valid-password-value")
    monkeypatch.setenv("NEXUS_AIRPORTS", '["KDCA","KIAD"]')
    assert Settings().airports == ["KDCA", "KIAD"]
    monkeypatch.setenv("NEXUS_AIRPORTS", "KDCA,KIAD")
    assert Settings().airports == ["KDCA", "KIAD"]
