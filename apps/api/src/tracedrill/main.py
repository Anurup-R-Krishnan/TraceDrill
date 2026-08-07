from __future__ import annotations

from tracedrill.observability.setup import configure_observability

configure_observability()

import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from opentelemetry.trace import SpanKind, Status, StatusCode

from tracedrill.api import certification, demo, health, investigations, live_certification, runs, scenarios
from tracedrill.infrastructure.db import initialize_database
from tracedrill.observability.logging import get_logger, log_event
from tracedrill.observability.spans import operation_span
from tracedrill.settings import get_settings

settings = get_settings()
logger = get_logger(__name__)

@asynccontextmanager
async def lifespan(_: FastAPI):
    initialize_database()
    yield


app = FastAPI(
    title="TraceDrill API",
    description="Deterministic AI-agent reliability drills with OpenTelemetry and SigNoz",
    version=settings.service_version,
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "Idempotency-Key"],
)


@app.middleware("http")
async def telemetry_middleware(request: Request, call_next):
    started = time.perf_counter()
    span_name = f"{request.method} {request.url.path}"
    with operation_span(
        span_name,
        kind=SpanKind.SERVER,
        attributes={
            "http.request.method": request.method,
            "url.path": request.url.path,
            "server.address": request.url.hostname or "localhost",
            "server.port": request.url.port or 80,
        },
    ) as span:
        try:
            response = await call_next(request)
            span.set_attribute("http.response.status_code", response.status_code)
            if response.status_code >= 500:
                span.set_status(Status(StatusCode.ERROR, f"HTTP {response.status_code}"))
            return response
        except Exception as exc:
            span.record_exception(exc)
            span.set_attribute("error.type", type(exc).__name__)
            span.set_status(Status(StatusCode.ERROR, "request failed"))
            log_event(
                logger,
                logging.ERROR,
                "http_request_failed",
                "Unhandled request error",
                path=request.url.path,
                method=request.method,
                error_type=type(exc).__name__,
            )
            return JSONResponse(status_code=500, content={"detail": "internal server error"})
        finally:
            span.set_attribute("tracedrill.http.duration_ms", (time.perf_counter() - started) * 1000)


app.include_router(health.router)
app.include_router(scenarios.router)
app.include_router(runs.router)
app.include_router(investigations.router)
app.include_router(demo.router)
app.include_router(certification.router)
app.include_router(live_certification.router)


@app.get("/")
def root() -> dict[str, str]:
    return {"name": "TraceDrill", "docs": "/docs", "health": "/api/health"}
