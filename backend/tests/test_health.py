import logging

import httpx
import pytest
from sqlalchemy.exc import OperationalError

from app import health
from app.main import create_app
from app.settings import Settings


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client(anyio_backend):
    app = create_app()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as test_client:
            yield test_client, app


@pytest.mark.anyio
async def test_liveness_does_not_check_database(client, monkeypatch):
    http, _ = client

    def unexpected_probe(engine):
        pytest.fail("Liveness must not check PostgreSQL")

    monkeypatch.setattr(health, "probe_database", unexpected_probe)
    response = await http.get("/api/v1/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["Cache-Control"] == "no-store"


@pytest.mark.anyio
async def test_readiness_uses_application_engine(client, monkeypatch):
    http, app = client
    checked = []
    monkeypatch.setattr(health, "probe_database", checked.append)

    response = await http.get("/api/v1/health/ready")

    assert checked == [app.state.engine]
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "ok"}
    assert response.headers["Cache-Control"] == "no-store"


@pytest.mark.anyio
async def test_readiness_redacts_connection_failure(client, monkeypatch, caplog):
    http, _ = client

    def unavailable(engine):
        raise OperationalError(None, None, Exception("private connection details"))

    monkeypatch.setattr(health, "probe_database", unavailable)
    with caplog.at_level(logging.WARNING, logger="app.health"):
        response = await http.get("/api/v1/health/ready")

    assert response.status_code == 503
    assert response.json() == {"status": "unavailable", "database": "unavailable"}
    assert response.headers["Cache-Control"] == "no-store"
    assert "database_readiness_failed" in caplog.text
    assert "private connection details" not in response.text + caplog.text


@pytest.mark.anyio
async def test_openapi_documents_both_readiness_outcomes(client):
    http, _ = client
    response = await http.get("/api/openapi.json")
    readiness = response.json()["paths"]["/api/v1/health/ready"]
    assert {"200", "503"} <= readiness["get"]["responses"].keys()


def test_database_url_preserves_password_characters():
    settings = Settings(postgres_password="local:p@ss/with#symbols")
    assert settings.database_url.password == "local:p@ss/with#symbols"
    assert "symbols" not in str(settings.database_url)
