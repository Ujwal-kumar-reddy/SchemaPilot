import csv
from io import StringIO
from pathlib import Path

import pytest

from app.workspace.reports import ARTIFACTS, Report, download, research
from test_ingestion import client
from test_migration_api import app_with_migrations, create_assessment

ROOT = "/api/v1"


@pytest.mark.anyio
async def test_real_analytics_and_reports_are_scoped_and_migration_reports_use_selected_versions(app_with_migrations):
    app, _ = app_with_migrations
    async with client(app, "owner@example.com") as owner, client(app, "other@example.com") as stranger, client(app) as guest:
        analytics = ROOT + "/workspace/analytics"
        assert (await guest.get(analytics)).status_code == 401
        empty = (await owner.get(analytics)).json()
        assert all(count == 0 for count in empty["counts"].values())
        repository, risk = await create_assessment(owner)
        before, after = risk["before"]["id"], risk["after"]["id"]
        for _ in range(2):
            comparison = await owner.post(ROOT + "/schema/comparisons", json={"before": before, "after": after})
            assert comparison.status_code == 200 and comparison.json()["total"] > 0
        result = await owner.get(analytics, params={"days": 7, "repository": repository})
        assert result.status_code == 200, result.text
        data = result.json()
        assert data["counts"]["comparison"] == 1
        assert data["counts"]["assessment"] == 1
        assert data["counts"]["snapshot"] == 1
        assert (await owner.get(analytics)).json()["counts"]["snapshot"] == 2
        assert data["severity"] == risk["summary"]["severity_counts"]
        assert (await owner.get(analytics, params={"severity": "critical"})).json()["counts"]["assessment"] == 0
        assert (await stranger.get(analytics, params={"repository": repository})).status_code == 404
        assert all(count == 0 for count in (await stranger.get(analytics)).json()["counts"].values())
        report = ROOT + "/reports/schema"
        params = {"before": before, "after": after, "format": "json"}
        assert (await stranger.get(report, params=params)).status_code == 404
        schema = (await owner.get(report, params=params)).json()["data"]
        assert schema["baseline"]["id"] == before and schema["target"]["id"] == after and schema["changes"]
        risk_report = ROOT + f"/reports/risk/{risk['id']}"
        pdf = await owner.get(risk_report, params={"format": "pdf"})
        assert pdf.headers["content-type"] == "application/pdf"
        assert pdf.content.startswith(b"%PDF-") and b"%%EOF" in pdf.content
        assert pdf.headers["cache-control"] == "private, no-store"
        assert (await stranger.get(risk_report, params={"format": "csv"})).status_code == 404
        created = (await owner.post(ROOT + "/migrations/drafts", json={"analysis_id": risk["id"]})).json()
        draft = ROOT + "/migrations/drafts/" + created["id"]
        validation = await owner.post(draft + "/validate", json={"version": 1})
        assert validation.json()["status"] == "passed"
        await owner.post(draft + "/review", json={"version": 1, "status": "approved"})
        await owner.post(draft + "/versions", json={"current_version": 1, "sql": "-- edit\n" + created["generated_sql"]})
        report = ROOT + "/reports/migration/" + created["id"]
        assert (await stranger.get(report, params={"format": "json", "version": 2})).status_code == 404
        history = (await owner.get(report, params={"format": "json", "version": 1})).json()["data"]
        current = (await owner.get(report, params={"format": "json", "version": 2})).json()["data"]
        assert history["reported_version_status"] == "approved"
        assert current["reported_version_status"] == "draft"
        assert current["version"]["validation"] is None and current["version"]["sandbox"] is None
        assert (await owner.get(analytics, params={"kind": "validated"})).json()["activity"] == []


@pytest.mark.anyio
async def test_demo_uses_real_snapshots_and_is_excluded_by_default(app_with_migrations):
    app, _ = app_with_migrations
    async with client(app, "owner@example.com") as owner, client(app, "other@example.com") as stranger:
        route = ROOT + "/workspace/demo"
        demo = (await owner.post(route)).json()
        assert (await owner.post(route)).json() == demo
        assert len(demo["scenarios"]) == 4
        after = demo["scenarios"][0]["snapshot_id"]
        pair = {"before": demo["baseline"], "after": after}
        compared = (await owner.post(ROOT + "/schema/comparisons", json=pair)).json()
        assert any(item["name"].endswith("notes") for item in compared["findings"])
        assert (await stranger.post(ROOT + "/schema/comparisons", json=pair)).status_code == 404
        analytics = ROOT + "/workspace/analytics"
        assert (await owner.get(analytics)).json()["counts"]["snapshot"] == 0
        opt_in = (await owner.get(analytics, params={"include_demo": "true"})).json()
        assert opt_in["counts"]["snapshot"] == 5 and opt_in["counts"]["comparison"] == 1
        assert (await stranger.get(analytics, params={"include_demo": "true"})).json()["counts"]["snapshot"] == 0
        assert (await owner.get(ROOT + "/reports/ml", params={"format": "csv"})).status_code == 200


def test_csv_neutralizes_spreadsheet_formulas_and_uses_real_artifacts():
    csv_file = download(Report("Test", {}, ("Object", "Count"), [(" =HYPERLINK()", 2)]), "csv")
    assert list(csv.reader(StringIO(csv_file.body.decode("utf-8-sig"))))[1] == ["' =HYPERLINK()", "2"]
    root = Path(__file__).resolve().parents[2]
    for published, packaged in (("evaluation/errors.json", "phase6-errors.json"),
                                 ("reliability/results.json", "phase61-results.json"),
                                 ("reliability/selection-lock.json", "phase61-selection.json")):
        assert (root / "docs/ml" / published).read_bytes() == (ARTIFACTS / packaged).read_bytes()
    offline_tree = next(row for row in research().rows if row[:2] == ("Phase 6.1 stress holdout", "tree"))
    assert offline_tree[2] == pytest.approx(0.3888888889)
    assert offline_tree[-1] == 0.5
