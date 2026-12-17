import asyncio
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import ValidationError
from starlette.concurrency import run_in_threadpool

from ..auth.routes import require_origin
from ..ingestion.routes import Identity
from ..ingestion.validation import reject
from . import service
from .schema import (
    Check, CreateDraft, DraftDetail, DraftSummary, EditDraft, ReviewRequest, SandboxReport, SandboxRequest,
    ValidationReport, VersionRequest,
)

router = APIRouter(prefix="/migrations", tags=["migration draft workspace"])
WRITE = [Depends(require_origin)]
Version = Annotated[int, Query(ge=1, le=service.MAX_VERSIONS)]


async def payload(request, schema, limit=2048):
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        reject("draft_content_type", "Use JSON for this migration request.", 415)
    body = bytearray()
    try:
        async with asyncio.timeout(4):
            async for chunk in request.stream():
                if len(body) + len(chunk) > limit:
                    reject("draft_body_limit", "The migration request exceeds its byte limit.", 413)
                body.extend(chunk)
    except TimeoutError:
        reject("draft_request_timeout", "The migration request body timed out.", 408)
    try:
        return schema.model_validate_json(body)
    except ValidationError:
        reject("invalid_draft", "Check the migration request fields.")


def request_schema(model):
    return {"requestBody": {"required": True, "content": {"application/json": {"schema": model.model_json_schema()}}}}


@router.get("/analyses/{analysis_id}")
def drafts(analysis_id: UUID, request: Request, identity: Identity) -> list[DraftSummary]:
    return service.draft_list(request.app.state.engine, identity[0], analysis_id)


@router.post("/drafts", dependencies=WRITE, status_code=201, openapi_extra=request_schema(CreateDraft))
async def create(request: Request, identity: Identity) -> DraftDetail:
    data = await payload(request, CreateDraft)
    state = request.app.state
    id_ = await run_in_threadpool(service.make_draft, state.engine, identity[0], data.analysis_id)
    return await run_in_threadpool(service.details, state.engine, identity[0], id_, None, state.migration_sandbox)


@router.get("/drafts/{draft_id}")
def get(draft_id: UUID, request: Request, identity: Identity, version: Version | None = None) -> DraftDetail:
    state = request.app.state
    return service.details(state.engine, identity[0], draft_id, version, state.migration_sandbox)


@router.post("/drafts/{draft_id}/versions", dependencies=WRITE, status_code=201, openapi_extra=request_schema(EditDraft))
async def edit(draft_id: UUID, request: Request, identity: Identity) -> DraftDetail:
    data = await payload(request, EditDraft, 160_000)
    state = request.app.state
    number = await run_in_threadpool(service.edit, state.engine, identity[0], draft_id, data)
    return await run_in_threadpool(service.details, state.engine, identity[0], draft_id, number, state.migration_sandbox)


@router.post("/drafts/{draft_id}/rollback", dependencies=WRITE, openapi_extra=request_schema(VersionRequest))
async def rollback(draft_id: UUID, request: Request, identity: Identity) -> DraftDetail:
    data = await payload(request, VersionRequest)
    state = request.app.state
    await run_in_threadpool(service.regenerate_rollback, state.engine, identity[0], draft_id, data.version)
    return await run_in_threadpool(service.details, state.engine, identity[0], draft_id, data.version, state.migration_sandbox)


@router.post("/drafts/{draft_id}/review", dependencies=WRITE, openapi_extra=request_schema(ReviewRequest))
async def review(draft_id: UUID, request: Request, identity: Identity) -> DraftDetail:
    data = await payload(request, ReviewRequest)
    state = request.app.state
    await run_in_threadpool(service.review, state.engine, identity[0], draft_id, data)
    return await run_in_threadpool(service.details, state.engine, identity[0], draft_id, None, state.migration_sandbox)


@router.post("/drafts/{draft_id}/validate", dependencies=WRITE, openapi_extra=request_schema(VersionRequest))
async def validate(draft_id: UUID, request: Request, identity: Identity) -> ValidationReport:
    data = await payload(request, VersionRequest)
    return await run_in_threadpool(service.static_validate, request.app.state.engine, identity[0], draft_id, data)


@router.get("/drafts/{draft_id}/tests")
def tests(draft_id: UUID, version: Version, request: Request, identity: Identity) -> list[Check]:
    return service.test_results(request.app.state.engine, identity[0], draft_id, version)


@router.post("/drafts/{draft_id}/sandbox", dependencies=WRITE, openapi_extra=request_schema(SandboxRequest))
async def sandbox(draft_id: UUID, request: Request, identity: Identity) -> SandboxReport:
    data = await payload(request, SandboxRequest)
    state = request.app.state
    return await run_in_threadpool(service.run_sandbox, state.engine, identity[0], draft_id, data, state.migration_sandbox)


@router.post("/drafts/{draft_id}/export/{direction}", dependencies=WRITE, openapi_extra=request_schema(VersionRequest))
async def export(draft_id: UUID, direction: Literal["forward", "rollback"], request: Request, identity: Identity):
    data = await payload(request, VersionRequest)
    sql = await run_in_threadpool(service.export, request.app.state.engine, identity[0], draft_id, data.version, direction)
    return Response(content=sql, media_type="text/plain", headers={
        "Cache-Control": "no-store", "Content-Disposition": f'attachment; filename="migration-{data.version}-{direction}.sql"',
    })
