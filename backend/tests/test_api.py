from unittest.mock import Mock

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import SQLAlchemyError

from app import api

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client(monkeypatch):
    monkeypatch.setenv("NEXUS_DB_PASSWORD", "test-only-valid-password-value")
    engine = Mock()
    monkeypatch.setattr(api, "make_engine", lambda _: engine)
    app = api.create_app()
    async with app.router.lifespan_context(app):
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            yield client
    engine.dispose.assert_called_once_with()


async def test_liveness_does_not_query_database(client, monkeypatch):
    check = Mock(side_effect=AssertionError("liveness checked the database"))
    monkeypatch.setattr(api, "database_ready", check)
    response = await client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["Cache-Control"] == "no-store"
    check.assert_not_called()


async def test_readiness_matches_the_database_check(client, monkeypatch):
    monkeypatch.setattr(api, "database_ready", lambda _: True)
    response = await client.get("/api/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}
    assert response.headers["Cache-Control"] == "no-store"


async def test_readiness_is_unavailable_for_a_schema_mismatch(client, monkeypatch):
    monkeypatch.setattr(api, "database_ready", lambda _: False)
    response = await client.get("/api/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}


async def test_release_exposes_non_sensitive_manifest(client):
    response = await client.get("/api/release")
    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    payload = response.json()
    assert payload["version"] == "0.1.0"
    assert payload["migration"] == "0008_storm_alert_intelligence"
    assert "ATLAS" in payload["modules"]
    assert "0007_storm_saved_locations" in payload["upgrade_from"]
    assert "NEXUS_DB_APP_PASSWORD" in payload["required_env"]
    assert payload["known_limitations"]


async def test_readiness_redacts_database_errors(client, monkeypatch, caplog):
    monkeypatch.setattr(
        api, "database_ready", Mock(side_effect=SQLAlchemyError("private detail"))
    )
    response = await client.get("/api/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}
    assert "private detail" not in caplog.text
