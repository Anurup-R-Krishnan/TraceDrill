from __future__ import annotations

import logging
import threading

from opentelemetry import metrics, trace
from opentelemetry._logs import set_logger_provider
from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor, ConsoleLogExporter
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import ConsoleMetricExporter, PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter

from tracedrill.observability.logging import JsonFormatter
from tracedrill.settings import get_settings

_configured = False
_lock = threading.Lock()


def _resource() -> Resource:
    settings = get_settings()
    return Resource.create(
        {
            "service.name": "tracedrill-api",
            "service.version": settings.service_version,
            "deployment.environment.name": settings.environment,
        }
    )


def configure_observability() -> None:
    global _configured
    with _lock:
        if _configured:
            return
        settings = get_settings()
        resource = _resource()
        mode = settings.otel_exporter.lower()

        tracer_provider = TracerProvider(resource=resource)
        if mode == "otlp":
            tracer_provider.add_span_processor(
                BatchSpanProcessor(
                    OTLPSpanExporter(endpoint=f"{settings.otlp_endpoint.rstrip('/')}/v1/traces")
                )
            )
        elif mode == "console":
            tracer_provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
        trace.set_tracer_provider(tracer_provider)

        if mode == "otlp":
            metric_reader = PeriodicExportingMetricReader(
                OTLPMetricExporter(endpoint=f"{settings.otlp_endpoint.rstrip('/')}/v1/metrics"),
                export_interval_millis=5_000,
            )
            metrics.set_meter_provider(MeterProvider(resource=resource, metric_readers=[metric_reader]))
        elif mode == "console":
            metric_reader = PeriodicExportingMetricReader(ConsoleMetricExporter(), export_interval_millis=5_000)
            metrics.set_meter_provider(MeterProvider(resource=resource, metric_readers=[metric_reader]))

        logger_provider = LoggerProvider(resource=resource)
        if mode == "otlp":
            logger_provider.add_log_record_processor(
                BatchLogRecordProcessor(
                    OTLPLogExporter(endpoint=f"{settings.otlp_endpoint.rstrip('/')}/v1/logs")
                )
            )
        elif mode == "console":
            logger_provider.add_log_record_processor(BatchLogRecordProcessor(ConsoleLogExporter()))
        set_logger_provider(logger_provider)

        root_logger = logging.getLogger()
        root_logger.handlers.clear()
        root_logger.setLevel(getattr(logging, settings.log_level.upper(), logging.INFO))

        console_handler = logging.StreamHandler()
        console_handler.setFormatter(JsonFormatter())
        root_logger.addHandler(console_handler)
        if mode in {"otlp", "console"}:
            root_logger.addHandler(LoggingHandler(level=logging.NOTSET, logger_provider=logger_provider))

        logging.getLogger("httpx").setLevel(logging.WARNING)
        logging.getLogger("uvicorn.access").setLevel(logging.WARNING)
        _configured = True


def force_flush_observability(timeout_millis: int = 10_000) -> bool:
    """Flush trace, metric and log providers before querying SigNoz for evidence."""
    success = True
    providers = [trace.get_tracer_provider(), metrics.get_meter_provider()]
    try:
        from opentelemetry._logs import get_logger_provider

        providers.append(get_logger_provider())
    except ImportError:
        pass
    for provider in providers:
        flush = getattr(provider, "force_flush", None)
        if callable(flush):
            try:
                result = flush(timeout_millis=timeout_millis)
                if result is False:
                    success = False
            except TypeError:
                try:
                    result = flush(timeout_millis)
                    if result is False:
                        success = False
                except Exception:
                    success = False
            except Exception:
                success = False
    return success
