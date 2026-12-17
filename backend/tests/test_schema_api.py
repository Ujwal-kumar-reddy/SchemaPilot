from hashlib import sha256
from uuid import uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import main
from app.models import RepositoryFile, SchemaSnapshot
from app.settings import Settings

from test_ingestion import ORIGIN, ROOT, client, upload


@pytest.fixture
async def schema_app(postgres_schema, migrate, monkeypatch, anyio_backend):
    migrate("upgrade", "head")
    monkeypatch.setattr(main, "open_engine", lambda _: postgres_schema)
    app = main.create_app(Settings(auth_cookie_secure=False, auth_origins=ORIGIN))
    async with app.router.lifespan_context(app):
        yield app


async def import_source(browser, body):
    response = await upload(browser, "version.sql", body)
    assert response.status_code == 201, response.text
    repo = response.json()["id"]
    sources = await browser.get(f"{ROOT}/{repo}/files")
    return repo, sources.json()[0]["id"]


async def snap(browser, repo, file_id, label):
    return await browser.post(f"/api/v1/schema/repositories/{repo}/extract", json={
        "label": label, "file_ids": [file_id],
    })


@pytest.mark.anyio
async def test_schema_snapshot_lifecycle_cache_inventory_comparison_and_graph(schema_app, postgres_schema):
    async with client(schema_app, "owner@example.com") as owner:
        repo, source = await import_source(owner, b"CREATE TABLE parent (id int PRIMARY KEY);")
        old_response = await snap(owner, repo, source, "Baseline")
        assert old_response.status_code == 201, old_response.text
        old = old_response.json()["snapshot"]
        cached = await snap(owner, repo, source, "Same selection")
        assert cached.json()["reused"] is True and cached.json()["snapshot"]["id"] == old["id"]
        repo2, source2 = await import_source(owner, b"""CREATE TABLE parent (id bigint PRIMARY KEY);
CREATE TABLE child (p bigint REFERENCES parent(id));
CREATE VIEW preview AS SELECT * FROM parent;
""")
        new_response = await snap(owner, repo2, source2, "Current")
        assert new_response.status_code == 201, new_response.text
        new = new_response.json()["snapshot"]
        assert new["table_count"] == 2 and new["diagnostic_count"] == 1
        scoped = await owner.get(f"/api/v1/schema/snapshots?repository_id={repo}")
        assert [item["id"] for item in scoped.json()["items"]] == [old["id"]]
        page = await owner.get("/api/v1/schema/snapshots?limit=1")
        assert page.json()["next_offset"] == 1
        path = f"/api/v1/schema/snapshots/{new['id']}"
        graph = await owner.get(f"{path}/graph")
        assert graph.status_code == 200
        relationship = graph.json()["relationships"][0]
        assert relationship["kind"] == "foreign_key"
        detail = await owner.get(f"{path}/tables/{relationship['source']}")
        assert detail.json()["name"] == "child"
        route = await owner.get(f"{path}/traversal", params={"origin": relationship["source"], "destination": relationship["target"]})
        assert route.json()["path"] == [relationship["source"], relationship["target"]]
        diagnostics = await owner.get(f"{path}/diagnostics")
        assert diagnostics.json()[0]["source"]["file_id"] == source2

        comparison = await owner.post("/api/v1/schema/comparisons?limit=1", json={"before": old["id"], "after": new["id"]})
        assert comparison.status_code == 200
        assert comparison.json()["total"] > 1 and comparison.json()["next_offset"] == 1
        assert (await owner.delete(f"{ROOT}/{repo2}")).status_code == 204
        assert (await owner.get(path)).status_code == 404
    with Session(postgres_schema) as db:
        assert db.scalar(select(func.count()).select_from(SchemaSnapshot)) == 1


@pytest.mark.anyio
async def test_file_and_snapshot_scope_and_parser_limits(schema_app, postgres_schema):
    async with client(schema_app, "owner@example.com") as owner, client(schema_app, "other@example.com") as other:
        repo, source = await import_source(owner, b"CREATE TABLE example (id int);")
        response = await snap(owner, repo, source, "Owner")
        snapshot = response.json()["snapshot"]["id"]
        assert (await snap(other, repo, source, "No access")).status_code == 404
        assert (await other.get(f"/api/v1/schema/snapshots/{snapshot}/graph")).status_code == 404
        assert (await other.get(f"/api/v1/schema/snapshots/{snapshot}/diagnostics")).status_code == 404
        assert (await other.post("/api/v1/schema/comparisons", json={"before": snapshot, "after": snapshot})).status_code == 404
        assert (await other.get("/api/v1/schema/snapshots")).json()["items"] == []
        own_repo, _ = await import_source(other, b"CREATE TABLE other (id int);")
        assert (await snap(other, own_repo, source, "Foreign source")).status_code == 404
        assert (await owner.post(f"/api/v1/schema/repositories/{repo}/extract", json={
            "file_ids": [source, source], "label": "Duplicate",
        })).status_code == 422

        extra = b"SELECT 1; " * 1001
        oversized_repo, oversized_file = await import_source(owner, extra)
        limited = await snap(owner, oversized_repo, oversized_file, "Over the statement cap")
        assert limited.status_code == 413
        assert limited.json()["detail"]["code"] == "statement_limit"
        with Session(postgres_schema) as db, db.begin():
            data = b"SELECT 1;" + b" " * (512 * 1024)
            large = RepositoryFile(
                id=uuid4(), repository_id=repo, path="large.sql", kind="sql", size=len(data),
                sha256=sha256(data).hexdigest(), content=data,
            )
            db.add(large)
            large_id = str(large.id)
        assert (await snap(owner, repo, large_id, "Too large")).status_code == 413
    async with client(schema_app) as anonymous:
        assert (await anonymous.get("/api/v1/schema/snapshots")).status_code == 401
