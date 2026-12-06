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
