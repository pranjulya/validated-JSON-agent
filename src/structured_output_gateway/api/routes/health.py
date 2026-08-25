from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

router = APIRouter(tags=["health"])


@router.get("/health/live")
def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/ready", include_in_schema=False)
def ready(request: Request) -> JSONResponse:
    settings = getattr(request.app.state, "settings", None)
    registry = getattr(request.app.state, "registry", None)
    if settings is None or registry is None:
        return JSONResponse({"status": "not_ready", "reason": "database"}, status_code=503)
    repo = getattr(request.app.state, "generation_repository", None)
    if repo is not None and hasattr(repo, "ping"):
        try:
            repo.ping()
        except Exception:
            return JSONResponse({"status": "not_ready", "reason": "database"}, status_code=503)
    else:
        if getattr(settings, "environment", "") == "production" and not getattr(
            settings, "database_url", ""
        ):
            return JSONResponse({"status": "not_ready", "reason": "database"}, status_code=503)
    return JSONResponse({"status": "ok"})
