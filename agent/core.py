# The agent loop, with a span around every model call and every tool call.
# Trace shape:  agent-run (agent)
#                 ├─ llm.chat (generation)
#                 ├─ tool.search_tickets (tool)
#                 ├─ llm.chat
#                 ├─ tool.site_health  <- ERROR if the model passes a bad arg
#                 └─ ...
from __future__ import annotations

import json
import uuid

from opentelemetry.trace import Status, StatusCode

from .tools import TOOLS, ToolError
from .tracing import set_io

SYSTEM = ("You are an IT operations assistant. Use the tools to investigate before answering. "
          "Cite ticket and KB ids. Be brief.")


def run(question: str, llm, tracer, max_steps: int = 8, session_id: str | None = None,
        user_id: str | None = None) -> str:
    messages = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": question}]
    with tracer.start_as_current_span("agent-run") as root:
        root.set_attribute("langfuse.observation.type", "agent")
        root.set_attribute("langfuse.trace.name", "it-ops-agent")
        root.set_attribute("langfuse.session.id", session_id or str(uuid.uuid4()))
        if user_id:
            root.set_attribute("langfuse.user.id", user_id)
        set_io(root, input=question)

        for step in range(max_steps):
            with tracer.start_as_current_span("llm.chat") as g:
                g.set_attribute("langfuse.observation.type", "generation")
                g.set_attribute("gen_ai.system", llm.system)
                g.set_attribute("gen_ai.request.model", llm.model)
                g.set_attribute("langfuse.observation.model.name", llm.model)
                g.set_attribute("agent.step", step)
                set_io(g, input=messages[-1])
                msg, usage = llm.chat(messages)
                g.set_attribute("gen_ai.usage.input_tokens", usage["input"])
                g.set_attribute("gen_ai.usage.output_tokens", usage["output"])
                set_io(g, output=msg)
            messages.append(msg)

            calls = msg.get("tool_calls") or []
            if not calls:
                answer = msg.get("content", "")
                set_io(root, output=answer)
                root.set_attribute("agent.steps", step + 1)
                return answer

            for call in calls:
                name = call["function"]["name"]
                args = call["function"].get("arguments") or {}
                if isinstance(args, str):  # some models send a JSON string
                    args = json.loads(args or "{}")
                with tracer.start_as_current_span(f"tool.{name}") as t:
                    t.set_attribute("langfuse.observation.type", "tool")
                    set_io(t, input=args)
                    try:
                        if name not in TOOLS:
                            raise ToolError(f"no such tool: {name}")
                        result = TOOLS[name](**args)
                        set_io(t, output=result)
                        content = json.dumps(result)
                    except (ToolError, TypeError) as e:
                        # Hand the error back to the model so it can correct itself,
                        # and mark the span so the failure is obvious in the UI.
                        t.record_exception(e)
                        t.set_status(Status(StatusCode.ERROR, str(e)))
                        t.set_attribute("langfuse.observation.level", "ERROR")
                        t.set_attribute("langfuse.observation.status_message", str(e))
                        content = json.dumps({"error": str(e)})
                messages.append({"role": "tool", "tool_name": name, "content": content})

        root.set_status(Status(StatusCode.ERROR, "max steps reached"))
        root.set_attribute("langfuse.observation.level", "ERROR")
        return "Stopped: hit the step limit without an answer."
