from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from structured_output_gateway.api.auth import _RequireApiKey
from structured_output_gateway.application.discovery import (
    get_schema_version,
    list_callable_schemas,
)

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
    registry = request.app.state.registry
    body = {"schemas": list_callable_schemas(registry)}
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
    rid = _request_id(request)
    registry = request.app.state.registry
    data = get_schema_version(registry, schema_name, schema_version)
    response = JSONResponse(content=data)
    response.headers["X-Request-ID"] = rid
    return response
