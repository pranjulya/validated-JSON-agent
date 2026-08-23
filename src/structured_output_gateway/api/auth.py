from __future__ import annotations

import hmac
import uuid
from typing import Any

from fastapi import Depends, Header, Request
from fastapi.responses import JSONResponse


def _request_id(request: Request) -> str:
    rid = getattr(request.state, "request_id", None)
    if isinstance(rid, str) and rid:
        return rid
    rid = f"req_{uuid.uuid4().hex}"
    request.state.request_id = rid
    return rid


def _is_allowed(presented: str, allowlist: tuple[str, ...]) -> bool:
    for candidate in allowlist:
        if len(candidate) != len(presented):
            continue
        if hmac.compare_digest(candidate, presented):
            return True
    return False


async def require_api_key(
    request: Request,
    authorization: str | None = Header(default=None),
) -> None:
    settings = getattr(request.app.state, "settings", None)
    api_keys: tuple[str, ...] = getattr(settings, "api_keys", ()) if settings is not None else ()
    token: str | None = None
    if authorization and authorization.startswith("Bearer "):
        token = authorization[len("Bearer ") :].strip()
    if token and _is_allowed(token, api_keys):
        return
    rid = _request_id(request)
    body = {
        "error": {
            "code": "AUTHENTICATION_FAILED",
            "message": "Authentication failed.",
            "request_id": rid,
            "retryable": False,
        }
    }
    response = JSONResponse(status_code=401, content=body)
    response.headers["X-Request-ID"] = rid
    raise _AuthFailed(response)


class _AuthFailed(Exception):
    def __init__(self, response: JSONResponse) -> None:
        super().__init__("authentication failed")
        self.response = response


def install_auth_error_handler(app: Any) -> None:
    @app.exception_handler(_AuthFailed)  # type: ignore[untyped-decorator]
    async def _handle(_request: Request, exc: _AuthFailed) -> JSONResponse:
        return exc.response


_RequireApiKey = Depends(require_api_key)
