import logging

from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from .schemas import ErrorDetail, ErrorResponse

logger = logging.getLogger(__name__)


class AuthError(Exception):
    def __init__(self, status: int, code: str, message: str, *, retry_after: int | None = None):
        self.status = status
        self.code = code
        self.message = message
        self.retry_after = retry_after


def error_response(error: AuthError) -> JSONResponse:
    headers = {"Cache-Control": "no-store"}
    if error.retry_after is not None:
        headers["Retry-After"] = str(error.retry_after)
    body = ErrorResponse(detail=ErrorDetail(code=error.code, message=error.message))
    return JSONResponse(body.model_dump(), status_code=error.status, headers=headers)


async def auth_error_handler(request: Request, exc: AuthError) -> JSONResponse:
    return error_response(exc)


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    return error_response(AuthError(422, "invalid_request", "Check the submitted fields and try again."))


async def database_error_handler(request: Request, exc: SQLAlchemyError) -> JSONResponse:
    logger.warning("database_request_failed", extra={"error_type": type(exc).__name__})
    return error_response(AuthError(503, "service_unavailable", "The service is temporarily unavailable. Try again shortly."))
