import asyncio
from typing import Annotated
from urllib.parse import unquote
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, Response
from starlette.concurrency import run_in_threadpool

from ..auth.routes import SettingsDependency, require_origin
from ..auth.service import current_profile, token_digest
from . import github, repositories
from .archive import inspect_archive
from .inventory import discover
from .schemas import GitHubCallback, GitHubConnection, GitHubImport, GitHubRepository, IngestOptions, InventoryFile, RepositorySummary
from .validation import SQL_MIME, ZIP_MIME, read_upload, reject, upload_name

router = APIRouter(tags=["repositories"])
write_guard = [Depends(require_origin)]


def authenticate(request: Request, response: Response, settings: SettingsDependency) -> tuple[UUID, str]:
    response.headers["Cache-Control"] = "no-store"
    token = request.cookies.get(settings.session_cookie_name)
    profile = current_profile(request.app.state.engine, token)
    return profile.id, token_digest(token)


Identity = Annotated[tuple[UUID, str], Depends(authenticate)]
Filename = Annotated[str, Header(alias="X-Upload-Name", min_length=1, max_length=1800)]


@router.get("/repositories", response_model=list[RepositorySummary])
def list_repositories(request: Request, identity: Identity):
    return repositories.list_repositories(request.app.state.engine, identity[0])


@router.get("/repositories/options")
def options(identity: Identity, settings: SettingsDependency) -> IngestOptions:
    return IngestOptions(sql_bytes=settings.ingest_max_file_bytes, zip_bytes=settings.ingest_max_upload_bytes)


@router.get("/repositories/{repository_id}/files", response_model=list[InventoryFile])
def inventory(repository_id: UUID, request: Request, identity: Identity):
    return repositories.list_files(request.app.state.engine, identity[0], repository_id)


@router.post("/repositories/uploads/{kind}", status_code=201, dependencies=write_guard, response_model=RepositorySummary)
async def upload(request: Request, kind: str, filename: Filename, identity: Identity, settings: SettingsDependency):
    if kind not in {"sql", "zip"}:
        reject("unsupported_upload", "Choose a SQL file or ZIP archive.", 415)
    try:
        filename = upload_name(unquote(filename, errors="strict"), "." + kind)
    except UnicodeError:
        reject("unsafe_path", "The upload filename is not valid UTF-8.")
    async with request.app.state.ingestion_slots:
        try:
            async with asyncio.timeout(60):
                data = await read_upload(
                    request, settings.ingest_max_file_bytes if kind == "sql" else settings.ingest_max_upload_bytes,
                    SQL_MIME if kind == "sql" else ZIP_MIME,
                )
        except TimeoutError:
            reject("upload_timed_out", "The upload did not finish in time.", 408)
        if kind == "sql":
            files = [await run_in_threadpool(discover, filename, data, "sql")]
        else:
            files = await run_in_threadpool(inspect_archive, data, settings)
        return await run_in_threadpool(
            repositories.save_repository, request.app.state.engine, settings, identity[0],
            filename, kind, files,
        )


@router.delete("/repositories/{repository_id}", status_code=204, dependencies=write_guard)
def delete_repository(repository_id: UUID, request: Request, identity: Identity):
    repositories.delete_repository(request.app.state.engine, identity[0], repository_id)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.get("/github/connection")
def connection(request: Request, identity: Identity, settings: SettingsDependency) -> GitHubConnection:
    return GitHubConnection(configured=settings.github_configured, connected=bool(
        github.connected_token(request.app.state.engine, settings, identity[1]),
    ))


@router.post("/github/connection", dependencies=write_guard)
def connect(request: Request, identity: Identity, settings: SettingsDependency) -> dict[str, str]:
    return {"authorization_url": github.authorization_url(request.app.state.engine, settings, identity[1])}


@router.post("/github/connection/complete", dependencies=write_guard)
async def complete(request: Request, identity: Identity, settings: SettingsDependency, payload: GitHubCallback) -> GitHubConnection:
    async with request.app.state.ingestion_slots:
        await github.exchange(request.app.state.engine, settings, identity[1], payload)
    return GitHubConnection(configured=True, connected=True)


@router.delete("/github/connection", status_code=204, dependencies=write_guard)
def disconnect(request: Request, identity: Identity):
    github.disconnect(request.app.state.engine, identity[1])
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


async def token_for(request: Request, settings: SettingsDependency, identity: Identity) -> str:
    token = await run_in_threadpool(github.connected_token, request.app.state.engine, settings, identity[1])
    if not token:
        reject("github_not_connected", "Connect your GitHub account to continue.", 409)
    return token


GitHubToken = Annotated[str, Depends(token_for)]


@router.get("/github/repositories", response_model=list[GitHubRepository])
async def github_repositories(request: Request, token: GitHubToken):
    try:
        async with request.app.state.ingestion_slots, asyncio.timeout(30), github.github_client() as client:
            return await github.available_repositories(client, token)
    except TimeoutError:
        reject("github_unavailable", "GitHub did not finish listing repositories in time.", 502)


@router.post("/repositories/github", status_code=201, dependencies=write_guard, response_model=RepositorySummary)
async def import_github(request: Request, identity: Identity, settings: SettingsDependency, payload: GitHubImport, token: GitHubToken):
    async with request.app.state.ingestion_slots:
        name, commit, private, files = await github.download_repository(settings, token, payload)
        return await run_in_threadpool(
            repositories.save_repository, request.app.state.engine, settings, identity[0],
            name, "github", files, github_full_name=name, github_commit=commit, github_private=private,
        )
