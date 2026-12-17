from typing import Annotated

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy.orm import Session

from ..settings import Settings
from .errors import AuthError
from .rate_limit import enforce_rate_limit
from .schemas import Credentials, ErrorResponse, Registration, SessionProfile
from .service import current_profile, login_user, register_user, revoke_session


def request_settings(request: Request) -> Settings:
    return request.app.state.settings


SettingsDependency = Annotated[Settings, Depends(request_settings)]
router = APIRouter()
auth_errors = {code: {"model": ErrorResponse} for code in (403, 422, 429, 503)}


def require_origin(request: Request, settings: SettingsDependency) -> None:
    origins = request.headers.getlist("origin")
    if len(origins) != 1 or origins[0] not in settings.allowed_auth_origins:
        raise AuthError(403, "origin_denied", "This request must come from the SchemaPilot site.")


def check_rate(request: Request, settings: Settings, action: str, email: str | None = None) -> None:
    peer = request.client.host if request.client else "unknown"
    enforce_rate_limit(request.app.state.engine, settings.auth_rate_window_seconds, action, peer, email=email)


def cookie_options(settings: Settings) -> dict:
    return {"path": "/", "secure": settings.auth_cookie_secure, "httponly": True, "samesite": "strict"}


def store_session(response: Response, settings: Settings, token: str) -> None:
    response.headers["Cache-Control"] = "no-store"
    response.set_cookie(settings.session_cookie_name, token, max_age=settings.auth_session_seconds, **cookie_options(settings))


@router.post(
    "/auth/register", status_code=201, dependencies=[Depends(require_origin)],
    responses={**auth_errors, 409: {"model": ErrorResponse}}, tags=["auth"],
)
def register(request: Request, response: Response, credentials: Registration, settings: SettingsDependency) -> SessionProfile:
    check_rate(request, settings, "register")
    profile, token = register_user(
        request.app.state.engine, credentials, request.cookies.get(settings.session_cookie_name), settings.auth_session_seconds,
    )
    store_session(response, settings, token)
    return profile


@router.post(
    "/auth/login", dependencies=[Depends(require_origin)],
    responses={**auth_errors, 401: {"model": ErrorResponse}}, tags=["auth"],
)
def login(request: Request, response: Response, credentials: Credentials, settings: SettingsDependency) -> SessionProfile:
    check_rate(request, settings, "login", credentials.email)
    profile, token = login_user(
        request.app.state.engine, credentials, request.cookies.get(settings.session_cookie_name), settings.auth_session_seconds,
    )
    store_session(response, settings, token)
    return profile


@router.post(
    "/auth/logout", status_code=204, dependencies=[Depends(require_origin)],
    responses={code: auth_errors[code] for code in (403, 429, 503)}, tags=["auth"],
)
def logout(request: Request, response: Response, settings: SettingsDependency) -> Response:
    check_rate(request, settings, "logout")
    with Session(request.app.state.engine) as db, db.begin():
        revoke_session(db, request.cookies.get(settings.session_cookie_name))
    response.status_code = 204
    response.headers["Cache-Control"] = "no-store"
    response.delete_cookie(settings.session_cookie_name, **cookie_options(settings))
    return response


@router.get("/users/me", responses={401: {"model": ErrorResponse}, 503: {"model": ErrorResponse}}, tags=["users"])
def me(request: Request, response: Response, settings: SettingsDependency) -> SessionProfile:
    response.headers["Cache-Control"] = "no-store"
    return current_profile(request.app.state.engine, request.cookies.get(settings.session_cookie_name))
