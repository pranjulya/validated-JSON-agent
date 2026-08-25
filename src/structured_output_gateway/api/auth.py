from __future__ import annotations

import base64
import hashlib
import hmac
import uuid
from typing import Any

from fastapi import Depends, Header, Request
from fastapi.responses import JSONResponse

from structured_output_gateway.api.errors import build_error_response
from structured_output_gateway.domain.failures import Failure, FailureCode


def client_id_from_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def verify_hmac_key(key_b64: str) -> bytes:
    raw = base64.b64decode(key_b64, validate=True)
    if len(raw) < 32:
        msg = "GATEWAY_INPUT_HMAC_KEY must decode to at least 32 bytes"
        raise ValueError(msg)
    return raw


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
        request.state.api_key = token
        return
    _request_id(request)
    response = build_error_response(
        request=request,
        failure=Failure.from_code(FailureCode.AUTHENTICATION_FAILED),
    )
    raise _AuthFailed(response)


def is_schema_allowed(request: Request, schema_name: str, schema_version: str) -> bool:
    settings = getattr(request.app.state, "settings", None)
    allowlist = getattr(settings, "schema_allowlist", {}) if settings is not None else {}
    if not allowlist:
        return True
    token = getattr(request.state, "api_key", None)
    if not isinstance(token, str) or not token:
        # Try to recover token from header if middleware order hid it
        auth = request.headers.get("authorization", "")
        if auth.startswith("Bearer "):
            token = auth[len("Bearer ") :].strip()
    if not isinstance(token, str) or not token:
        return False
    allowed = allowlist.get(token)
    if allowed is None:
        return False
    key = f"{schema_name}:{schema_version}"
    return key in set(allowed)


class _AuthFailed(Exception):
    def __init__(self, response: JSONResponse) -> None:
        super().__init__("authentication failed")
        self.response = response


def install_auth_error_handler(app: Any) -> None:
    @app.exception_handler(_AuthFailed)  # type: ignore[untyped-decorator]
    async def _handle(_request: Request, exc: _AuthFailed) -> JSONResponse:
        return exc.response


_RequireApiKey = Depends(require_api_key)
