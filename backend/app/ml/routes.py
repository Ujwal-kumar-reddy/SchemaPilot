from uuid import UUID

from fastapi import APIRouter, Depends, Request

from ..auth.routes import require_origin
from ..ingestion.routes import Identity
from ..ingestion.validation import reject
from ..risk.analyses import load_analysis
from ..risk.schema import FeatureVector
from .service import ModelUnavailable, Prediction, RegistryStatus

router = APIRouter(prefix="/ml", tags=["experimental migration classification"])


@router.get("/models")
def models(request: Request, identity: Identity) -> RegistryStatus:
    return request.app.state.ml_registry.status()


def predict(request, features):
    try:
        return request.app.state.ml_registry.predict(features)
    except ModelUnavailable as failure:
        reject("model_unavailable", str(failure), 503)


@router.post("/predictions", dependencies=[Depends(require_origin)])
def prediction(features: FeatureVector, request: Request, identity: Identity) -> Prediction:
    return predict(request, features)


@router.get("/analyses/{analysis_id}/prediction")
def assessment_prediction(analysis_id: UUID, request: Request, identity: Identity) -> Prediction:
    details, _ = load_analysis(request.app.state.engine, identity[0], analysis_id)
    return predict(request, details.features)
