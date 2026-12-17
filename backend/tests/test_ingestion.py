from contextlib import asynccontextmanager
from hashlib import sha256
from io import BytesIO
import stat
from urllib.parse import quote
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import main
from app.models import Repository, RepositoryFile
from app.settings import Settings

ORIGIN = "http://127.0.0.1:8080"
ROOT = "/api/v1/repositories"
SQL = b"-- PostgreSQL fixture\nCREATE TABLE customers (id bigint);"


def archive(items, compression=ZIP_DEFLATED):
    buffer = BytesIO()
    with ZipFile(buffer, "w", compression=compression) as output:
        for name, payload in items:
            output.writestr(name, payload)
    return buffer.getvalue()


@asynccontextmanager
async def client(app, email=None):
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=ORIGIN, headers={"Origin": ORIGIN},
    ) as browser:
        if email:
            assert (await browser.post("/api/v1/auth/register", json={
                "email": email, "password": "ingestion fixture password",
            })).status_code == 201
        yield browser


@pytest.fixture
async def ingestion_app(postgres_schema, migrate, monkeypatch, anyio_backend):
    migrate("upgrade", "head")
    monkeypatch.setattr(main, "open_engine", lambda _: postgres_schema)
    app = main.create_app(Settings(
        auth_cookie_secure=False, auth_origins=ORIGIN, ingest_max_file_bytes=320,
        ingest_max_upload_bytes=8192, ingest_max_expanded_bytes=1600, ingest_max_entries=8, ingest_max_ratio=25,
    ))
    async with app.router.lifespan_context(app):
        yield app


async def upload(browser, filename, contents, kind="sql", media=None):
    return await browser.post(f"{ROOT}/uploads/{kind}", content=contents, headers={
        "Content-Type": media or ("application/sql" if kind == "sql" else "application/zip"),
        "X-Upload-Name": quote(filename, safe=""),
    })


@pytest.mark.anyio
async def test_sql_metadata_and_duplicate_filenames_have_distinct_internal_ids(ingestion_app, postgres_schema):
    async with client(ingestion_app, "ingest@example.com") as browser:
        first, second = [await upload(browser, "café.sql", SQL) for _ in range(2)]
        assert first.status_code == second.status_code == 201
        assert first.json()["name"] == second.json()["name"] == "café.sql"
        assert first.json()["id"] != second.json()["id"]
        inventories = [(await browser.get(f"{ROOT}/{response.json()['id']}/files")).json() for response in (first, second)]
        assert inventories[0][0]["id"] != inventories[1][0]["id"]
        assert inventories[0][0]["sha256"] == sha256(SQL).hexdigest()
        assert inventories[0][0]["size"] == len(SQL)
        assert "content" not in inventories[0][0]
        assert len((await browser.get(ROOT)).json()) == 2
        assert (await browser.get(f"{ROOT}/options")).json() == {"sql_bytes": 320, "zip_bytes": 8192}
    with Session(postgres_schema) as db:
        assert list(db.scalars(select(RepositoryFile.content))) == [SQL, SQL]


@pytest.mark.anyio
async def test_invalid_uploads_and_stream_size_limit_leave_no_partial_records(ingestion_app, postgres_schema):
    async def chunks():
        yield b"SELECT 1;" * 30
        yield b"SELECT 1;" * 10

    async with client(ingestion_app, "ingest@example.com") as browser:
        for name, contents, mime, expected in (
            ("x.txt", SQL, "application/sql", 422),
            ("x.sql", b"\x00not sql", "application/sql", 422),
            ("x.sql", b"<html>invalid</html>", "application/sql", 422),
            ("x.sql", SQL, "image/png", 415),
            ("../x.sql", SQL, "application/sql", 422),
            ("x.sql", b"", "application/sql", 422),
            ("x.sql", b"A" * 321, "application/sql", 413),
        ):
            response = await upload(browser, name, contents, media=mime)
            assert response.status_code == expected, response.text
        chunked = await upload(browser, "chunked.sql", chunks())
        assert chunked.status_code == 413
        assert (await upload(browser, "repo.zip", b"A" * 8193, "zip")).status_code == 413
        assert (await browser.get(ROOT)).json() == []
    with Session(postgres_schema) as db:
        assert db.scalar(select(func.count()).select_from(RepositoryFile)) == 0


@pytest.mark.anyio
async def test_zip_discovers_supported_files_and_can_repeat_basenames(ingestion_app):
    zip_data = archive([
        ("a/schema.sql", SQL), ("b/schema.sql", SQL),
        ("app/models.py", b"from sqlalchemy.orm import DeclarativeBase\n"),
        ("migrations/versions/1.py", b"from alembic import op\n"),
        ("database.yml", b"database: postgresql\n"), ("docs/schema.md", b"# Schema definition\n"),
        ("app/__init__.py", b""), ("README.md", b"# Application"),
    ])
    async with client(ingestion_app, "ingest@example.com") as browser:
        response = await upload(browser, "project.zip", zip_data, "zip")
        assert response.status_code == 201, response.text
        body = response.json()
        assert body["file_count"] == 6
        assert body["status"] == "ready"
        files = (await browser.get(f"{ROOT}/{body['id']}/files")).json()
        assert {item["kind"] for item in files} == {"sql", "alembic", "sqlalchemy", "configuration", "schema_document"}
        assert len({item["id"] for item in files}) == 6


@pytest.mark.anyio
async def test_archive_safety_guards(ingestion_app):
    link = ZipInfo("link.sql")
    link.create_system = 3
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    async with client(ingestion_app, "ingest@example.com") as browser:
        cases = [
            (archive([("../schema.sql", SQL)]), "unsafe_path"),
            (archive([("C:/schema.sql", SQL)]), "unsafe_path"),
            (archive([("A/schema.sql", SQL), ("a/SCHEMA.SQL", SQL)]), "duplicate_path"),
            (archive([(link, b"schema.sql")]), "unsafe_archive_entry"),
            (archive([("import.exe", b"irrelevant"), ("schema.sql", SQL)]), "unsupported_archive_file"),
            (archive([(".env", b"fixture"), ("schema.sql", SQL)]), "unsupported_archive_file"),
            (archive([("unknown.oddbinary", b"fixture")]), "unsupported_archive_file"),
            (archive([("schema.sql", b"SELECT 1;\n" + b" " * 1200)]), "archive_expansion_limit"),
            (archive([(f"f{n}.txt", b"x") for n in range(9)]), "archive_entry_limit"),
            (archive([("README.md", b"# Documentation")]), "no_relevant_files"),
            (b"not a zip", "invalid_archive"),
        ]
        for data, code in cases:
            response = await upload(browser, "project.zip", data, "zip")
            assert response.status_code in {413, 422}, response.text
            assert response.json()["detail"]["code"] == code
        assert (await browser.get(ROOT)).json() == []


@pytest.mark.anyio
async def test_owner_only_inventory_delete_and_cascade_cleanup(ingestion_app, postgres_schema):
    async with client(ingestion_app, "owner@example.com") as owner, client(ingestion_app, "other@example.com") as other:
        response = await upload(owner, "schema.sql", SQL)
        repo = response.json()["id"]
        assert (await other.get(ROOT)).json() == []
        assert (await other.get(f"{ROOT}/{repo}/files")).status_code == 404
        assert (await other.delete(f"{ROOT}/{repo}")).status_code == 404
        assert (await owner.delete(f"{ROOT}/{repo}", headers={"Origin": "https://untrusted.example.com"})).status_code == 403
        assert (await owner.delete(f"{ROOT}/{repo}")).status_code == 204
        assert (await owner.get(f"{ROOT}/{repo}/files")).status_code == 404
    async with client(ingestion_app) as anonymous:
        assert (await anonymous.get(ROOT)).status_code == 401
        assert (await upload(anonymous, "schema.sql", SQL)).status_code == 401
    with Session(postgres_schema) as db:
        assert db.scalar(select(func.count()).select_from(Repository)) == 0
        assert db.scalar(select(func.count()).select_from(RepositoryFile)) == 0


@pytest.mark.anyio
async def test_unconfigured_github_has_no_simulated_connection(ingestion_app):
    async with client(ingestion_app, "ingest@example.com") as browser:
        assert (await browser.get("/api/v1/github/connection")).json() == {"configured": False, "connected": False}
        assert (await browser.post("/api/v1/github/connection")).status_code == 503
