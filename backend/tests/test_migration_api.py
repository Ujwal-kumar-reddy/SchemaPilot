import json

import httpx
import pytest

from app import main
from app.investigation.groq import GroqProvider
from app.migration.sandbox import configuration
from app.settings import Settings

from test_ingestion import ORIGIN, ROOT, client
from test_investigation import completion, generated
from test_risk_api import snapshot

MIGRATION = "/api/v1/migrations"
RISK = "/api/v1/risk/analyses"
INVESTIGATIONS = "/api/v1/investigations"


@pytest.fixture
async def app_with_migrations(postgres_schema, migrate, monkeypatch, anyio_backend):
    migrate("upgrade", "head")
    settings = Settings(auth_cookie_secure=False, auth_origins=ORIGIN)
    monkeypatch.setattr(main, "open_engine", lambda _: postgres_schema)
    app = main.create_app(settings)
    async with app.router.lifespan_context(app):
        yield app, settings


async def create_assessment(owner):
    source, before = await snapshot(owner, "CREATE TABLE private_accounts (id int PRIMARY KEY);", "Original")
    _, after = await snapshot(owner, "CREATE TABLE private_accounts (id int PRIMARY KEY, ready boolean DEFAULT true);", "Target")
    result = await owner.post(RISK, json={"before": before, "after": after})
    assert result.status_code == 200, result.text
    return source, result.json()


@pytest.mark.anyio
async def test_owned_migration_versions_review_and_export_preserve_risk_report(app_with_migrations):
    app, _ = app_with_migrations
    async with client(app, "owner@example.com") as owner, client(app, "outsider@example.com") as other, client(app) as guest:
        source, assessment = await create_assessment(owner)
        identity = {"analysis_id": assessment["id"]}
        assert (await guest.post(MIGRATION + "/drafts", json=identity)).status_code == 401
        assert (await other.post(MIGRATION + "/drafts", json=identity)).status_code == 404
        created = await owner.post(MIGRATION + "/drafts", json=identity)
        assert created.status_code == 201, created.text
        draft = created.json()
        route = f"{MIGRATION}/drafts/{draft['id']}"
        version = {"version": 1}
        assert draft["status"] == "generated"
        assert "ADD COLUMN" in draft["generated_sql"] and "DROP COLUMN" in draft["generated_rollback"]
        assert draft["rollback_limitations"]
        assert (await other.get(route)).status_code == 404
        assert (await other.get(route + "/tests?version=1")).status_code == 404
        assert (await owner.post(route + "/review", json=version | {"status": "approved"})).status_code == 409
        assert (await owner.post(route + "/export/forward", json=version)).status_code == 409
        suggestion = await owner.post(route + "/rollback", json=version)
        assert suggestion.status_code == 200 and suggestion.json()["generated_rollback"] == draft["generated_rollback"]
        edit = {"current_version": 1, "sql": "-- review\n" + draft["generated_sql"],
                "reviewed_rollback": draft["generated_rollback"], "rollback_reviewed": True}
        assert (await owner.post(route + "/versions", json=edit | {"rollback_reviewed": False})).status_code == 422
        saved = await owner.post(route + "/versions", json=edit)
        assert saved.status_code == 201 and saved.json()["current_version"] == 2
        assert (await owner.post(route + "/versions", json=edit)).status_code == 409
        prior = await owner.get(route + "?version=1")
        assert prior.json()["version"]["sql"] == draft["generated_sql"]
        assert prior.json()["version"]["reviewed_rollback"] is None
        assert all(row["result"] == "not_run" for row in (await owner.get(route + "/tests?version=2")).json())
        version = {"version": 2}
        test = await owner.post(route + "/validate", json=version)
        assert test.status_code == 200 and test.json()["status"] == "passed", test.text
        digest = test.json()["review_digest"]
        assert (await owner.post(route + "/sandbox", json=version | {"approved": False, "review_digest": digest})).status_code == 403
        assert (await owner.post(route + "/sandbox", json=version | {"approved": True, "review_digest": "a" * 64})).status_code == 409
        assert (await owner.post(route + "/review", json=version | {"status": "approved"})).status_code == 200
        exported = await owner.post(route + "/export/forward", json=version)
        assert exported.status_code == 200 and exported.text == test.json()["compiled_sql"]
        assert exported.headers["Content-Disposition"].endswith('-forward.sql"')
        assert (await owner.post(route + "/export/rollback", json=version)).text == test.json()["compiled_rollback"]
        assert (await owner.get(route)).json()["status"] == "exported"
        assert (await owner.get(f"{RISK}/{assessment['id']}")).json() == assessment
        assert (await owner.delete(f"{ROOT}/{source}")).status_code == 204
        assert (await owner.get(route)).status_code == 404


@pytest.mark.anyio
async def test_real_sandbox_uses_approval_and_persists_results(app_with_migrations):
    app, settings = app_with_migrations
    if configuration(settings) is None:
        pytest.skip("Configure dedicated sandbox DSNs")
    async with client(app, "owner@example.com") as owner:
        _, analysis = await create_assessment(owner)
        created = (await owner.post(MIGRATION + "/drafts", json={"analysis_id": analysis["id"]})).json()
        route = f"{MIGRATION}/drafts/{created['id']}"
        saved = await owner.post(route + "/versions", json={"current_version": 1, "sql": created["generated_sql"],
                                                            "reviewed_rollback": created["generated_rollback"], "rollback_reviewed": True})
        assert saved.status_code == 201, saved.text
        checked = await owner.post(route + "/validate", json={"version": 2})
        assert checked.json()["status"] == "passed", checked.text
        simulation = await owner.post(route + "/sandbox", json={"version": 2, "approved": True,
                                      "review_digest": checked.json()["review_digest"], "check_rollback": True})
        assert simulation.status_code == 200, simulation.text
        result = simulation.json()
        assert result["status"] == result["rollback"] == "passed", result
        assert result["executed"] and result["target_matches"] and result["cleaned_up"]
        persisted = (await owner.get(route)).json()
        assert persisted["version"]["sandbox"] == result and persisted["status"] == "validated"
        assert [event["action"] for event in persisted["events"]][-2:] == ["sandbox_approved_with_rollback", "sandbox_passed"]


@pytest.mark.anyio
async def test_groq_draft_projection_is_consented_scoped_and_omits_sql(app_with_migrations):
    app, _ = app_with_migrations
    sent = []

    def provider(request):
        data = json.loads(request.content)
        sent.append(json.loads(data["messages"][1]["content"]))
        return completion(generated("C20"))

    async with httpx.AsyncClient(transport=httpx.MockTransport(provider)) as transport:
        app.state.investigation_provider = GroqProvider(transport, "fixture", "fixture-model")
        async with client(app, "owner@example.com") as owner, client(app, "other@example.com") as other:
            _, analysis = await create_assessment(owner)
            draft = (await owner.post(MIGRATION + "/drafts", json={"analysis_id": analysis["id"]})).json()
            endpoint = f"{INVESTIGATIONS}/analyses/{analysis['id']}"
            payload = {"consent": True, "consent_version": "investigation-disclosure.v1", "draft_id": draft["id"],
                       "draft_version": 1, "migration_focus": "test_scenarios"}
            assert (await owner.post(endpoint, json=payload | {"consent": False})).status_code == 403
            assert (await other.post(endpoint, json=payload)).status_code == 404
            assert not sent
            created = await owner.post(endpoint, json=payload)
            assert created.status_code == 201, created.text
            data = created.json()
            assert data["draft_id"] == draft["id"] and data["migration_focus"] == "test_scenarios"
            assert sent[0]["migration_draft"]["operations_in_order"] == [{"ref": "C20", "operation": "add_column"}]
            assert all(raw not in json.dumps(sent[0]) for raw in ("private_accounts", draft["id"], draft["generated_sql"]))
            history = (await owner.get(endpoint)).json()
            assert history[0]["draft_version"] == 1
            export = f"/api/v1/reports/investigation/{analysis['id']}/{data['id']}"
            assert (await other.get(export, params={"format": "pdf"})).status_code == 404
            pdf = await owner.get(export, params={"format": "pdf"})
            assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")
            exported = await owner.get(export, params={"format": "json"})
            assert exported.json()["data"]["model"] == "fixture-model"
            assert len(sent) == 1
