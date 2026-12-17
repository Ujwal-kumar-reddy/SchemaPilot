import json
import logging

import httpx
import pytest
from pydantic import ValidationError

from app import health
from app.database import SchemaNotReady
from app.main import create_app
from app.settings import Settings


def production(**changes):
    return Settings(**({
        "app_environment": "production",
        "auth_origins": "https://schema.example.com",
        "postgres_password": "fictional-password-fixture-1234",
        "postgres_sslmode": "verify-full",
        "postgres_sslrootcert": "system",
        "sandbox_provision_dsn": "",
        "sandbox_execution_dsn": "",
    } | changes))


@pytest.mark.parametrize("unsafe", [
    {"auth_cookie_secure": False},
    {"auth_origins": "https://localhost"},
    {"auth_origins": "https://*.example.com"},
    {"postgres_password": "schemapilot_local"},
    {"postgres_password": "replace-with-a-strong-password"},
    {"postgres_sslmode": "require"},
    {"groq_model": "fictional-model"},
    {"sandbox_execution_dsn": "postgresql://fixture"},
])
def test_production_rejects_unsafe_or_partial_configuration(unsafe):
    with pytest.raises(ValidationError):
        production(**unsafe)


@pytest.mark.anyio
async def test_production_host_validation_docs_and_sanitized_errors(caplog, monkeypatch):
    app = create_app(production())
    secret = "private-fixture-do-not-log"

    @app.get("/diagnostic-fixture/{identifier}")
    async def broken(identifier: str):
        raise ValueError(identifier)

    def wrong_migration(engine, expected):
        assert expected == {"0007_reports_workspace"}
        raise SchemaNotReady(secret)

    monkeypatch.setattr(health, "check_migration_heads", wrong_migration)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="https://schema.example.com") as client:
            with caplog.at_level(logging.INFO, logger="uvicorn.error"):
                assert (await client.get("/api/docs")).status_code == 404
                assert (await client.get("/api/openapi.json")).status_code == 404
                assert (await client.get("/api/v1/health/live", headers={"Host": "outside.example.com"})).status_code == 400
                assert (await client.get("/api/v1/health/live", headers={"Host": "localhost:8000"})).status_code == 200
                not_ready = await client.get("/api/v1/health/ready")
                assert not_ready.status_code == 503 and secret not in not_ready.text
                failed = await client.get("/diagnostic-fixture/" + secret, params={"code": secret},
                                          headers={"Cookie": "test=" + secret, "X-Request-ID": secret})
                assert failed.status_code == 500 and failed.json()["detail"]["code"] == "internal_error"
                assert failed.headers["X-Request-ID"] != secret
                assert failed.headers["Cache-Control"] == "no-store"
    assert secret not in caplog.text
    events = [json.loads(record.message) for record in caplog.records if record.message.startswith('{"event":"http_request"')]
    assert any(event["route"] == "/diagnostic-fixture/{identifier}" and event["error_type"] == "ValueError" for event in events)


def test_database_tls_settings_are_available_for_alembic_and_runtime():
    settings = production()
    assert settings.database_url.query == {"sslmode": "verify-full", "sslrootcert": "system"}
