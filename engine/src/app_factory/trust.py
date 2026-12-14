"""The trust number per kind of app (ADR-018 section 4), shown only.

Pure: reads the record. Nothing in the engine reads the number: only `runner.py` imports
this module, to serve `GET /trust`. No setting, state key or graph edge depends on it, and
every run still stops at both approvals (ledger L6, hard rule 1).
"""

from typing import Any

from app_factory.record import Record

TRUST_MIN = 5
"""Both signals need at least this many person-answered runs before a number is shown."""
PERSON_BY = ("api", "cli")
"""Answers a person gave; `cli-auto` and anything else are left out."""


def _share(part: int, whole: int) -> float:
    return part / whole if whole else 0.0


def trust(record: Record) -> dict[str, Any]:
    """`GET /trust`'s body: `min_runs` and `kinds` [`kind` (the build target, None for runs
    from before M14), `layout` {`first`, `picked`}, `accepted` {`without`, `answered`},
    `number` (None below `TRUST_MIN` of either signal, else the lower share, two
    places)]. Kinds with no counted run are left out."""
    counts: dict[str | None, dict[str, int]] = {}
    for row in record.trust_facts():
        c = counts.setdefault(row["target"], {"first": 0, "picked": 0, "without": 0, "answered": 0})
        if row["layout_rank"] is not None and row["spec_by"] in PERSON_BY:
            c["picked"] += 1
            c["first"] += int(row["layout_rank"] == 1)
        if row["result_by"] in PERSON_BY and row["result_decision"] in ("accept", "correct"):
            c["answered"] += 1
            c["without"] += int(row["result_decision"] == "accept")
    kinds: list[dict[str, Any]] = []
    for kind in sorted(counts, key=lambda k: (k is None, k or "")):
        c = counts[kind]
        if not c["picked"] and not c["answered"]:
            continue
        number = None
        if c["picked"] >= TRUST_MIN and c["answered"] >= TRUST_MIN:
            low = min(_share(c["first"], c["picked"]), _share(c["without"], c["answered"]))
            number = round(low, 2)
        kinds.append(
            {
                "kind": kind,
                "layout": {"first": c["first"], "picked": c["picked"]},
                "accepted": {"without": c["without"], "answered": c["answered"]},
                "number": number,
            }
        )
    return {"min_runs": TRUST_MIN, "kinds": kinds}
