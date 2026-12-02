# Two backends with the same interface: chat(messages) -> (message, usage).
# OllamaLLM is the real one. ScriptedLLM replays a fixed sequence so the demo
# and tests run anywhere, including a deliberate wrong tool call.
from __future__ import annotations

import json
import os
import urllib.request

from .tools import SCHEMAS


class OllamaLLM:
    system = "ollama"

    def __init__(self, model: str | None = None, host: str | None = None):
        self.model = model or os.environ.get("AGENT_MODEL", "llama3.1:8b")
        self.host = host or os.environ.get("OLLAMA_HOST", "http://localhost:11434")

    def chat(self, messages: list[dict]) -> tuple[dict, dict]:
        body = {"model": self.model, "messages": messages, "tools": SCHEMAS, "stream": False,
                "options": {"temperature": 0}}
        req = urllib.request.Request(f"{self.host}/api/chat", json.dumps(body).encode(),
                                     {"content-type": "application/json"})
        with urllib.request.urlopen(req, timeout=180) as r:
            out = json.loads(r.read())
        usage = {"input": out.get("prompt_eval_count", 0), "output": out.get("eval_count", 0)}
        return out["message"], usage


def _call(name, **args):
    return {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": name, "arguments": args}}]}


class ScriptedLLM:
    """Plays back a canned run. Not a model, obviously; it's here so you can see
    a realistic trace shape (including a failed tool call and a retry) offline."""
    system = "scripted"
    model = "scripted-demo"

    SCRIPT = [
        _call("search_tickets", query="VPN slow Madison"),
        _call("site_health", site="Madison office"),  # wrong arg on purpose -> ToolError
        _call("site_health", site="madison"),
        _call("search_kb", query="VPN slow"),
        {"role": "assistant", "content":
            "INC-1042 is open for this. Madison's WAN latency is 184 ms against a 22 ms baseline, with 3.1% "
            "packet loss, starting after Monday's ISP maintenance. Per KB-7: open a ticket with RegionalFiber "
            "and fail Madison over to the backup circuit until they fix it."},
    ]

    def __init__(self):
        self.step = 0

    def chat(self, messages: list[dict]) -> tuple[dict, dict]:
        msg = self.SCRIPT[min(self.step, len(self.SCRIPT) - 1)]
        self.step += 1
        prompt_chars = sum(len(str(m.get("content", ""))) for m in messages)
        return msg, {"input": prompt_chars // 4, "output": max(8, len(msg["content"]) // 4)}
