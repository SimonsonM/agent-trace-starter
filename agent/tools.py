# Fake IT-ops tools. Static data on purpose: the point of this repo is the
# traces, not the integrations. Swap these for real API calls.
from __future__ import annotations

TICKETS = {
    "INC-1042": {"title": "VPN slow for Madison office", "status": "open", "site": "madison",
                 "opened_by": "dana.ortiz@example.com", "notes": "Started Monday after ISP maintenance."},
    "INC-1043": {"title": "Printer offline, 2nd floor", "status": "resolved", "site": "janesville"},
}
SITES = {
    "madison": {"wan_latency_ms": 184, "baseline_ms": 22, "packet_loss_pct": 3.1, "isp": "RegionalFiber"},
    "janesville": {"wan_latency_ms": 19, "baseline_ms": 18, "packet_loss_pct": 0.0, "isp": "RegionalFiber"},
}
KB = [
    {"id": "KB-7", "title": "VPN slow at one site", "body": "If WAN latency is >3x baseline with packet loss, open a ticket with the ISP and fail over to the backup circuit."},
    {"id": "KB-12", "title": "Resetting MFA", "body": "Verify identity with the manager, then reset from the IdP admin console."},
]


class ToolError(Exception):
    pass


def search_tickets(query: str) -> list[dict]:
    q = query.lower()
    return [{"id": k, **v} for k, v in TICKETS.items() if any(w in v["title"].lower() for w in q.split())]


def site_health(site: str) -> dict:
    s = site.lower().strip()
    if s not in SITES:
        # Shows up as an errored span in the trace, which is half the reason to trace at all.
        raise ToolError(f"unknown site '{site}'. known: {sorted(SITES)}")
    return SITES[s]


def search_kb(query: str) -> list[dict]:
    words = set(query.lower().split())
    return [a for a in KB if words & set(a["title"].lower().split())]


TOOLS = {"search_tickets": search_tickets, "site_health": site_health, "search_kb": search_kb}

# Ollama / OpenAI-style tool schemas
SCHEMAS = [
    {"type": "function", "function": {"name": "search_tickets", "description": "Search open IT tickets by keywords",
                                      "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}},
    {"type": "function", "function": {"name": "site_health", "description": "WAN latency and packet loss for an office site",
                                      "parameters": {"type": "object", "properties": {"site": {"type": "string"}}, "required": ["site"]}}},
    {"type": "function", "function": {"name": "search_kb", "description": "Search the IT knowledge base",
                                      "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}},
]
