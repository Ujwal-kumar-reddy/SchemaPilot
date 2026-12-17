import asyncio
import logging
from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError
from starlette.concurrency import run_in_threadpool

from ..auth.errors import AuthError
from ..auth.rate_limit import enforce_limits
from ..auth.routes import require_origin
from ..ingestion.routes import Identity
from ..ingestion.validation import reject
from . import service
from .evidence import generate_grounded
from .groq import ProviderFailure
from .schema import InvestigationReport, InvestigationRequest, InvestigationSummary, ProviderStatus

router = APIRouter(prefix="/investigations", tags=["evidence-grounded investigations"])
BODY_LIMIT = 2048
logger = logging.getLogger(__name__)


@router.get("/provider")
def provider_status(request: Request, identity: Identity) -> ProviderStatus:
    return request.app.state.investigation_provider.status()


@router.post("/provider/check", dependencies=[Depends(require_origin)])
async def probe_provider(request: Request, identity: Identity) -> ProviderStatus:
    provider = request.app.state.investigation_provider
    if provider.status().configuration == "unconfigured":
        return provider.status()
    await run_in_threadpool(enforce_limits, request.app.state.engine, 60, "investigation_probe",
                            [(str(identity[0]), 4), ("service", 40)])
    return await provider.probe()


@router.get("/analyses/{analysis_id}")
def list_reports(analysis_id: UUID, request: Request, identity: Identity) -> list[InvestigationSummary]:
    return service.history(request.app.state.engine, identity[0], analysis_id)


@router.get("/analyses/{analysis_id}/{report_id}")
def report_details(analysis_id: UUID, report_id: UUID, request: Request, identity: Identity) -> InvestigationReport:
    return service.get_report(request.app.state.engine, identity[0], analysis_id, report_id)


@router.get("/analyses/{analysis_id}/{report_id}/export")
def export_report(analysis_id: UUID, report_id: UUID, request: Request, response: Response, identity: Identity) -> InvestigationReport:
    result = service.get_report(request.app.state.engine, identity[0], analysis_id, report_id)
    response.headers["Content-Disposition"] = f'attachment; filename="investigation-{report_id}.json"'
    return result


async def read_payload(request):
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        reject("investigation_content_type", "Use JSON for investigation requests.", 415)
    body = bytearray()
    try:
        async with asyncio.timeout(4):
            async for chunk in request.stream():
                if len(body) + len(chunk) > BODY_LIMIT:
                    reject("investigation_request_limit", "The investigation request is too large.", 413)
                body.extend(chunk)
    except TimeoutError:
        reject("investigation_request_timeout", "The investigation request body timed out.", 408)
    try:
        return InvestigationRequest.model_validate_json(body)
    except ValidationError:
        reject("invalid_investigation", "Check the investigation request and consent fields.")


@router.post("/analyses/{analysis_id}", status_code=201, dependencies=[Depends(require_origin)], openapi_extra={
    "requestBody": {"required": True, "content": {"application/json": {"schema": InvestigationRequest.model_json_schema()}}},
})
async def investigate(analysis_id: UUID, request: Request, identity: Identity) -> InvestigationReport:
    payload = await read_payload(request)
    if not payload.consent:
        reject("investigation_consent_required", "Explicit consent is required before sending evidence to Groq.", 403)
    consented_at = datetime.now(UTC)
    state = request.app.state
    owner = identity[0]
    provider = state.investigation_provider
    context = None
    validated = False

    async def record_failure():
        if context is None or validated:
            return
        try:
            await run_in_threadpool(service.save_failure, state.engine, owner, analysis_id, payload,
                                    provider.model, consented_at)
        except (AuthError, SQLAlchemyError):
            logger.warning("investigation_failure_history_unavailable")

    try:
        async with asyncio.timeout(30):
            async with state.investigation_slots:
                if provider.status().configuration == "unconfigured":
                    # Preserve resource scoping even when investigators cannot run.
                    await run_in_threadpool(service.history, state.engine, owner, analysis_id)
                    raise ProviderFailure("provider_unconfigured", "Configure a Groq key and model to investigate.")
                context = await run_in_threadpool(
                    service.prepare, state.engine, owner, analysis_id, payload, state.documentation_store,
                    state.ml_registry, state.settings.investigation_per_minute,
                )
                generated = await generate_grounded(provider, context)
                result = service.assemble(generated, context, payload, analysis_id, provider.model, consented_at)
                validated = True
                await run_in_threadpool(service.save, state.engine, owner, result)
                return result
    except ProviderFailure as error:
        await record_failure()
        raise AuthError(error.status, error.code, error.message, retry_after=error.retry_after) from None
    except TimeoutError:
        await record_failure()
        reject("investigation_timeout", "The investigation could not complete before its deadline.", 504)
