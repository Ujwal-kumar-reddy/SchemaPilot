from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request

from ..auth.rate_limit import enforce_limits
from ..auth.routes import require_origin
from ..ingestion.routes import Identity
from ..risk.schema import Severity
from . import reports
from .analytics import analytics
from .demo import demo_project

router = APIRouter(tags=["workspace analytics and reports"])
Format = Literal["pdf", "json", "csv"]
Kind = Literal["repository", "snapshot", "comparison", "assessment", "migration", "validated", "sandbox", "investigation"]


@router.get("/workspace/analytics")
def overview(request: Request, identity: Identity, days: Annotated[int, Query(ge=0, le=90)] = 0,
             repository: UUID | None = None, severity: Severity | None = None, include_demo: bool = False,
             kind: Kind | None = None, offset: Annotated[int, Query(ge=0, le=20000)] = 0):
    return analytics(request.app.state.engine, identity[0], days, repository, severity, include_demo, kind, offset)


@router.post("/workspace/demo", dependencies=[Depends(require_origin)])
def install_demo(request: Request, identity: Identity):
    return demo_project(request.app.state.engine, identity[0])


def report_limit(request, identity):
    enforce_limits(request.app.state.engine, 60, "workspace_reports", [(str(identity[0]), 30)])


@router.get("/reports/schema")
def schema_report(before: UUID, after: UUID, format: Format, request: Request, identity: Identity):
    report_limit(request, identity)
    return reports.download(reports.comparison(request.app.state.engine, identity[0], before, after), format)


@router.get("/reports/risk/{analysis_id}")
def risk_report(analysis_id: UUID, format: Format, request: Request, identity: Identity):
    report_limit(request, identity)
    return reports.download(reports.risk(request.app.state.engine, identity[0], analysis_id), format)


@router.get("/reports/ml")
def ml_report(format: Format, request: Request, identity: Identity):
    report_limit(request, identity)
    return reports.download(reports.research(), format)


@router.get("/workspace/research")
def research_artifacts(identity: Identity):
    return reports.load_research()


@router.get("/reports/investigation/{analysis_id}/{report_id}")
def investigation_report(analysis_id: UUID, report_id: UUID, format: Format, request: Request, identity: Identity):
    report_limit(request, identity)
    return reports.download(reports.investigation(request.app.state.engine, identity[0], analysis_id, report_id), format)


@router.get("/reports/migration/{draft_id}")
def migration_report(draft_id: UUID, format: Format, request: Request, identity: Identity,
                     version: Annotated[int, Query(ge=1, le=30)]):
    report_limit(request, identity)
    return reports.download(reports.migration(request.app.state.engine, identity[0], draft_id, version), format)
