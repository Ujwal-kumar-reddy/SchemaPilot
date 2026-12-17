import json
import logging
from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel
from sqlalchemy.exc import SQLAlchemyError

from .database import SchemaNotReady, check_migration_heads, probe_database

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/health", tags=["health"])


class Liveness(BaseModel):
    status: Literal["ok"] = "ok"


class Readiness(BaseModel):
    status: Literal["ok", "unavailable"]
    database: Literal["ok", "unavailable"]


def check_database(request: Request) -> None:
    if request.app.state.settings.production:
        check_migration_heads(request.app.state.engine, request.app.state.migration_heads)
    else:
        probe_database(request.app.state.engine)


@router.get("/live")
def live(response: Response) -> Liveness:
    response.headers["Cache-Control"] = "no-store"
    return Liveness()


@router.get("/ready", responses={503: {"model": Readiness}})
def ready(request: Request, response: Response) -> Readiness:
    response.headers["Cache-Control"] = "no-store"
    try:
        check_database(request)
    except (SQLAlchemyError, SchemaNotReady) as exc:
        logger.warning(json.dumps({
            "event": "database_readiness_failed",
            "error_type": type(exc).__name__,
        }))
        response.status_code = 503
        return Readiness(status="unavailable", database="unavailable")
    return Readiness(status="ok", database="ok")
