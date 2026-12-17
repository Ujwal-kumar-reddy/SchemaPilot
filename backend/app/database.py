from sqlalchemy import Engine, create_engine, text

from .settings import Settings


class SchemaNotReady(Exception):
    pass


def open_engine(settings: Settings) -> Engine:
    return create_engine(
        settings.database_url,
        hide_parameters=True,
        pool_pre_ping=True,
        pool_size=settings.postgres_pool_size,
        max_overflow=settings.postgres_max_overflow,
        pool_timeout=2,
        connect_args={"connect_timeout": 2, "options": "-c statement_timeout=1500"},
    )


def probe_database(engine: Engine) -> None:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1")).scalar_one()


def check_migration_heads(engine: Engine, expected: frozenset[str]) -> None:
    with engine.connect() as connection:
        installed = frozenset(connection.execute(text("SELECT version_num FROM alembic_version")).scalars())
    if installed != expected:
        raise SchemaNotReady()
