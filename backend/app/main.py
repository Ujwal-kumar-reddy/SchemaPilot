import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from alembic.script import ScriptDirectory
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from sqlalchemy.exc import SQLAlchemyError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .auth.errors import AuthError, auth_error_handler, database_error_handler, validation_error_handler
from .auth.routes import router as auth_router
from .database import open_engine
from .health import router as health_router
from .ingestion.routes import router as ingestion_router
from .intelligence.routes import router as intelligence_router
from .investigation.documentation import PROVIDERS, VectorStore
from .investigation.groq import GroqProvider
from .investigation.routes import router as investigation_router
from .ml.routes import router as ml_router
from .ml.service import Registry
from .operations import ProductionRequests
from .render_web import mount_render_frontend
from .migration.routes import router as migration_router
from .migration.sandbox import configuration as sandbox_configuration
from .risk.routes import router as risk_router
from .settings import Settings
from .workspace.routes import router as workspace_router


def create_app(settings: Settings | None = None) -> FastAPI:
    configuration = settings or Settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.engine = open_engine(configuration)
        app.state.ingestion_slots = asyncio.Semaphore(1 if configuration.render_deployment else 4)
        app.state.schema_slots = asyncio.Semaphore(1 if configuration.render_deployment else 2)
        app.state.risk_slots = asyncio.Semaphore(2)
        app.state.ml_registry = Registry(configuration.ml_experimental_enabled)
        app.state.migration_sandbox = None if configuration.render_deployment else sandbox_configuration(configuration)
        app.state.investigation_slots = asyncio.Semaphore(3)
        if configuration.production:
            migrations = Path(__file__).resolve().parent.parent / "migrations"
            app.state.migration_heads = frozenset(ScriptDirectory(str(migrations)).get_heads())
        app.state.documentation_store = VectorStore(PROVIDERS[configuration.investigation_embeddings])
        try:
            async with httpx.AsyncClient(timeout=configuration.groq_timeout_seconds, follow_redirects=False,
                                         trust_env=False) as provider_client:
                app.state.investigation_provider = GroqProvider(
                    provider_client, configuration.groq_api_key.get_secret_value(), configuration.groq_model,
                )
                yield
        finally:
            app.state.engine.dispose()

    app = FastAPI(
        title="SchemaPilot API",
        version="1.0.0",
        lifespan=lifespan,
        docs_url=None if configuration.production else "/api/docs",
        redoc_url=None,
        openapi_url=None if configuration.production else "/api/openapi.json",
    )
    app.state.settings = configuration
    if configuration.production:
        app.add_middleware(TrustedHostMiddleware, allowed_hosts=configuration.trusted_hosts)
        app.add_middleware(ProductionRequests, browser_headers=configuration.render_deployment)
    app.add_exception_handler(AuthError, auth_error_handler)
    app.add_exception_handler(RequestValidationError, validation_error_handler)
    app.add_exception_handler(SQLAlchemyError, database_error_handler)
    app.include_router(health_router, prefix="/api/v1")
    app.include_router(auth_router, prefix="/api/v1")
    app.include_router(ingestion_router, prefix="/api/v1")
    app.include_router(intelligence_router, prefix="/api/v1")
    app.include_router(risk_router, prefix="/api/v1")
    app.include_router(ml_router, prefix="/api/v1")
    app.include_router(investigation_router, prefix="/api/v1")
    app.include_router(migration_router, prefix="/api/v1")
    app.include_router(workspace_router, prefix="/api/v1")
    if configuration.render_deployment:
        mount_render_frontend(app)
    return app


app = create_app()
