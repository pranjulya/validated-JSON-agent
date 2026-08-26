from __future__ import annotations

import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware

from structured_output_gateway.api.auth import install_auth_error_handler
from structured_output_gateway.api.errors import install_error_handlers
from structured_output_gateway.api.limits import ConcurrencyLimiter, RateLimiter
from structured_output_gateway.api.routes.generations import router as generations_router
from structured_output_gateway.api.routes.health import router as health_router
from structured_output_gateway.api.routes.schemas import router as schemas_router
from structured_output_gateway.config import Settings, get_settings
from structured_output_gateway.domain.registry import build_default_registry
from structured_output_gateway.infrastructure.observability.logging import JsonLogFormatter


def create_app(
    settings: Settings | None = None,
    registry: object | None = None,
    generation_service: object | None = None,
) -> FastAPI:
    resolved = settings or get_settings()
    if not resolved.api_keys:
        msg = "GATEWAY_API_KEYS must not be empty"
        raise ValueError(msg)
    _PLACEHOLDERS = {"dev-local-key", "changeme", "secret", "test", "password"}
    if resolved.environment == "production":
        for key in resolved.api_keys:
            if key.strip().lower() in _PLACEHOLDERS or len(key.strip()) < 16:
                msg = "GATEWAY_API_KEYS contains placeholder or too-short key in production"
                raise ValueError(msg)
        if not resolved.database_url:
            msg = "GATEWAY_DATABASE_URL must be set in production"
            raise ValueError(msg)
        if not resolved.input_hmac_key:
            msg = "GATEWAY_INPUT_HMAC_KEY must be set in production"
            raise ValueError(msg)
        from structured_output_gateway.api.auth import verify_hmac_key as _verify_hmac_key

        _verify_hmac_key(resolved.input_hmac_key)
        if not resolved.idempotency_encryption_key:
            msg = "IDEMPOTENCY_ENCRYPTION_KEY must be set in production"
            raise ValueError(msg)
        from structured_output_gateway.infrastructure.persistence.crypto import (
            verify_idempotency_encryption_key as _verify_idem_key,
        )

        _verify_idem_key(resolved.idempotency_encryption_key)
    resolved_registry = registry if registry is not None else build_default_registry()
    docs_enabled = resolved.environment != "production"
    app = FastAPI(
        title=resolved.app_name,
        version="0.1.0",
        debug=False,
        docs_url="/docs" if docs_enabled else None,
        redoc_url="/redoc" if docs_enabled else None,
        openapi_url="/openapi.json" if docs_enabled else None,
    )
    app.state.settings = resolved
    app.state.registry = resolved_registry
    if generation_service is not None:
        app.state.generation_service = generation_service
        # Use test-provided repo/persistence or explicit None
        if not hasattr(app.state, "generation_repository"):
            app.state.generation_repository = None
        if not hasattr(app.state, "idempotency_store"):
            app.state.idempotency_store = None
        if not hasattr(app.state, "input_hmac_key"):
            app.state.input_hmac_key = None
        if not hasattr(app.state, "idempotency_encryption_key"):
            app.state.idempotency_encryption_key = None
    elif resolved.database_url:
        from structured_output_gateway.api.auth import verify_hmac_key as _verify_hmac_key2
        from structured_output_gateway.infrastructure.persistence.repository import (
            PostgresGenerationRepository,
        )
        from structured_output_gateway.infrastructure.persistence.session import (
            create_engine_from_url,
            create_session_factory,
        )

        _verify_hmac_key2(resolved.input_hmac_key)
        if resolved.idempotency_encryption_key:
            from structured_output_gateway.infrastructure.persistence.crypto import (
                verify_idempotency_encryption_key as _verify_idem_key2,
            )

            _verify_idem_key2(resolved.idempotency_encryption_key)
            idem_key = __import__("base64").b64decode(resolved.idempotency_encryption_key)
        else:
            idem_key = None
        engine = create_engine_from_url(
            resolved.database_url,
            pool_size=resolved.db_pool_size,
            max_overflow=resolved.db_max_overflow,
            pool_timeout=resolved.db_pool_timeout,
        )
        session_factory = create_session_factory(engine)
        app.state.engine = engine
        app.state.session_factory = session_factory
        app.state.generation_repository = PostgresGenerationRepository(session_factory)
        hmac_key = _verify_hmac_key2(resolved.input_hmac_key)
        app.state.input_hmac_key = hmac_key
        app.state.idempotency_encryption_key = idem_key
        app.state.idempotency_ttl_seconds = resolved.idempotency_ttl_seconds
    else:
        app.state.generation_service = generation_service
        app.state.generation_repository = None
        app.state.input_hmac_key = None
        app.state.idempotency_store = None
        app.state.idempotency_encryption_key = None
    app.state.rate_limiter = RateLimiter(per_minute=resolved.rate_limit_per_minute)
    app.state.concurrency_limiter = ConcurrencyLimiter(max_concurrency=resolved.max_concurrency)
    # CORS is opt-in and secure by default: only mounted when an operator sets
    # GATEWAY_CORS_ORIGINS. Never echo credentials; no wildcard allow.
    if resolved.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=list(resolved.cors_origins),
            allow_methods=["GET", "POST"],
            allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Correlation-ID"],
            allow_credentials=False,
            max_age=600,
        )
    # Logging: JSON formatter on gateway logger
    import logging as _logging

    _handler = _logging.StreamHandler()
    _handler.setFormatter(JsonLogFormatter())
    _gw_logger = _logging.getLogger("structured_output_gateway")
    if not _gw_logger.handlers:
        _gw_logger.addHandler(_handler)
        _gw_logger.setLevel(_logging.INFO)
    # Tracing (OTLP optional)
    try:
        from structured_output_gateway.infrastructure.observability.tracing import (
            setup_tracing as _setup_tracing,
        )

        _setup_tracing()
    except Exception:
        pass
    # Telemetry adapter
    try:
        from structured_output_gateway.infrastructure.observability.adapter import OtelTelemetry

        app.state.telemetry = OtelTelemetry()
    except Exception:
        pass
    install_error_handlers(app)
    install_auth_error_handler(app)

    @app.middleware("http")
    async def _request_id_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
        if not getattr(request.state, "request_id", None):
            request.state.request_id = f"req_{uuid.uuid4().hex}"
        response = await call_next(request)
        rid = getattr(request.state, "request_id", "")
        if rid:
            response.headers.setdefault("X-Request-ID", rid)
        return response

    @app.middleware("http")
    async def _tracing_middleware(request: Request, call_next):  # type: ignore[no-untyped-def]
        from opentelemetry import trace as _trace

        tracer = _trace.get_tracer("structured_output_gateway")
        with tracer.start_as_current_span("http.request") as span:
            span.set_attribute("http.method", request.method)
            span.set_attribute("http.route", "http.request")
            # Try to refine to matched route template after routing if available
            response = await call_next(request)
            received = getattr(response, "status_code", 200)
            span.set_attribute("http.status_code", received)
            # Content-free: never set input/data/body attributes
            # Secure headers
            response.headers.setdefault("X-Content-Type-Options", "nosniff")
            response.headers.setdefault("X-Frame-Options", "DENY")
            response.headers.setdefault("Referrer-Policy", "no-referrer")
            if request.url.path.startswith("/v1/"):
                response.headers.setdefault("Cache-Control", "no-store")
            return response

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> object:
        from fastapi import HTTPException as _HTTPException

        if isinstance(exc, _HTTPException):
            raise exc
        from structured_output_gateway.api.auth import _AuthFailed as _AuthFailed2

        if isinstance(exc, _AuthFailed2):
            raise exc
        import logging as _logging

        _logging.getLogger("structured_output_gateway").error(
            "unhandled", extra={"exc_class": type(exc).__name__}
        )
        from structured_output_gateway.api.errors import build_error_response
        from structured_output_gateway.domain.failures import FailureCode

        return build_error_response(
            request=request,
            failure=__import__(
                "structured_output_gateway.domain.failures", fromlist=["Failure"]
            ).Failure.from_code(FailureCode.INTERNAL_ERROR),
        )

    @app.get("/metrics", include_in_schema=False)
    def _metrics(request: Request):  # type: ignore[no-untyped-def]
        settings = getattr(request.app.state, "settings", None)
        is_prod = getattr(settings, "environment", "local") == "production"
        token = getattr(settings, "metrics_token", "") if settings is not None else ""
        if is_prod:
            if not token:
                from fastapi.responses import JSONResponse as _JR

                return _JR(status_code=404, content={"detail": "Not Found"})
            import hmac as _hmac

            auth = request.headers.get("authorization", "")
            presented = auth[len("Bearer ") :].strip() if auth.startswith("Bearer ") else ""
            if not _hmac.compare_digest(presented, token):
                from fastapi.responses import JSONResponse as _JR2

                return _JR2(
                    status_code=401,
                    content={
                        "error": {
                            "code": "AUTHENTICATION_FAILED",
                            "message": "Authentication failed.",
                            "request_id": getattr(request.state, "request_id", ""),
                            "retryable": False,
                        }
                    },
                )
        from fastapi.responses import Response as _Response

        from structured_output_gateway.infrastructure.observability.metrics import (
            metrics_content_type,
            metrics_text,
        )

        return _Response(content=metrics_text(), media_type=metrics_content_type())

    app.include_router(health_router)
    app.include_router(schemas_router)
    app.include_router(generations_router)
    return app


app = create_app()
