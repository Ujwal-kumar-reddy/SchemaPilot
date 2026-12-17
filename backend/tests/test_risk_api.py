import asyncio
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import main
from app.models import RiskAnalysis
from app.settings import Settings

from test_ingestion import ORIGIN, ROOT, client
from test_schema_api import import_source, snap

API = "/api/v1/risk/analyses"


@pytest.fixture
async def risk_app(postgres_schema, migrate, monkeypatch, anyio_backend):
    migrate("upgrade", "head")
    monkeypatch.setattr(main, "open_engine", lambda _: postgres_schema)
    app = main.create_app(Settings(auth_cookie_secure=False, auth_origins=ORIGIN))
    async with app.router.lifespan_context(app):
        yield app


async def snapshot(browser, sql, label):
    repo, source = await import_source(browser, sql.encode())
    response = await snap(browser, repo, source, label)
    assert response.status_code == 201, response.text
    return repo, response.json()["snapshot"]["id"]


@pytest.mark.anyio
async def test_risk_cache_filters_export_and_cascade(risk_app, postgres_schema):
    async with client(risk_app, "owner@example.com") as owner:
        first, before = await snapshot(owner, "CREATE TABLE t(id bigint, obsolete text, value text);", "Baseline")
        second, after = await snapshot(owner, "CREATE TABLE t(id integer, value text NOT NULL);", "Proposed")
        one, two = await asyncio.gather(*(owner.post(API, json={"before": before, "after": after}) for _ in range(2)))
        assert one.status_code == two.status_code == 200, (one.text, two.text)
        report = one.json()
        id_ = report["id"]
        assert id_ == two.json()["id"]
        assert report["before"]["repository_id"] == first and report["after"]["repository_id"] == second
        assert report["assessment"] == "high"
        assert (await owner.get(f"{API}/{id_}/summary")).json() == report["summary"]
        assert (await owner.get(f"{API}/{id_}/features")).json() == report["features"]
        response = await owner.get(f"{API}/{id_}/findings?category=destructive&search=obsolete&severity=high")
        assert response.json()["total"] == 1
        finding = response.json()["items"][0]
        assert finding["rule_id"] == "DROP_COLUMN"
        assert (await owner.get(f"{API}/{id_}/findings/{finding['id']}")).json() == finding
        assert (await owner.get(f"{API}/{id_}/findings/no-match")).status_code == 404
        paged = (await owner.get(f"{API}/{id_}/findings?limit=1")).json()
        assert paged["next_offset"] == 1
        download = await owner.get(f"{API}/{id_}/export")
        assert download.headers["Content-Disposition"].startswith("attachment;")
        assert download.headers["Cache-Control"] == "no-store"
        assert download.json()["analysis"] == report
        assert len(download.json()["findings"]) == report["total_findings"]
        assert (await owner.get(API)).json()["items"][0]["id"] == id_
        assert (await owner.delete(f"{ROOT}/{first}")).status_code == 204
        assert (await owner.get(f"{API}/{id_}")).status_code == 404
    with Session(postgres_schema) as db:
        assert db.scalar(select(func.count()).select_from(RiskAnalysis)) == 0


@pytest.mark.anyio
async def test_risk_authentication_and_both_snapshots_are_owner_scoped(risk_app):
    async with client(risk_app, "owner@example.com") as owner, client(risk_app, "other@example.com") as other:
        _, before = await snapshot(owner, "CREATE TABLE t(id bigint);", "First")
        _, after = await snapshot(owner, "CREATE TABLE t(id integer);", "Second")
        _, different_owner = await snapshot(other, "CREATE TABLE t(id int);", "Other")
        for left, right in [(before, different_owner), (different_owner, after)]:
            assert (await owner.post(API, json={"before": left, "after": right})).status_code == 404
        denied = await owner.post(API, json={"before": before, "after": after}, headers={"Origin": "https://untrusted.example.com"})
        assert denied.status_code == 403
        invalid = await owner.post(API, json={"before": before, "after": before})
        assert invalid.status_code == 422
        allowed = await owner.post(API, json={"before": before, "after": after})
        assert allowed.status_code == 200, allowed.text
        endpoint = f"{API}/{allowed.json()['id']}"
        for suffix in ("", "/findings", "/summary", "/features", "/export", "/findings/fake"):
            assert (await other.get(endpoint + suffix)).status_code == 404
        assert (await other.get(API)).json()["items"] == []
    async with client(risk_app) as anonymous:
        assert (await anonymous.get(API)).status_code == 401
