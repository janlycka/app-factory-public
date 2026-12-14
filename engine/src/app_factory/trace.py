"""The trace of one run (ADR-018 section 1.3): every model call and every tool call, read
from the record, for the desktop's Details screen. Pure: reads only.

Nothing private leaves here (hard rules 6 and 10): a model item names its role, a tool item
its tool; no idea, spec, message, reply, tool argument, file name or path hash. An unknown
cost stays `null` with `cost_status` `unknown`, never 0 (hard rule 7).
"""

from datetime import timedelta
from typing import Any

from app_factory.record import Record, from_iso, to_iso

TRACE_MAX = 2000
"""At most this many items, the first by `start`; `truncated` counts the rest."""

_KIND_ORDER = {"model": 0, "tool": 1}
"""At the same instant a model call comes before a tool call."""


def _model_item(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "kind": "model",
        "start": row["at"],
        "stage": row["stage"],
        "round": row["round"],
        "attempt": row["attempt"],
        "what": row["role"],
        "model": row["model_id"],
        "server": row["server"],
        "input_tokens": row["input_tokens"],
        "output_tokens": row["output_tokens"],
        "duration_ms": row["duration_ms"],
        "cost_usd": row["cost_usd"],
        "cost_status": row["cost_status"],
        "outcome": row["outcome"],
        "error": row["error"],
    }


def _tool_item(event: dict[str, Any]) -> dict[str, Any]:
    """The event is written when the tool ended: its start is that time minus its
    duration. Only the tool's name, outcome and duration are read from the event."""
    data = event["data"]
    ms = data.get("duration_ms")
    ms = int(ms) if isinstance(ms, int | float) and not isinstance(ms, bool) else None
    start = from_iso(event["at"]) - timedelta(milliseconds=ms or 0)
    return {
        "kind": "tool",
        "start": to_iso(start),
        "stage": event["stage"],
        "round": None,
        "attempt": None,
        "what": str(data.get("tool") or ""),
        "model": None,
        "server": None,
        "input_tokens": None,
        "output_tokens": None,
        "duration_ms": ms,
        "cost_usd": None,
        "cost_status": "none",
        "outcome": str(data.get("outcome") or ""),
        "error": None,
    }


def run_trace(record: Record, run_id: str) -> dict[str, Any]:
    """`GET /runs/{run_id}/trace`'s body. The caller checks that the run exists."""
    calls = record.model_calls(run_id)
    tools = record.tool_calls(run_id)
    keyed: list[tuple[Any, int, int, dict[str, Any]]] = []
    for n, row in enumerate(calls):
        item = _model_item(row)
        keyed.append((from_iso(item["start"]), 0, n, item))
    for ev in tools:
        item = _tool_item(ev)
        keyed.append((from_iso(item["start"]), _KIND_ORDER["tool"], int(ev["seq"]), item))
    keyed.sort(key=lambda k: (k[0], k[1], k[2]))
    items = [k[3] for k in keyed]
    known = [c["cost_usd"] for c in calls if c["cost_usd"] is not None]
    missing = sum(1 for c in calls if c["input_tokens"] is None or c["output_tokens"] is None)
    totals = {
        "model_calls": len(calls),
        "tool_calls": len(tools),
        "input_tokens": sum(int(c["input_tokens"]) for c in calls if c["input_tokens"] is not None),
        "output_tokens": sum(
            int(c["output_tokens"]) for c in calls if c["output_tokens"] is not None
        ),
        "tokens_missing": missing,
        "cost": {"known_usd": float(sum(known)), "unknown_calls": len(calls) - len(known)},
    }
    return {
        "run_id": run_id,
        "items": items[:TRACE_MAX],
        "totals": totals,
        "truncated": max(0, len(items) - TRACE_MAX),
    }
