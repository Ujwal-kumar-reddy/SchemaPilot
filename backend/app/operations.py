import json
import logging
from time import monotonic
from uuid import uuid4

from starlette.datastructures import MutableHeaders
from starlette.responses import JSONResponse

logger = logging.getLogger("uvicorn.error")
SECURE_BROWSER_HEADERS = {
    "Strict-Transport-Security": "max-age=31536000",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
        "font-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
    ),
}


class ProductionRequests:
    """Log route templates only. Keep query strings, parameters and credentials out of logs."""

    def __init__(self, app, browser_headers=False):
        self.app = app
        self.browser_headers = browser_headers

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = uuid4().hex
        start = monotonic()
        status = None
        error_type = None
        complete = False

        async def send_response(message):
            nonlocal status, complete
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                headers["X-Content-Type-Options"] = "nosniff"
                headers.setdefault("Cache-Control", "no-store")
                if self.browser_headers:
                    for name, value in SECURE_BROWSER_HEADERS.items():
                        headers[name] = value
            await send(message)
            if message["type"] == "http.response.body" and not message.get("more_body"):
                complete = True

        try:
            await self.app(scope, receive, send_response)
        except Exception as exc:
            error_type = type(exc).__name__
            if status is None:
                response = JSONResponse(
                    {"detail": {"code": "internal_error", "message": "The service could not complete the request."}},
                    status_code=500,
                )
                await response(scope, receive, send_response)
            elif not complete:
                raise RuntimeError("Response stopped before completion") from None
        finally:
            route = getattr(scope.get("route"), "path", None)
            event = {"event": "http_request", "request_id": request_id, "route": route,
                     "status": status, "duration_ms": round((monotonic() - start) * 1000, 2)}
            if error_type:
                event["error_type"] = error_type
            logger.log(logging.ERROR if error_type else logging.INFO, json.dumps(event, separators=(",", ":")))
