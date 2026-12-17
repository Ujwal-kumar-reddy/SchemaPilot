import httpx
import pytest
from pydantic import ValidationError

from app import main
from app.settings import Settings


@pytest.fixture
def render_env(monkeypatch):
    for key, value in {
        "APP_ENVIRONMENT": "production",
        "RENDER_DEPLOYMENT": "true",
        "RENDER_EXTERNAL_URL": "https://schemapilot-example.onrender.com",
        "AUTH_COOKIE_SECURE": "true",
        "DATABASE_URL": "postgresql://demo:secure-fixture%40password@dpg-fixture-a/renderdb",
        "POSTGRES_SSLMODE": "require",
        "POSTGRES_SSLROOTCERT": "",
        "MIGRATION_DATABASE_URL": "",
        "SANDBOX_PROVISION_DSN": "",
        "SANDBOX_EXECUTION_DSN": "",
    }.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("AUTH_ORIGINS", raising=False)


def test_render_private_database_and_external_service_defaults(render_env, monkeypatch):
    settings = Settings()
    assert settings.database_url.drivername == "postgresql+psycopg"
    assert settings.database_url.query == {"sslmode": "require"}
    assert settings.database_url.password == "secure-fixture@password"
    assert "secure-fixture" not in str(settings.database_url)
    assert settings.allowed_auth_origins == {"https://schemapilot-example.onrender.com"}
    monkeypatch.setenv("AUTH_ORIGINS", "https://schema.example.com")
    settings = Settings()
    assert settings.allowed_auth_origins == {"https://schema.example.com"}
    assert "schemapilot-example.onrender.com" in settings.trusted_hosts


@pytest.mark.parametrize(("env", "value"), [
    ("DATABASE_URL", "postgresql://demo:secure-fixture-password@db.example.com/renderdb"),
    ("DATABASE_URL", "postgresql://demo:secure-fixture-password@dpg-fixture-a/renderdb?sslmode=disable"),
    ("MIGRATION_DATABASE_URL", "postgresql://demo:secure-fixture-password@dpg-fixture-a/otherdb"),
    ("APP_ENVIRONMENT", "development"),
])
def test_render_rejects_unsafe_targets(render_env, monkeypatch, env, value):
    monkeypatch.setenv(env, value)
    with pytest.raises(ValidationError) as error:
        Settings()
    assert "secure-fixture-password" not in str(error.value)


@pytest.mark.anyio
async def test_render_serves_frontend_and_blocks_sandbox(render_env, monkeypatch, tmp_path):
    (tmp_path / "index.html").write_text("<!doctype html><title>SchemaPilot</title>", encoding="utf-8")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "index-local.js").write_text("export {};", encoding="utf-8")
    monkeypatch.setenv("FRONTEND_DIST", str(tmp_path))
    monkeypatch.setenv("SANDBOX_PROVISION_DSN", "fixture-provision")
    monkeypatch.setenv("SANDBOX_EXECUTION_DSN", "fixture-execution")
    monkeypatch.setattr(main, "sandbox_configuration", lambda settings: pytest.fail("Public sandbox was configured"))
    app = main.create_app()
    async with app.router.lifespan_context(app):
        assert app.state.migration_sandbox is None
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="https://schemapilot-example.onrender.com") as client:
            page = await client.get("/workspace/reviews")
            assert page.status_code == 200 and "SchemaPilot" in page.text
            assert page.headers["Cache-Control"] == "no-cache"
            assert "frame-ancestors 'none'" in page.headers["Content-Security-Policy"]
            assert (await client.head("/")).status_code == 200
            asset = await client.get("/assets/index-local.js")
            assert asset.status_code == 200 and "immutable" in asset.headers["Cache-Control"]
            for path in ("/assets/no-file.js", "/api", "/api/docs", "/api/v1/unknown"):
                assert (await client.get(path)).status_code == 404
            assert (await client.get("/api/v1/auth/register")).status_code == 405
            assert (await client.get("/api/v1/health/live")).json() == {"status": "ok"}
