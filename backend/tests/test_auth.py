import asyncio
from datetime import UTC, datetime, timedelta
from hashlib import sha256

import httpx
import pytest
from sqlalchemy import func, select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app import main
from app.auth import rate_limit, routes
from app.auth.service import password_hasher
from app.models import AuthRateLimit, User, UserSession
from app.settings import Settings

ORIGIN = "http://127.0.0.1:8080"
AUTH = "/api/v1/auth"
ME = "/api/v1/users/me"
COOKIE = "schemapilot_session"
EMAIL = "engineer@example.com"
PASSWORD = "sample test passphrase"


@pytest.fixture
async def auth_app(anyio_backend, postgres_schema, migrate, monkeypatch):
    migrate("upgrade", "head")
    monkeypatch.setattr(main, "open_engine", lambda settings: postgres_schema)
    app = main.create_app(Settings(auth_cookie_secure=False, auth_origins=ORIGIN))
    async with app.router.lifespan_context(app):
        yield app


@pytest.fixture
async def auth_client(anyio_backend, auth_app):
    transport = httpx.ASGITransport(app=auth_app)
    async with httpx.AsyncClient(transport=transport, base_url=ORIGIN, headers={"Origin": ORIGIN}) as client:
        yield client


async def register(client, email=EMAIL, password=PASSWORD):
    return await client.post(f"{AUTH}/register", json={"email": email, "password": password})


async def login(client, email=EMAIL, password=PASSWORD):
    return await client.post(f"{AUTH}/login", json={"email": email, "password": password})


@pytest.mark.anyio
async def test_registration_creates_account_hash_and_session(auth_client, postgres_schema):
    response = await register(auth_client, "Engineer@EXAMPLE.COM")
    assert response.status_code == 201, response.text
    assert response.headers["Cache-Control"] == "no-store"
    body = response.json()
    assert set(body) == {"id", "email", "expires_at"}
    assert body["email"] == EMAIL
    cookie = response.headers["set-cookie"].lower()
    assert {"httponly", "samesite=strict", "path=/", "max-age=43200"} <= {
        part.strip() for part in cookie.split(";")[1:]
    }
    assert "domain=" not in cookie
    token = auth_client.cookies[COOKIE]
    with Session(postgres_schema) as db:
        account = db.scalar(select(User))
        saved = db.scalar(select(UserSession))
        assert account.password_hash.startswith("$argon2id$")
        assert account.password_hash != PASSWORD
        assert password_hasher.verify(account.password_hash, PASSWORD)
        assert saved.token_digest == sha256(token.encode()).hexdigest()
        assert saved.user_id == account.id
    assert token not in response.text
    assert (await auth_client.get(ME)).json() == body


@pytest.mark.anyio
async def test_invalid_registration_redacts_password_and_rejects_extra_fields(auth_client, caplog):
    for payload in [
        {"email": "invalid", "password": PASSWORD},
        {"email": EMAIL, "password": "private-short"},
        {"email": EMAIL, "password": PASSWORD, "role": "admin"},
        {"email": EMAIL, "password": "x" * 129},
    ]:
        response = await auth_client.post(f"{AUTH}/register", json=payload)
        assert response.status_code == 422, response.text
        assert response.json()["detail"]["code"] == "invalid_request"
        assert response.headers["Cache-Control"] == "no-store"
        assert payload["password"] not in response.text + caplog.text
    malformed = await auth_client.post(
        f"{AUTH}/register", content='{"password":"private-input"', headers={"Content-Type": "application/json"},
    )
    assert malformed.status_code == 422
    assert "private-input" not in malformed.text
    assert (await auth_client.get(ME)).status_code == 401


@pytest.mark.anyio
async def test_concurrent_duplicate_registrations_commit_only_one_account(auth_client, postgres_schema):
    first, duplicate = await asyncio.gather(register(auth_client), register(auth_client, EMAIL.upper()))
    assert sorted([first.status_code, duplicate.status_code]) == [201, 409]
    rejected = first if first.status_code == 409 else duplicate
    assert rejected.json()["detail"]["code"] == "email_taken"
    assert "set-cookie" not in rejected.headers
    assert (await auth_client.get(ME)).json()["email"] == EMAIL
    with Session(postgres_schema) as db:
        assert db.scalar(select(func.count()).select_from(User)) == 1
        assert db.scalar(select(func.count()).select_from(UserSession)) == 1


@pytest.mark.anyio
async def test_login_rotates_cookie_and_returns_same_invalid_credentials_for_unknown_email(auth_client):
    assert (await register(auth_client)).status_code == 201
    old_cookie = auth_client.cookies[COOKIE]
    wrong = await login(auth_client, password="wrong")
    unknown = await login(auth_client, email="unknown@example.com")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    assert "set-cookie" not in wrong.headers
    assert (await login(auth_client, email=EMAIL.upper())).status_code == 200
    assert auth_client.cookies[COOKIE] != old_cookie
    old = await auth_client.get(ME, headers={"Cookie": f"{COOKIE}={old_cookie}"})
    assert old.status_code == 401


@pytest.mark.anyio
async def test_current_user_requires_valid_cookie_and_returns_only_session_owner(auth_client, auth_app):
    anonymous = await auth_client.get(ME)
    assert anonymous.status_code == 401
    assert anonymous.headers["Cache-Control"] == "no-store"
    assert (await auth_client.get(ME, headers={"Cookie": f"{COOKIE}=fake"})).status_code == 401
    assert (await register(auth_client)).status_code == 201
    other_email = "other@example.com"
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=auth_app), base_url=ORIGIN, headers={"Origin": ORIGIN},
    ) as other:
        assert (await register(other, other_email)).status_code == 201
        assert (await other.get(ME)).json()["email"] == other_email
    assert (await auth_client.get(f"{ME}?email={other_email}")).json()["email"] == EMAIL


@pytest.mark.anyio
async def test_expiration_rejects_replay_and_logout_is_idempotent(auth_client, postgres_schema):
    assert (await register(auth_client)).status_code == 201
    with Session(postgres_schema) as db, db.begin():
        db.execute(update(UserSession).values(expires_at=datetime.now(UTC) - timedelta(seconds=1)))
    assert (await auth_client.get(ME)).status_code == 401
    assert (await login(auth_client)).status_code == 200
    active_cookie = auth_client.cookies[COOKIE]
    response = await auth_client.post(f"{AUTH}/logout")
    assert response.status_code == 204
    assert response.content == b""
    assert "Max-Age=0" in response.headers["set-cookie"]
    assert (await auth_client.get(ME, headers={"Cookie": f"{COOKIE}={active_cookie}"})).status_code == 401
    assert (await auth_client.post(f"{AUTH}/logout")).status_code == 204


@pytest.mark.anyio
async def test_cross_origin_mutations_and_preflight_are_denied(auth_client):
    for action in ("register", "login", "logout"):
        response = await auth_client.post(
            f"{AUTH}/{action}", headers={"Origin": "https://other.example.com"},
            json={"email": EMAIL, "password": PASSWORD},
        )
        assert response.status_code == 403
        assert "access-control-allow-origin" not in response.headers

    auth_client.headers.pop("Origin")
    assert (await register(auth_client)).status_code == 403
    preflight = await auth_client.options(
        f"{AUTH}/login", headers={"Origin": "https://other.example.com", "Access-Control-Request-Method": "POST"},
    )
    assert "access-control-allow-origin" not in preflight.headers


@pytest.mark.anyio
async def test_login_rate_limits_normalized_account_and_resets_after_window(auth_client, monkeypatch):
    monkeypatch.setattr(rate_limit, "time", lambda: 1801)
    for attempt in range(rate_limit.ACCOUNT_LOGIN_LIMIT):
        email = EMAIL.upper() if attempt % 2 else EMAIL
        assert (await login(auth_client, email=email)).status_code == 401
    limited = await login(auth_client)
    assert limited.status_code == 429
    assert limited.headers["Retry-After"] == "899"
    assert (await login(auth_client, email="other@example.com")).status_code == 401
    monkeypatch.setattr(rate_limit, "time", lambda: 2701)
    assert (await login(auth_client)).status_code == 401


@pytest.mark.anyio
async def test_peer_rate_limit_is_atomic_across_concurrent_attempts(auth_client, postgres_schema, monkeypatch):
    monkeypatch.setitem(rate_limit.PEER_LIMITS, "register", 2)
    results = await asyncio.gather(*(register(auth_client, f"user{n}@example.com") for n in range(4)))
    assert sorted(result.status_code for result in results) == [201, 201, 429, 429]
    with Session(postgres_schema) as db:
        assert db.scalar(select(func.count()).select_from(User)) == 2
        assert db.scalar(select(AuthRateLimit.hits)) == 2


@pytest.mark.anyio
async def test_database_errors_return_generic_message(auth_client, monkeypatch, caplog):
    def fail(*args):
        raise OperationalError(None, None, Exception("private transport details"))

    monkeypatch.setattr(routes, "login_user", fail)
    response = await login(auth_client)
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "service_unavailable"
    assert "database_request_failed" in caplog.text
    assert "private transport details" not in response.text + caplog.text
    assert PASSWORD not in response.text + caplog.text


@pytest.mark.anyio
async def test_secure_mode_uses_host_prefixed_cookie(postgres_schema, migrate, monkeypatch):
    migrate("upgrade", "head")
    monkeypatch.setattr(main, "open_engine", lambda settings: postgres_schema)
    origin = "https://app.example.com"
    app = main.create_app(Settings(auth_origins=origin, auth_cookie_secure=True))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=origin, headers={"Origin": origin},
        ) as client:
            response = await register(client)
            assert response.status_code == 201
            header = response.headers["set-cookie"]
            assert header.startswith("__Host-schemapilot_session=")
            assert {"Secure", "HttpOnly", "Path=/", "SameSite=strict"} <= {
                part.strip() for part in header.split(";")[1:]
            }
            assert "Domain=" not in header
            assert (await client.get(ME)).status_code == 200
