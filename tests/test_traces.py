from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import StatusCode

from agent.core import run
from agent.llm import ScriptedLLM
from agent.tracing import redact, setup


def _run():
    exp = InMemorySpanExporter()
    provider, tracer = setup(exporter=exp, sync=True)
    answer = run("Why is the VPN slow for the Madison office?", ScriptedLLM(), tracer, session_id="s1")
    provider.shutdown()
    return answer, exp.get_finished_spans()


def test_answer_cites_ticket_and_kb():
    answer, _ = _run()
    assert "INC-1042" in answer and "KB-7" in answer


def test_span_tree_shape():
    _, spans = _run()
    root = next(s for s in spans if s.name == "agent-run")
    children = [s for s in spans if s.parent and s.parent.span_id == root.context.span_id]
    names = [s.name for s in sorted(children, key=lambda s: s.start_time)]
    assert names == ["llm.chat", "tool.search_tickets", "llm.chat", "tool.site_health", "llm.chat",
                     "tool.site_health", "llm.chat", "tool.search_kb", "llm.chat"]
    assert root.attributes["agent.steps"] == 5
    assert root.attributes["langfuse.session.id"] == "s1"


def test_bad_tool_call_is_an_error_span_and_agent_recovers():
    _, spans = _run()
    health = [s for s in spans if s.name == "tool.site_health"]
    assert health[0].status.status_code == StatusCode.ERROR
    assert "unknown site" in health[0].status.description
    assert health[1].status.status_code != StatusCode.ERROR


def test_generations_carry_token_usage():
    _, spans = _run()
    gens = [s for s in spans if s.name == "llm.chat"]
    assert all(s.attributes["gen_ai.usage.input_tokens"] > 0 for s in gens)


def test_pii_is_redacted_from_span_payloads():
    _, spans = _run()
    blob = " ".join(str(v) for s in spans for v in s.attributes.values())
    assert "dana.ortiz@example.com" not in blob  # ticket opener's email from search_tickets
    assert "[EMAIL]" in blob


def test_redact_patterns():
    assert redact("card 4111 1111 1111 1111") == "card [CARD]"
    assert redact("call 608-555-0147") == "call [PHONE]"
    assert redact("key sk-lf-0123456789abcdef0") == "key [API_KEY]"
