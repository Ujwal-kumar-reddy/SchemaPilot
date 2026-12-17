from base64 import b64encode, urlsafe_b64encode
from hashlib import sha1, sha256
from urllib.parse import parse_qs, urlsplit

from cryptography.fernet import Fernet
import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import main
from app.ingestion import github
from app.models import GitHubGrant
from app.settings import Settings

from test_ingestion import ORIGIN, SQL, client

ROOT = "/api/v1/github"
TOKEN = "ghu_fixture_server_side"
COMMIT = "a" * 40
TREE = "b" * 40
BLOB = sha1(f"blob {len(SQL)}\0".encode() + SQL, usedforsecurity=False).hexdigest()
REPOSITORY = {"id": 42, "full_name": "project/database", "private": True}


@pytest.fixture
async def github_app(postgres_schema, migrate, monkeypatch, anyio_backend):
    migrate("upgrade", "head")
    monkeypatch.setattr(main, "open_engine", lambda _: postgres_schema)
    config = Settings(
        auth_cookie_secure=False, auth_origins=ORIGIN, github_client_id="client_fixture",
        github_client_secret="secret_fixture", github_callback_url=f"{ORIGIN}/github/callback",
        github_token_key=Fernet.generate_key().decode(),
    )
    app = main.create_app(config)
    async with app.router.lifespan_context(app):
        yield app


@pytest.fixture
def provider(monkeypatch):
    calls = []
    fixture = {"challenge": None, "denied": False, "private": True}

    def serve(request):
        calls.append((request.url.host, request.url.path))
        path = request.url.path
        if path == "/login/oauth/access_token":
            assert request.url.host == "github.com"
            values = parse_qs(request.content.decode())
            verifier = values["code_verifier"][0]
            actual = urlsafe_b64encode(sha256(verifier.encode()).digest()).decode().rstrip("=")
            assert actual == fixture["challenge"]
            assert values["client_secret"] == ["secret_fixture"]
            if fixture["denied"]:
                return httpx.Response(200, json={"error": "bad_verification_code"})
            return httpx.Response(200, json={"access_token": TOKEN, "expires_in": 28800})
        assert request.url.host == "api.github.com"
        assert request.headers["Authorization"] == f"Bearer {TOKEN}"
        if path == "/user/installations":
            data = {"installations": [{"id": 90}]}
        elif path == "/user/installations/90/repositories":
            data = {"repositories": [{**REPOSITORY, "private": fixture["private"]}]}
        elif path == "/repos/project/database":
            data = {"id": 42, "private": True, "default_branch": "main"}
        elif path.endswith("/commits/main"):
            data = {"sha": COMMIT, "commit": {"tree": {"sha": TREE}}}
        elif path.endswith(f"/git/trees/{TREE}"):
            data = {"truncated": False, "tree": [
                {"path": "schema.sql", "type": "blob", "mode": "100644", "size": len(SQL), "sha": BLOB},
                {"path": ".env", "type": "blob", "mode": "100644", "size": len(SQL), "sha": BLOB},
                {"path": "link.sql", "type": "blob", "mode": "120000", "size": len(SQL), "sha": BLOB},
            ]}
        elif path.endswith(f"/git/blobs/{BLOB}"):
            data = {"encoding": "base64", "content": b64encode(SQL).decode()}
        else:
            pytest.fail(f"Unexpected GitHub request path: {path}")
        return httpx.Response(200, json=data)

    monkeypatch.setattr(github, "github_client", lambda: httpx.AsyncClient(transport=httpx.MockTransport(serve)))
    return fixture, calls


async def oauth_start(browser, fixture):
    start = await browser.post(f"{ROOT}/connection")
    url = urlsplit(start.json()["authorization_url"])
    assert (url.scheme, url.hostname, url.path) == ("https", "github.com", "/login/oauth/authorize")
    query = parse_qs(url.query)
    assert "scope" not in query and query["code_challenge_method"] == ["S256"]
    fixture["challenge"] = query["code_challenge"][0]
    return {"state": query["state"][0], "code": "fixture-code"}


@pytest.mark.anyio
async def test_oauth_is_session_bound_consumed_and_tokens_are_encrypted(github_app, provider, postgres_schema):
    fixture, calls = provider
    async with client(github_app, "owner@example.com") as owner, client(github_app, "other@example.com") as other:
        payload = await oauth_start(owner, fixture)
        assert (await other.post(f"{ROOT}/connection/complete", json=payload)).status_code == 403
        assert calls == []
        completed = await owner.post(f"{ROOT}/connection/complete", json=payload)
        assert completed.json() == {"configured": True, "connected": True}
        assert TOKEN not in completed.text
        assert (await owner.post(f"{ROOT}/connection/complete", json=payload)).status_code == 403
        assert (await other.get(f"{ROOT}/repositories")).status_code == 409
        with Session(postgres_schema) as db:
            grant = db.scalar(select(GitHubGrant))
            assert TOKEN.encode() not in grant.token
            assert grant.verifier is None and grant.state_digest is None
        assert (await owner.post("/api/v1/auth/logout")).status_code == 204
    with Session(postgres_schema) as db:
        assert db.scalar(select(GitHubGrant)) is None


@pytest.mark.anyio
async def test_denied_github_authorization_does_not_connect(github_app, provider):
    fixture, _ = provider
    fixture["denied"] = True
    async with client(github_app, "owner@example.com") as owner:
        payload = await oauth_start(owner, fixture)
        response = await owner.post(f"{ROOT}/connection/complete", json=payload)
        assert response.status_code == 403
        assert (await owner.get(f"{ROOT}/connection")).json()["connected"] is False


@pytest.mark.anyio
async def test_private_import_requires_explicit_consent_and_current_installation_access(github_app, provider):
    fixture, calls = provider
    async with client(github_app, "owner@example.com") as owner:
        payload = await oauth_start(owner, fixture)
        assert (await owner.post(f"{ROOT}/connection/complete", json=payload)).status_code == 200
        assert (await owner.get(f"{ROOT}/repositories")).json() == [REPOSITORY]
        endpoint = "/api/v1/repositories/github"
        assert (await owner.post(endpoint, json={"repository_id": 99, "allow_private": True})).status_code == 403
        denied = await owner.post(endpoint, json={"repository_id": 42})
        assert denied.status_code == 403 and denied.json()["detail"]["code"] == "private_consent_required"
        assert not any(path.startswith("/repos/") for _, path in calls)
        fixture["private"] = False
        denied = await owner.post(endpoint, json={"repository_id": 42})
        assert denied.json()["detail"]["code"] == "private_consent_required"
        assert not any("/commits/" in path for _, path in calls)
        imported = await owner.post(endpoint, json={"repository_id": 42, "allow_private": True})
        assert imported.status_code == 201, imported.text
        repo = imported.json()
        assert repo["github_commit"] == COMMIT and repo["github_private"] is True
        files = (await owner.get(f"/api/v1/repositories/{repo['id']}/files")).json()
        assert [file["path"] for file in files] == ["schema.sql"]
        assert sum("/git/blobs/" in path for _, path in calls) == 1
        assert (await owner.delete(f"{ROOT}/connection")).status_code == 204
        assert (await owner.get(f"{ROOT}/repositories")).status_code == 409
