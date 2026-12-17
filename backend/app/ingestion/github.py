import asyncio
import base64
import binascii
from datetime import UTC, datetime, timedelta
from hashlib import sha1, sha256
import json
import re
from secrets import token_urlsafe
from urllib.parse import quote, urlencode
from uuid import uuid4

import httpx
from cryptography.fernet import Fernet, InvalidToken
from pydantic import ValidationError
from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from ..models import GitHubGrant
from ..settings import Settings
from .inventory import candidate_kind, discover
from .schemas import GitHubCallback, GitHubImport, GitHubRepository
from .validation import reject, safe_path

API = "https://api.github.com"
WEB = "https://github.com"
REPOSITORY_NAME = re.compile(r"[A-Za-z0-9-]{1,100}/[A-Za-z0-9_.-]{1,100}")
OBJECT_ID = re.compile(r"[a-f0-9]{40}")
LIST_PAGE_SIZE = 100
MAX_INSTALLATIONS = 5
MAX_REPOSITORY_PAGES = 3
MAX_GITHUB_FILES = 40
MAX_TREE_ENTRIES = 5000


def digest(value: str) -> str:
    return sha256(value.encode()).hexdigest()


def cipher(settings: Settings) -> Fernet:
    if not settings.github_configured:
        reject("github_unconfigured", "GitHub imports are not configured on this server.", 503)
    return Fernet(settings.github_token_key.get_secret_value().encode())


def authorization_url(engine, settings: Settings, session_digest: str) -> str:
    encryption = cipher(settings)
    state, verifier = token_urlsafe(32), token_urlsafe(48)
    values = {
        "id": uuid4(), "session_digest": session_digest, "state_digest": digest(state),
        "verifier": encryption.encrypt(verifier.encode()), "state_expires_at": datetime.now(UTC) + timedelta(minutes=10),
        "token": None, "token_expires_at": None,
    }
    with Session(engine) as db, db.begin():
        db.execute(insert(GitHubGrant).values(**values).on_conflict_do_update(
            index_elements=[GitHubGrant.session_digest], set_={k: v for k, v in values.items() if k != "session_digest"},
        ))
    challenge = base64.urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
    return f"{WEB}/login/oauth/authorize?" + urlencode({
        "client_id": settings.github_client_id, "redirect_uri": settings.github_callback_url,
        "state": state, "code_challenge": challenge, "code_challenge_method": "S256", "allow_signup": "false",
    })


def connected_token(engine, settings: Settings, session_digest: str) -> str | None:
    if not settings.github_configured:
        return None
    with Session(engine) as db:
        grant = db.get(GitHubGrant, session_digest)
        if grant is None or grant.token is None or grant.token_expires_at <= datetime.now(UTC):
            return None
        try:
            return cipher(settings).decrypt(grant.token).decode()
        except InvalidToken:
            return None


def disconnect(engine, session_digest: str) -> None:
    with Session(engine) as db, db.begin():
        db.execute(delete(GitHubGrant).where(GitHubGrant.session_digest == session_digest))


def consume_state(engine, settings: Settings, session_digest: str, state: str):
    encryption = cipher(settings)
    with Session(engine) as db, db.begin():
        grant = db.scalar(select(GitHubGrant).where(
            GitHubGrant.session_digest == session_digest, GitHubGrant.state_digest == digest(state),
            GitHubGrant.state_expires_at > datetime.now(UTC), GitHubGrant.verifier.is_not(None),
        ).with_for_update())
        if grant is None:
            reject("github_invalid_state", "This GitHub authorization expired or was already used. Connect again.", 403)
        try:
            verifier = encryption.decrypt(grant.verifier).decode()
        except InvalidToken:
            reject("github_invalid_state", "This GitHub authorization is no longer valid. Connect again.", 403)
        grant.verifier = None
        grant.state_digest = None
        return grant.id, verifier


def store_token(engine, settings: Settings, session_digest: str, grant_id, token: str, seconds: int) -> None:
    with Session(engine) as db, db.begin():
        changed = db.scalar(update(GitHubGrant).where(
            GitHubGrant.session_digest == session_digest, GitHubGrant.id == grant_id,
        ).values(
            token=cipher(settings).encrypt(token.encode()),
            token_expires_at=datetime.now(UTC) + timedelta(seconds=seconds),
        ).returning(GitHubGrant.id))
        if changed is None:
            reject("github_invalid_state", "This GitHub authorization was replaced. Connect again.", 403)


def github_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=8.0, follow_redirects=False, trust_env=False)


async def request_json(client, url: str, *, token: str | None = None, form=None, params=None, max_bytes=1_500_000):
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2026-03-10"} if token else {"Accept": "application/json"}
    headers["Accept-Encoding"] = "identity"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        async with client.stream("POST" if form else "GET", url, headers=headers, data=form, params=params) as response:
            if response.status_code in (403, 429) and (
                response.status_code == 429 or response.headers.get("x-ratelimit-remaining") == "0"
                or "retry-after" in response.headers
            ):
                reject("github_rate_limited", "GitHub is rate limiting requests. Try again later.", 429)
            if response.status_code in (401, 403, 404):
                reject("github_access_denied", "GitHub did not authorize access. Check the App installation and reconnect.", 403)
            if not response.is_success:
                reject("github_unavailable", "GitHub could not complete the request.", 502)
            raw = bytearray()
            async for block in response.aiter_bytes(chunk_size=65536):
                if len(raw) + len(block) > max_bytes:
                    reject("github_response_limit", "The GitHub response exceeds the import limit.", 413)
                raw.extend(block)
    except (httpx.HTTPError, TimeoutError):
        reject("github_unavailable", "GitHub could not complete the request.", 502)
    try:
        data = json.loads(raw)
    except (ValueError, UnicodeError):
        reject("github_invalid_response", "GitHub returned an unsupported response.", 502)
    if not isinstance(data, dict):
        reject("github_invalid_response", "GitHub returned an unsupported response.", 502)
    return data


async def exchange(engine, settings: Settings, session_digest: str, callback: GitHubCallback) -> None:
    grant_id, verifier = await run_in_threadpool(consume_state, engine, settings, session_digest, callback.state)
    async with github_client() as client:
        response = await request_json(client, f"{WEB}/login/oauth/access_token", form={
            "client_id": settings.github_client_id, "client_secret": settings.github_client_secret.get_secret_value(),
            "redirect_uri": settings.github_callback_url, "code": callback.code, "code_verifier": verifier,
        }, max_bytes=16384)
    token = response.get("access_token")
    ttl = response.get("expires_in")
    if (
        response.get("error") or not isinstance(token, str) or not token.startswith("ghu_")
        or not re.fullmatch(r"[A-Za-z0-9_]{5,512}", token) or type(ttl) is not int or ttl < 1
    ):
        reject("github_access_denied", "GitHub did not grant short-lived access. Check the App settings and reconnect.", 403)
    await run_in_threadpool(store_token, engine, settings, session_digest, grant_id, token, min(ttl, 3600))


def list_rows(response: dict, key: str) -> list:
    rows = response.get(key)
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        reject("github_invalid_response", "GitHub returned an unsupported response.", 502)
    return rows


async def available_repositories(client, token: str) -> list[GitHubRepository]:
    installations = list_rows(await request_json(
        client, f"{API}/user/installations", token=token, params={"per_page": MAX_INSTALLATIONS},
    ), "installations")
    repositories = {}
    for installation in installations[:MAX_INSTALLATIONS]:
        installation_id = installation.get("id")
        if type(installation_id) is not int or installation_id < 1:
            reject("github_invalid_response", "GitHub returned an unsupported installation.", 502)
        for page in range(1, MAX_REPOSITORY_PAGES + 1):
            rows = list_rows(await request_json(
                client, f"{API}/user/installations/{installation_id}/repositories",
                token=token, params={"per_page": LIST_PAGE_SIZE, "page": page},
            ), "repositories")
            for row in rows:
                try:
                    repository = GitHubRepository.model_validate(row)
                except ValidationError:
                    reject("github_invalid_response", "GitHub returned unsupported repository metadata.", 502)
                if not REPOSITORY_NAME.fullmatch(repository.full_name) or repository.full_name.split("/")[1] in {".", ".."}:
                    reject("github_invalid_response", "GitHub returned an unsupported repository name.", 502)
                repositories[repository.id] = repository
            if len(rows) < LIST_PAGE_SIZE:
                break
    return sorted(repositories.values(), key=lambda repository: repository.full_name.casefold())


def sha(value) -> str:
    if not isinstance(value, str) or not OBJECT_ID.fullmatch(value):
        reject("github_invalid_response", "GitHub returned an invalid object reference.", 502)
    return value


async def download_repository(settings: Settings, token: str, selection: GitHubImport):
    try:
        async with asyncio.timeout(55):
            return await _download_repository(settings, token, selection)
    except TimeoutError:
        reject("github_unavailable", "GitHub did not finish within the import deadline.", 502)


async def _download_repository(settings: Settings, token: str, selection: GitHubImport):
    async with github_client() as client:
        listed = await available_repositories(client, token)
        repository = next((item for item in listed if item.id == selection.repository_id), None)
        if repository is None:
            reject("github_access_denied", "This repository is outside the connected App's selection.", 403)
        if repository.private and not selection.allow_private:
            reject("private_consent_required", "Confirm authorization before importing a private repository.", 403)
        upstream = f"{API}/repos/{repository.full_name}"
        metadata = await request_json(client, upstream, token=token)
        if metadata.get("id") != repository.id or type(metadata.get("private")) is not bool:
            reject("github_access_denied", "GitHub did not confirm the selected repository.", 403)
        if metadata["private"] and not selection.allow_private:
            reject("private_consent_required", "Confirm authorization before importing a private repository.", 403)
        branch = metadata.get("default_branch")
        if not isinstance(branch, str) or not branch or len(branch) > 256 or branch in {".", ".."}:
            reject("github_invalid_response", "GitHub returned an unsupported default branch.", 502)
        commit = await request_json(client, f"{upstream}/commits/{quote(branch, safe='')}", token=token)
        commit_sha = sha(commit.get("sha"))
        nested = commit.get("commit")
        tree = nested.get("tree") if isinstance(nested, dict) else None
        tree_sha = sha(tree.get("sha") if isinstance(tree, dict) else None)
        listing = await request_json(client, f"{upstream}/git/trees/{tree_sha}", token=token, params={"recursive": 1}, max_bytes=4_000_000)
        rows = list_rows(listing, "tree")
        if listing.get("truncated") is not False or len(rows) > MAX_TREE_ENTRIES:
            reject("github_tree_limit", "The GitHub tree exceeds the supported size.", 413)

        selected = []
        seen = set()
        total = 0
        for row in rows:
            if row.get("type") != "blob" or row.get("mode") != "100644":
                continue
            path = row.get("path")
            if not isinstance(path, str):
                reject("github_invalid_response", "GitHub returned an invalid path.", 502)
            path = safe_path(path)
            kind = candidate_kind(path)
            if kind is None:
                continue
            key = path.casefold()
            if key in seen:
                reject("duplicate_path", "The repository has ambiguous file paths.")
            seen.add(key)
            size = row.get("size")
            if type(size) is not int or size < 0 or size > settings.ingest_max_file_bytes:
                reject("file_too_large", "A selected project file exceeds the per-file limit.", 413)
            total += size
            if total > settings.ingest_max_expanded_bytes or len(selected) >= min(MAX_GITHUB_FILES, settings.ingest_max_entries):
                reject("github_file_limit", "The selected files exceed the GitHub import limits.", 413)
            selected.append((path, kind, size, sha(row.get("sha"))))

        files = []
        for path, kind, size, blob in selected:
            data = await request_json(client, f"{upstream}/git/blobs/{blob}", token=token, max_bytes=2 * size + 4096)
            if data.get("encoding") != "base64" or not isinstance(data.get("content"), str):
                reject("github_invalid_response", "GitHub returned unsupported blob content.", 502)
            try:
                payload = base64.b64decode("".join(data["content"].split()), validate=True)
            except (ValueError, binascii.Error):
                reject("github_invalid_response", "GitHub returned damaged blob content.", 502)
            if len(payload) != size or sha1(f"blob {size}\0".encode() + payload, usedforsecurity=False).hexdigest() != blob:
                reject("github_invalid_response", "GitHub returned inconsistent blob content.", 502)
            source = await run_in_threadpool(discover, path, payload, kind)
            if source is not None:
                files.append(source)
        if not files:
            reject("no_relevant_files", "No supported database-related files were found.")
        return repository.full_name, commit_sha, metadata["private"], files
