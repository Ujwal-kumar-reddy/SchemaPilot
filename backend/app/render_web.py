from os import environ
from pathlib import Path

from fastapi.exception_handlers import http_exception_handler
from starlette.responses import FileResponse
from starlette.staticfiles import StaticFiles


class BuildAssets(StaticFiles):
    async def get_response(self, path, scope):
        result = await super().get_response(path, scope)
        if result.status_code in {200, 206, 304}:
            result.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return result


def mount_render_frontend(app):
    dist = Path(environ.get("FRONTEND_DIST", "/srv/frontend"))
    index = dist / "index.html"
    if not index.is_file():
        raise RuntimeError("The React production build is missing.")
    app.mount("/assets", BuildAssets(directory=dist / "assets"), name="frontend-assets")

    @app.exception_handler(404)
    async def frontend(request, exc):
        path = request.url.path.strip("/")
        if request.method not in {"GET", "HEAD"} or path.split("/", 1)[0] in {"api", "assets"}:
            return await http_exception_handler(request, exc)
        return FileResponse(index, headers={"Cache-Control": "no-cache"})
