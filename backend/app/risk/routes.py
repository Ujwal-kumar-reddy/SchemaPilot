from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from starlette.concurrency import run_in_threadpool

from ..auth.routes import require_origin
from ..ingestion.routes import Identity
from ..ingestion.validation import reject
from .analyses import create_analysis, history, load_analysis
from .schema import (
    AnalysisDetails, AnalysisPage, AnalysisRequest, Category, ExportReport,
    FeatureVector, FindingPage, RiskFinding, RiskSummary, Severity,
)

router = APIRouter(prefix="/risk", tags=["migration risk"])
Offset = Annotated[int, Query(ge=0, le=100000)]
Limit = Annotated[int, Query(ge=1, le=100)]


@router.post("/analyses", dependencies=[Depends(require_origin)])
async def run_analysis(payload: AnalysisRequest, request: Request, identity: Identity) -> AnalysisDetails:
    async with request.app.state.risk_slots:
        return await run_in_threadpool(create_analysis, request.app.state.engine, identity[0], payload.before, payload.after)


@router.get("/analyses")
def list_analyses(request: Request, identity: Identity, offset: Offset = 0, limit: Limit = 25) -> AnalysisPage:
    return history(request.app.state.engine, identity[0], offset, limit)


@router.get("/analyses/{analysis_id}")
def get_analysis(analysis_id: UUID, request: Request, identity: Identity) -> AnalysisDetails:
    return load_analysis(request.app.state.engine, identity[0], analysis_id)[0]


@router.get("/analyses/{analysis_id}/summary")
def get_summary(analysis_id: UUID, request: Request, identity: Identity) -> RiskSummary:
    return load_analysis(request.app.state.engine, identity[0], analysis_id)[0].summary


@router.get("/analyses/{analysis_id}/features")
def get_features(analysis_id: UUID, request: Request, identity: Identity) -> FeatureVector:
    return load_analysis(request.app.state.engine, identity[0], analysis_id)[0].features


@router.get("/analyses/{analysis_id}/findings")
def findings(analysis_id: UUID, request: Request, identity: Identity, offset: Offset = 0, limit: Limit = 25,
             severity: Severity | None = None, category: Category | None = None,
             search: Annotated[str, Query(max_length=120)] = "") -> FindingPage:
    report = load_analysis(request.app.state.engine, identity[0], analysis_id)[1]
    needle = search.strip().casefold()
    items = [
        item for item in report.findings
        if (not severity or item.severity == severity) and (not category or item.category == category)
        and (not needle or needle in f"{item.subject.name} {item.rule_id} {item.rule_name} {item.description}".casefold())
    ]
    return FindingPage(items=items[offset:offset + limit], total=len(items),
                       next_offset=offset + limit if offset + limit < len(items) else None)


@router.get("/analyses/{analysis_id}/findings/{finding_id}")
def finding(analysis_id: UUID, finding_id: str, request: Request, identity: Identity) -> RiskFinding:
    report = load_analysis(request.app.state.engine, identity[0], analysis_id)[1]
    selected = next((item for item in report.findings if item.id == finding_id), None)
    if selected is None:
        reject("finding_not_found", "Finding not found.", 404)
    return selected


@router.get("/analyses/{analysis_id}/export", response_model=ExportReport)
def export(analysis_id: UUID, request: Request, identity: Identity, response: Response) -> ExportReport:
    details, result = load_analysis(request.app.state.engine, identity[0], analysis_id)
    response.headers["Content-Disposition"] = f'attachment; filename="schemapilot-risk-{analysis_id}.json"'
    return ExportReport(analysis=details, findings=result.findings)
