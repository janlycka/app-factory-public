"""Rule cards (ADR-018 section 2.2): where a rule came from and what it has done since.

Pure: reads the rule and the record. Nothing here writes a rule file or a `rule_status`
row, and nothing reads the counts to decide anything (hard rule 8). The correction and
the app's title are data: shown as plain text, never interpreted.
"""

from typing import Any

from app_factory.record import Record
from app_factory.rulebook import Rule


def source_run(rule: Rule) -> str | None:
    """The run a learned rule came from: `source.run_id`, else the id in `run <id>`."""
    if not rule.source.from_.startswith("run "):
        return None
    return rule.source.run_id or rule.source.from_[4:].strip() or None


def _source(rule: Rule, apps: dict[str, dict[str, Any]]) -> dict[str, Any]:
    date = rule.source.date.isoformat()
    origin = rule.source.from_
    if origin in ("demo", "hand"):
        return {
            "from": origin,
            "run_id": None,
            "app_id": None,
            "app_title": None,
            "correction": None,
            "date": date,
        }
    run_id = source_run(rule)
    example = rule.example
    correction = example.get("correction") if isinstance(example, dict) else None
    app = apps.get(run_id or "", {})
    return {
        "from": "run",
        "run_id": run_id,
        "app_id": app.get("app_id"),
        "app_title": app.get("app_title"),
        "correction": correction,
        "date": date,
    }


def cards(record: Record, rules: list[Rule]) -> dict[str, dict[str, Any]]:
    """{rule id: card} for every rule, from one read of the counts and one of the apps."""
    facts = record.rule_card_facts()
    wanted = sorted({r for r in (source_run(rule) for rule in rules) if r})
    apps = record.run_apps(wanted)
    return {
        rule.id: {
            "source": _source(rule, apps),
            "applied_apps": facts["applied"].get(rule.id, 0),
            "overridden_apps": facts["overridden"].get(rule.id, 0),
            "not_recorded_apps": facts["not_recorded_apps"],
            "since": facts["since"],
        }
        for rule in rules
    }


def card(record: Record, rule: Rule) -> dict[str, Any]:
    return cards(record, [rule])[rule.id]
