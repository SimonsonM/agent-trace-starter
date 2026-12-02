# agent-trace-starter

Self-hosted Langfuse in one command, plus a small tool-using agent that sends it real OpenTelemetry traces. Clone it, run two commands, and you're looking at a full agent trace: every model call, every tool call, token counts, and the step where it went wrong.

I put this together while learning agent observability. Most tracing examples are a single LLM call wrapped in a decorator. That isn't where agents break. They break on step four, when the model passes a bad argument to a tool, gets an error back, and either recovers or spirals. You need to see that.

## Quick start

Needs Docker and Python 3.11+.

```bash
git clone https://github.com/SimonsonM/agent-trace-starter
cd agent-trace-starter
./setup.sh                      # generates secrets, starts Langfuse on :3417, prints the login
pip install -r requirements.txt
python -m agent --scripted      # canned run, no LLM needed
```

Open http://localhost:3417, sign in with the credentials `setup.sh` printed, and open the trace under **Tracing**.

With a real model through Ollama:

```bash
ollama pull llama3.1:8b
python -m agent "Why is the VPN slow for the Madison office?"
AGENT_MODEL=qwen2.5:7b python -m agent "Is INC-1043 still open?"
```

## What a trace looks like

`--tree` prints the same trace in the terminal instead of sending it:

```
$ python -m agent --scripted --tree

agent-run                    agent          1.5 ms
  llm.chat                   generation     0.1 ms  tokens 39/8
  tool.search_tickets        tool           0.1 ms
  llm.chat                   generation     0.1 ms  tokens 86/8
  tool.site_health           tool           0.8 ms  ERROR: unknown site 'Madison office'. known: ['janesville', 'madison']
  llm.chat                   generation     0.1 ms  tokens 105/8
  tool.site_health           tool           0.0 ms
  llm.chat                   generation     0.0 ms  tokens 127/8
  tool.search_kb             tool           0.0 ms
  llm.chat                   generation     0.1 ms  tokens 171/63
```

The scripted run fails a tool call on purpose. It passes "Madison office" where the tool wants "madison", gets the error back, and retries. In Langfuse that step shows up red, and you can click into exactly what the model sent. With a real model, this is how you find out which tools have confusing schemas.

## What's in here

```
docker-compose.yml   Langfuse v4: web, worker, Postgres, ClickHouse, Redis, MinIO
setup.sh             random secrets into .env, headless org/project/API-key init, health wait
agent/tracing.py     OTel setup, OTLP exporter for Langfuse, PII redaction
agent/core.py        the agent loop: one span per model call and per tool call
agent/llm.py         Ollama client + a scripted stand-in for offline runs
agent/tools.py       three fake IT-ops tools (tickets, site health, knowledge base)
```

Some things that are deliberate:

- **Plain OpenTelemetry, not the Langfuse SDK.** Spans go out over standard OTLP/HTTP with the `gen_ai.*` semantic-convention attributes. Langfuse renders them nicely, but you can point the same agent at Jaeger, Phoenix or Tempo by changing the exporter.
- **Redaction before export.** Traces store every prompt and tool result, which makes them an easy way to copy customer data into a second system. Emails, card numbers, phone numbers and API keys are masked in span payloads before they leave the process (`TRACE_REDACT=0` turns it off). In the demo you can see this happen: the ticket tool returns the submitter's email, and the trace shows `[EMAIL]`.
- **Tool errors go back to the model.** Exceptions are recorded on the span and returned as an error message, so the agent gets a chance to correct itself instead of crashing.
- **Nothing is exposed beyond localhost.** Only the web UI is published, and it's bound to 127.0.0.1. The databases stay on the compose network.
- **No keys to copy around.** `setup.sh` generates the project's API keys and Langfuse creates them on first boot, so there's nothing to click through.

## Tests

```bash
pip install -r requirements.txt pytest
pytest
```

The tests run the scripted agent against an in-memory exporter. They check the span tree shape, that the bad tool call is an error span and the agent recovers, that token usage is recorded, and that PII never reaches span attributes.

## Limitations

- The redaction is regex-based. It catches the common formats, not everything. For real customer data, pair it with a proper DLP pass or don't send payloads at all.
- The tools are fake, with static data. The tracing is the point.
- `setup.sh` uses default-ish settings meant for a single machine. Read Langfuse's self-hosting docs before putting this anywhere shared.
- `docker compose down -v` wipes everything, including your traces.

MIT licensed.
