from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from starlette.concurrency import run_in_threadpool

from ..auth.routes import require_origin
from ..ingestion.routes import Identity
from ..ingestion.validation import reject
from .compare import compare_schemas
from .history import remember
from .graph import build_graph, traverse
from .schema import (
    ComparisonPage, ComparisonRequest, DependencyGraph, Diagnostic, ExtractionRequest, ExtractionResponse,
    SnapshotDetails, SnapshotPage, Table, Traversal,
)
from .snapshots import create_snapshot, get_pair, get_snapshot, list_snapshots

router = APIRouter(prefix="/schema", tags=["schema intelligence"])
Offset = Annotated[int, Query(ge=0, le=100_000)]
Limit = Annotated[int, Query(ge=1, le=100)]
TableId = Annotated[str, Query(pattern=r"^[a-f0-9]{32}$")]


@router.post("/repositories/{repository_id}/extract", status_code=201, dependencies=[Depends(require_origin)])
async def extract(repository_id: UUID, request: Request, identity: Identity, payload: ExtractionRequest) -> ExtractionResponse:
    async with request.app.state.schema_slots:
        return await run_in_threadpool(create_snapshot, request.app.state.engine, identity[0], repository_id, payload)


@router.get("/snapshots")
def snapshots(request: Request, identity: Identity, repository_id: UUID | None = None,
              offset: Offset = 0, limit: Limit = 25) -> SnapshotPage:
    return list_snapshots(request.app.state.engine, identity[0], repository_id, offset, limit)


@router.get("/snapshots/{snapshot_id}")
def snapshot(snapshot_id: UUID, request: Request, identity: Identity) -> SnapshotDetails:
    return get_snapshot(request.app.state.engine, identity[0], snapshot_id)


@router.get("/snapshots/{snapshot_id}/diagnostics")
def diagnostics(snapshot_id: UUID, request: Request, identity: Identity, offset: Offset = 0, limit: Limit = 50) -> list[Diagnostic]:
    return get_snapshot(request.app.state.engine, identity[0], snapshot_id).document.diagnostics[offset:offset + limit]


@router.get("/snapshots/{snapshot_id}/graph")
def graph(snapshot_id: UUID, request: Request, identity: Identity) -> DependencyGraph:
    document = get_snapshot(request.app.state.engine, identity[0], snapshot_id).document
    return build_graph(document)[0]


@router.get("/snapshots/{snapshot_id}/tables/{table_id}")
def table(snapshot_id: UUID, table_id: str, request: Request, identity: Identity) -> Table:
    selected = get_snapshot(request.app.state.engine, identity[0], snapshot_id).document.tables.get(table_id)
    if selected is None:
        reject("table_not_found", "Table not found in this snapshot.", 404)
    return selected


@router.get("/snapshots/{snapshot_id}/traversal")
def traversal(snapshot_id: UUID, request: Request, identity: Identity,
              origin: TableId, destination: TableId | None = None) -> Traversal:
    return traverse(get_snapshot(request.app.state.engine, identity[0], snapshot_id).document, origin, destination)


@router.post("/comparisons", dependencies=[Depends(require_origin)])
def compare(request: Request, identity: Identity, payload: ComparisonRequest, offset: Offset = 0,
            limit: Limit = 50) -> ComparisonPage:
    before, after = get_pair(request.app.state.engine, identity[0], payload.before, payload.after)
    findings = compare_schemas(before, after)
    if offset == 0:
        remember(request.app.state.engine, identity[0], payload.before, payload.after, len(findings))
    return ComparisonPage(
        total=len(findings), findings=findings[offset:offset + limit],
        next_offset=offset + limit if offset + limit < len(findings) else None,
    )
