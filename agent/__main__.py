import argparse
import os
import sys

from .core import run
from .llm import OllamaLLM, ScriptedLLM
from .tracing import setup


def _load_dotenv(path=".env"):
    # Tiny .env reader so there's no python-dotenv dependency.
    if os.path.exists(path):
        for line in open(path):
            if "=" in line and not line.lstrip().startswith("#"):
                k, v = line.strip().split("=", 1)
                os.environ.setdefault(k, v)


def main():
    p = argparse.ArgumentParser(prog="python -m agent", description="Tiny IT-ops agent that emits OpenTelemetry traces.")
    p.add_argument("question", nargs="?", default="Why is the VPN slow for the Madison office?")
    p.add_argument("--scripted", action="store_true", help="replay a canned run, no LLM needed")
    p.add_argument("--model", help="Ollama model (default: $AGENT_MODEL or llama3.1:8b)")
    p.add_argument("--console", action="store_true", help="dump raw spans as JSON to the terminal instead of sending them")
    p.add_argument("--tree", action="store_true", help="print the trace as a tree instead of sending it")
    a = p.parse_args()

    _load_dotenv()
    exporter = None
    if a.tree:
        from .tracing import TreeExporter
        exporter = TreeExporter()
    elif a.console:
        from opentelemetry.sdk.trace.export import ConsoleSpanExporter
        exporter = ConsoleSpanExporter()
    provider, tracer = setup(exporter=exporter)
    local = a.console or a.tree
    if not local and not os.environ.get("LANGFUSE_PUBLIC_KEY"):
        print("note: no Langfuse keys found (.env); spans are not being exported", file=sys.stderr)

    llm = ScriptedLLM() if a.scripted else OllamaLLM(a.model)
    print(run(a.question, llm, tracer), end="\n\n")
    provider.shutdown()  # flush the batch before exit
    if os.environ.get("LANGFUSE_HOST") and not local:
        print(f"\ntrace sent -> {os.environ['LANGFUSE_HOST']}", file=sys.stderr)


main()
