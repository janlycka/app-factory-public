"""K9: around every sandboxed command (ADR-019 sections 5, 7.3). `check_protected` runs
first, then right before and right after each command; a command that rewrites or deletes
the criteria file, or edits `analysis_options.yaml`, gets it restored byte for byte, every
criterion item of that run fails with `tests changed`, and the names are in
`protected_restored`; `check_workspace(ws, "after", target)` runs after each command, so a
link or a `flutter_test_config.dart` a command left is gone before the next starts."""

import time
from pathlib import Path
from typing import Any

import pytest

from app_factory import flutter_target, outside_builder
from app_factory.flutter_checks import LiveFlutterKit
from flutter_fakes import IDS, item, make_machine

CRIT = flutter_target.CRITERIA_TEST


def test_check_protected_runs_first_then_before_and_after_each_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch, tool={"test:criteria": {"pass": "all"}})
    real = flutter_target.check_protected
    seen: list[float] = []

    def spy(ws: Path, protected: dict[str, Any]) -> list[str]:
        seen.append(time.time())
        return real(ws, protected)

    monkeypatch.setattr(flutter_target, "check_protected", spy)
    result = LiveFlutterKit(m.settings).check(m.request(only=None))
    tools = m.tool_calls()
    assert len(seen) == 1 + 2 * len(tools)
    # first, then one pair around each command
    for n, call in enumerate(tools):
        before, after = seen[1 + 2 * n], seen[2 + 2 * n]
        assert seen[0] <= before <= call["t"] <= after
    assert result["protected_restored"] == []
    assert all(item(result, f"criterion:{c}")["passed"] for c in IDS)


@pytest.mark.parametrize(
    "ops,names",
    [
        ([["write", CRIT, "void main() {}\n"]], [CRIT]),
        ([["rm", CRIT]], [CRIT]),
        (
            [["append", "analysis_options.yaml", "analyzer:\n  errors:\n    x: ignore\n"]],
            ["analysis_options.yaml"],
        ),
    ],
)
def test_a_command_that_changes_a_protected_file_gets_it_restored_and_fails_every_criterion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, ops: list[list[str]], names: list[str]
) -> None:
    m = make_machine(
        tmp_path,
        monkeypatch,
        tool={"analyze": {"ops": ops}, "test:criteria": {"pass": "all", "look": [CRIT]}},
    )
    before = {rel: (m.ws / rel).read_bytes() for rel in (CRIT, "analysis_options.yaml")}
    result = LiveFlutterKit(m.settings).check(m.request())
    assert result["protected_restored"] == names
    for rel, data in before.items():
        assert (m.ws / rel).read_bytes() == data
    for cid in IDS:
        assert item(result, f"criterion:{cid}") == {
            "name": f"criterion:{cid}",
            "passed": False,
            "detail": "tests changed",
            "seconds": item(result, f"criterion:{cid}")["seconds"],
        }
    # the next command already saw the engine's own file
    crit = next(c for c in m.tool_calls() if c["key"] == "test:criteria")
    assert crit["criteria_file"] == before[CRIT].decode()


def test_the_workspace_check_runs_after_each_command(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    left = [
        ["symlink", "lib/link.dart", "/etc/passwd"],
        ["write", "test/flutter_test_config.dart", "// wraps\n"],
    ]
    m = make_machine(
        tmp_path,
        monkeypatch,
        tool={
            "pub get --offline": {
                "first": {"ops": left},
                "look": ["lib/link.dart", "test/flutter_test_config.dart"],
            },
        },
    )
    real = outside_builder.check_workspace
    phases: list[tuple[str, str]] = []

    def spy(ws: Path, phase: Any, target: str = "web-small") -> dict[str, Any]:
        phases.append((phase, target))
        return real(ws, phase, target)

    monkeypatch.setattr(outside_builder, "check_workspace", spy)
    result = LiveFlutterKit(m.settings).check(m.request())
    tools = m.tool_calls()
    assert phases == [("after", "flutter-android")] * len(tools)
    nxt = [c for c in tools if c["key"] == "pub get --offline"][1]
    assert nxt["look"] == {"lib/link.dart": False, "test/flutter_test_config.dart": False}
    assert not (m.ws / "lib/link.dart").is_symlink()
    assert "test/flutter_test_config.dart" in result["workspace_removed"]
    assert "links: 1" in result["workspace_removed"]
