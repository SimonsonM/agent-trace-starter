# OpenTelemetry setup. Plain OTLP, so the same agent works with Langfuse,
# Jaeger, Phoenix, Grafana Tempo... anything that takes OTLP/HTTP.
# Langfuse reads the gen_ai.* semantic-convention attributes plus a few
# langfuse.* ones for its nicer UI (generation vs tool vs agent icons).
from __future__ import annotations

import base64
import json
import os
import re

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor, SpanExporter

# Traces end up holding every prompt and tool result, which is a great way to
# leak customer data into a second system. Mask the obvious stuff before it
# leaves the process. Turn off with TRACE_REDACT=0 if you really need raw text.
_PATTERNS = [
    (re.compile(r"\b(?:\d[ -]?){13,16}\b"), "[CARD]"),
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+"), "[EMAIL]"),
    (re.compile(r"\b\d{3}[-. ]\d{3}[-. ]\d{4}\b"), "[PHONE]"),
    (re.compile(r"\b(?:sk|pk)-[A-Za-z0-9-]{16,}\b"), "[API_KEY]"),
]


def redact(text: str) -> str:
    if os.environ.get("TRACE_REDACT", "1") == "0":
        return text
    for pat, sub in _PATTERNS:
        text = pat.sub(sub, text)
    return text


def set_io(span, *, input=None, output=None):
    """Attach input/output to a span, redacted and JSON-encoded if needed."""
    for key, val in (("input", input), ("output", output)):
        if val is None:
            continue
        s = val if isinstance(val, str) else json.dumps(val, default=str)
        span.set_attribute(f"langfuse.observation.{key}", redact(s))


def langfuse_exporter() -> SpanExporter | None:
    host = os.environ.get("LANGFUSE_HOST")
    pk, sk = os.environ.get("LANGFUSE_PUBLIC_KEY"), os.environ.get("LANGFUSE_SECRET_KEY")
    if not (host and pk and sk):
        return None
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    auth = base64.b64encode(f"{pk}:{sk}".encode()).decode()
    return OTLPSpanExporter(endpoint=f"{host.rstrip('/')}/api/public/otel/v1/traces",
                            headers={"Authorization": f"Basic {auth}"})


def setup(service: str = "agent-trace-starter", exporter: SpanExporter | None = None, sync: bool = False):
    """Returns a tracer. Pass an exporter in tests; otherwise Langfuse if configured."""
    provider = TracerProvider(resource=Resource.create({"service.name": service}))
    exporter = exporter or langfuse_exporter()
    if exporter:
        # Batch in real use so tracing never sits in the agent's hot path.
        provider.add_span_processor(SimpleSpanProcessor(exporter) if sync else BatchSpanProcessor(exporter))
    trace.set_tracer_provider(provider)
    return provider, provider.get_tracer(service)


class TreeExporter(SpanExporter):
    """Prints the finished trace as an indented tree. For --tree and for README demos."""

    def __init__(self):
        self.spans = []

    def export(self, spans):
        from opentelemetry.sdk.trace.export import SpanExportResult
        self.spans.extend(spans)
        return SpanExportResult.SUCCESS

    def shutdown(self):
        by_parent = {}
        for s in self.spans:
            by_parent.setdefault(s.parent.span_id if s.parent else None, []).append(s)

        def walk(parent_id, depth):
            for s in sorted(by_parent.get(parent_id, []), key=lambda s: s.start_time):
                ms = (s.end_time - s.start_time) / 1e6
                kind = s.attributes.get("langfuse.observation.type", "span")
                extra = ""
                if kind == "generation":
                    extra = f"  tokens {s.attributes.get('gen_ai.usage.input_tokens')}/{s.attributes.get('gen_ai.usage.output_tokens')}"
                if s.status.status_code.name == "ERROR":
                    extra += f"  ERROR: {s.status.description}"
                print(f"{'  ' * depth}{s.name:<{28 - 2 * depth}} {kind:<10} {ms:7.1f} ms{extra}")
                walk(s.context.span_id, depth + 1)

        walk(None, 0)
