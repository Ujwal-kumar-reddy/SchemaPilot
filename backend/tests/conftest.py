import os
from pathlib import Path
from uuid import uuid4

from alembic import command
from alembic.config import Config
import pytest
from sqlalchemy import create_engine
from sqlalchemy.schema import CreateSchema, DropSchema

from app.settings import Settings


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def postgres_schema():
    if os.environ.get("SCHEMAPILOT_TEST_POSTGRES") != "1":
        pytest.skip("Set SCHEMAPILOT_TEST_POSTGRES=1 to test against PostgreSQL")

    url = Settings().database_url
    schema = f"schemapilot_test_{uuid4().hex}"
    parent = create_engine(url, hide_parameters=True)
    with parent.begin() as connection:
        connection.execute(CreateSchema(schema))

    engine = create_engine(
        url,
        hide_parameters=True,
        connect_args={"options": f"-csearch_path={schema}", "connect_timeout": 3},
    )

    try:
        yield engine
    finally:
        engine.dispose()
        with parent.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        parent.dispose()


@pytest.fixture
def migrate(postgres_schema):
    def run(operation, revision=None):
        config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        with postgres_schema.begin() as connection:
            config.attributes["connection"] = connection
            action = getattr(command, operation)
            if revision is None:
                action(config)
            else:
                action(config, revision)
    return run
