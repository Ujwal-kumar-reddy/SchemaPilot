from unittest.mock import patch

import pytest

from app import main
from app.ml.corpus import SCENARIOS
from app.ml.dataset import authored_examples
from app.ml.service import Registry
from app.settings import Settings

from test_ingestion import ORIGIN, client
from test_risk_api import snapshot

API = "/api/v1/ml"


@pytest.fixture
async def ml_app(postgres_schema, migrate, monkeypatch, anyio_backend):
    migrate("upgrade", "head")
    monkeypatch.setattr(main, "open_engine", lambda _: postgres_schema)
    app = main.create_app(Settings(auth_cookie_secure=False, auth_origins=ORIGIN, ml_experimental_enabled=True))
    async with app.router.lifespan_context(app):
        yield app


@pytest.mark.anyio
async def test_model_registry_validated_inference_and_no_fallback(ml_app, tmp_path):
    pytest.importorskip("sklearn")
    vector = next(authored_examples()).features.model_dump()
    async with client(ml_app) as anonymous:
        assert (await anonymous.get(f"{API}/models")).status_code == 401
        assert (await anonymous.post(f"{API}/predictions", json=vector)).status_code == 401
    async with client(ml_app, "model@example.com") as owner:
        response = await owner.get(f"{API}/models")
        assert response.status_code == 200 and response.json()["available"]
        assert response.headers["Cache-Control"] == "no-store"
        invalid = [vector | {"schema_version": "migration-features.v2"}, vector | {"removed_columns": True},
                   vector | {"risk_level": "low"}, {"schema_version": "migration-features.v1"}]
        for payload in invalid:
            assert (await owner.post(f"{API}/predictions", json=payload)).status_code == 422
        assert (await owner.post(f"{API}/predictions", json=vector, headers={"Origin": "https://outside.example"})).status_code == 403
        response = await owner.post(f"{API}/predictions", json=vector)
        assert response.status_code == 200, response.text
        assert response.json()["score_kind"] == "uncalibrated_scenario_score"
        with patch.object(ml_app.state, "ml_registry", Registry(True, tmp_path)):
            missing = await owner.post(f"{API}/predictions", json=vector)
            assert missing.status_code == 503
            assert missing.json()["detail"]["code"] == "model_unavailable"


@pytest.mark.anyio
async def test_prediction_uses_saved_features_with_snapshot_ownership(ml_app):
    pytest.importorskip("sklearn")
    sample = SCENARIOS[0]
    async with client(ml_app, "owner@example.com") as owner, client(ml_app, "other@example.com") as other:
        _, before = await snapshot(owner, sample[3], "Before")
        _, after = await snapshot(owner, sample[4], "After")
        response = await owner.post("/api/v1/risk/analyses", json={"before": before, "after": after})
        assert response.status_code == 200, response.text
        analysis = response.json()
        endpoint = f"{API}/analyses/{analysis['id']}/prediction"
        assert (await other.get(endpoint)).status_code == 404
        saved = await owner.get(endpoint)
        direct = await owner.post(f"{API}/predictions", json=analysis["features"])
        assert saved.status_code == direct.status_code == 200
        assert saved.json() == direct.json()
        assert "prediction" not in (await owner.get(f"/api/v1/risk/analyses/{analysis['id']}")).json()
