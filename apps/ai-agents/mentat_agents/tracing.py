"""Optional OTLP tracing scoped to a single draft and its DSPy calls."""

import json
from contextlib import contextmanager
from functools import cache

import dspy
from dspy.utils.callback import BaseCallback

from mentat_agents.config import get_settings


@cache
def provider():
    settings = get_settings()
    if settings.otel_sdk_disabled or not settings.otel_exporter_otlp_endpoint:
        return None
    try:
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
    except ImportError:
        return None

    resource = Resource.create({"service.name": settings.otel_service_name})
    provider = TracerProvider(resource=resource)
    endpoint = settings.otel_exporter_otlp_endpoint.rstrip("/") + "/v1/traces"
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=endpoint)))
    return provider


class LMCallback(BaseCallback):
    def __init__(self, tracer):
        self.tracer = tracer
        self.calls = {}

    def on_lm_start(self, call_id, instance, inputs):
        from opentelemetry.trace import SpanKind

        span = self.tracer.start_span(
            f"chat {instance.model}",
            kind=SpanKind.CLIENT,
            attributes={"gen_ai.operation.name": "chat", "gen_ai.request.model": instance.model},
        )
        self.calls[call_id] = span, instance

    def on_lm_end(self, call_id, outputs, exception=None):
        from opentelemetry.trace import StatusCode

        span, lm = self.calls.pop(call_id)
        try:
            if exception is not None:
                span.set_status(StatusCode.ERROR)
                return
            # DSPy records the completed synchronous call before invoking callbacks.
            if lm.history and not dspy.settings.disable_history:
                entry = lm.history[-1]
                usage = entry.get("usage") or {}
                for name, key in (("input", "prompt_tokens"), ("output", "completion_tokens")):
                    count = usage.get(key, usage.get(f"{name}_tokens"))
                    if count is not None:
                        span.set_attribute(f"gen_ai.usage.{name}_tokens", count)
                if get_settings().otel_instrumentation_genai_capture_message_content:
                    span.set_attribute("gen_ai.input.messages", json.dumps(entry["messages"]))
                    span.set_attribute("gen_ai.output.messages", json.dumps(entry["outputs"]))
        finally:
            span.end()


@contextmanager
def span(name: str, **attributes):
    sdk = provider()
    if sdk is None:
        yield None
        return

    from opentelemetry.context import Context
    from opentelemetry.trace import StatusCode

    tracer = sdk.get_tracer(__name__)
    # Start each draft independently, even inside an existing request span.
    root = name == "create_market_draft"
    with tracer.start_as_current_span(
        name,
        context=Context() if root else None,
        attributes=attributes,
        record_exception=False,
        set_status_on_exception=False,
    ) as current:
        try:
            if root:
                with dspy.context(callbacks=[*dspy.settings.callbacks, LMCallback(tracer)]):
                    yield current
            else:
                yield current
        except Exception:
            # Provider errors can include raw prompts.
            current.set_status(StatusCode.ERROR)
            raise
