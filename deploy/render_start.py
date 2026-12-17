import argparse
import logging
import os
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.pool import NullPool
import uvicorn

from app.settings import Settings

logger = logging.getLogger("schemapilot.render")
MIGRATION_LOCK = 0x534348454D41


def upgrade(settings: Settings):
    migrations = Path(__file__).resolve().parent
    if not (migrations / "alembic.ini").is_file():
        migrations = migrations.parent / "backend"
    config = Config(str(migrations / "alembic.ini"))
    config.set_main_option("script_location", str(migrations / "migrations"))
    engine = create_engine(settings.migration_database_url, poolclass=NullPool, hide_parameters=True,
                           connect_args={"connect_timeout": 8})
    try:
        with engine.begin() as connection:
            connection.execute(text("SET LOCAL lock_timeout = '45s'"))
            connection.execute(text("SET LOCAL statement_timeout = '120s'"))
            connection.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": MIGRATION_LOCK})
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
    finally:
        engine.dispose()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("serve", "migrate"), default="serve", nargs="?")
    action = parser.parse_args().action
    logging.basicConfig(level=logging.INFO)
    try:
        settings = Settings()
        if not settings.render_deployment:
            raise ValueError("Render mode is required for this launcher")
        port = int(os.getenv("PORT", "10000"))
        if not 1 <= port <= 65535:
            raise ValueError("Invalid PORT")
        if action == "migrate" or settings.render_run_migrations:
            upgrade(settings)
    except Exception as exc:
        logger.error("Startup configuration or Alembic upgrade failed (%s)", type(exc).__name__)
        return 1
    if action == "serve":
        uvicorn.run("app.main:app", host="0.0.0.0", port=port, access_log=False, proxy_headers=False,
                    limit_concurrency=12)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
