"""R12: the rule commands of the CLI (ADR-003 section 7), each from a new process.
`factory rules [--status S]`, `factory rule show|approve|reject|retire` (by `cli`); an
error prints a plain message that never echoes the input, and exits 1."""

import json
from pathlib import Path

import pytest

from app_factory.record import open_record
from proc import run_factory

CANARY = "CANARY-r12-input-9b2c"


def _history(data: Path, rule_id: str) -> list[dict[str, object]]:
    rec = open_record(data / "factory.sqlite")
    try:
        return [dict(h) for h in rec.rule_history(rule_id)]
    finally:
        rec.close()


def _ids(stdout: str) -> list[str]:
    return [line.split()[0] for line in stdout.splitlines() if line.strip()]


@pytest.fixture
def data(tmp_path: Path) -> Path:
    return tmp_path / "data"


def test_rules_lists_every_rule_and_filters_by_status(data: Path) -> None:
    every = run_factory(["rules"], data)
    assert every.returncode == 0, every.stderr
    assert _ids(every.stdout) == [f"demo-{n:03d}" for n in range(1, 14)]
    line = next(x for x in every.stdout.splitlines() if x.startswith("demo-009 "))
    assert "proposed" in line
    assert "native form controls" in line or "form controls" in line

    proposed = run_factory(["rules", "--status", "proposed"], data)
    assert proposed.returncode == 0, proposed.stderr
    assert _ids(proposed.stdout) == ["demo-009"]


def test_rules_with_an_unknown_status_exits_1_without_echo(data: Path) -> None:
    res = run_factory(["rules", "--status", CANARY], data)
    assert res.returncode == 1
    assert "status" in res.stderr
    assert CANARY not in res.stdout + res.stderr


def test_show_prints_the_rule_as_json_with_history(data: Path) -> None:
    res = run_factory(["rule", "show", "demo-009"], data)
    assert res.returncode == 0, res.stderr
    rule = json.loads(res.stdout)
    assert rule["id"] == "demo-009"
    assert rule["status"] == "proposed"
    assert rule["group"] == "taste"
    assert "history" in rule and "nearest" in rule


def test_approve_from_a_new_process_is_by_cli(data: Path) -> None:
    res = run_factory(["rule", "approve", "demo-009"], data)
    assert res.returncode == 0, res.stderr
    assert "demo-009" in res.stdout and "approved" in res.stdout
    last = _history(data, "demo-009")[-1]
    assert (last["decision"], last["status"], last["by"], last["reason"]) == (
        "approve",
        "approved",
        "cli",
        "approved",
    )
    # approving again: not allowed from approved
    again = run_factory(["rule", "approve", "demo-009", "--reason", CANARY], data)
    assert again.returncode == 1
    assert "rule state" in again.stderr
    assert CANARY not in again.stdout + again.stderr


def test_reject_needs_a_reason(data: Path) -> None:
    bare = run_factory(["rule", "reject", "demo-009"], data)
    assert bare.returncode == 1
    assert "invalid rule: reason" in bare.stderr
    res = run_factory(["rule", "reject", "demo-009", "--reason", "not mine"], data)
    assert res.returncode == 0, res.stderr
    assert "retired" in res.stdout
    last = _history(data, "demo-009")[-1]
    assert (last["decision"], last["by"], last["reason"]) == ("reject", "cli", "not mine")


def test_retire_an_approved_rule_with_a_reason(data: Path) -> None:
    blank = run_factory(["rule", "retire", "demo-001", "--reason", "  "], data)
    assert blank.returncode == 1
    assert "reason" in blank.stderr
    res = run_factory(["rule", "retire", "demo-001", "--reason", "outdated"], data)
    assert res.returncode == 0, res.stderr
    assert "retired" in res.stdout
    last = _history(data, "demo-001")[-1]
    assert (last["decision"], last["by"]) == ("retire", "cli")


@pytest.mark.parametrize(
    "args",
    [
        ["rule", "show", f"nope-{CANARY.lower()}"],
        ["rule", "show", f"../{CANARY}"],
        ["rule", "approve", "README"],
        ["rule", "retire", f"/etc/{CANARY}", "--reason", "r"],
    ],
)
def test_unknown_or_bad_ids_exit_1_with_a_plain_message(data: Path, args: list[str]) -> None:
    res = run_factory(args, data)
    assert res.returncode == 1
    assert "rule not found" in res.stderr
    assert CANARY not in res.stdout + res.stderr
    assert CANARY.lower() not in res.stdout + res.stderr
    assert "Traceback" not in res.stderr
