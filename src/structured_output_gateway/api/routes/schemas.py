from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from structured_output_gateway.api.auth import _RequireApiKey, is_schema_allowed
from structured_output_gateway.api.errors import build_error_response
from structured_output_gateway.application.discovery import (
    get_schema_version,
    list_callable_schemas,
)
from structured_output_gateway.domain.failures import FailureCode

router = APIRouter(prefix="/v1", tags=["schemas"])

SCHEMAS_AUTH = _RequireApiKey


def _request_id(request: Request) -> str:
    rid = getattr(request.state, "request_id", None)
    if isinstance(rid, str) and rid:
        return rid
    rid = f"req_{uuid.uuid4().hex}"
    request.state.request_id = rid
    return rid


@router.get("/schemas", dependencies=[SCHEMAS_AUTH])
def list_schemas(request: Request) -> JSONResponse:
    rid = _request_id(request)
    settings = getattr(request.app.state, "settings", None)
    allowlist = getattr(settings, "schema_allowlist", {}) if settings is not None else {}
    registry = request.app.state.registry
    raw = list_callable_schemas(registry)
    if allowlist:
        token = getattr(request.state, "api_key", None)
        if isinstance(token, str) and token in allowlist:
            allowed = set(allowlist[token])
            filtered: list[dict[str, object]] = []
            for item in raw:
                name = item.get("name", "")
                versions = [v for v in item.get("versions", []) if f"{name}:{v}" in allowed]
                if versions:
                    filtered.append({**item, "versions": versions})
            raw = filtered
        else:
            raw = []
            return build_error_response(
                request=request,
                failure=__import__(
                    "structured_output_gateway.domain.failures", fromlist=["Failure"]
                ).Failure.from_code(FailureCode.FORBIDDEN),
            )
    body = {"schemas": raw}
    response = JSONResponse(content=body)
    response.headers["X-Request-ID"] = rid
    return response


@router.get(
    "/schemas/{schema_name}/versions/{schema_version}",
    dependencies=[SCHEMAS_AUTH],
)
def get_version(
    schema_name: str,
    schema_version: str,
    request: Request,
    _auth: None = Depends(lambda: None),
) -> JSONResponse:
    if not is_schema_allowed(request, schema_name, schema_version):
        return build_error_response(
            request=request,
            failure=__import__(
                "structured_output_gateway.domain.failures", fromlist=["Failure"]
            ).Failure.from_code(FailureCode.FORBIDDEN),
        )
    rid = _request_id(request)
    registry = request.app.state.registry
    data = get_schema_version(registry, schema_name, schema_version)
    response = JSONResponse(content=data)
    response.headers["X-Request-ID"] = rid
    return response
