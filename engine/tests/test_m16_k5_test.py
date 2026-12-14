"""K5: the tests (ADR-019 section 7.1). The criteria file runs first in its own command;
the builder's tests after, only files matching `^[a-z0-9_/]+_test\\.dart$` (others counted,
not passed); a criterion item comes only from the criteria file's suite and exactly one
test named `<id>`; skipped or hidden is not passed; `error` and `failure` fail it; non-JSON
lines are skipped; the suite is matched by resolved absolute path; a failing builder test
fails `flutter-test` only; none passes it; a load error fails every criterion; both argv
carry `--reporter=json` and `--timeout=60s`; `feedback` names failing tests with three
lines of their error."""

from pathlib import Path
from typing import Any

import pytest

from app_factory import flutter_target
from app_factory.flutter_checks import LiveFlutterKit
from flutter_fakes import IDS, item, make_machine


def _check(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    crit: dict[str, Any],
    builder: dict[str, Any] | None = None,
    files: dict[str, str] | None = None,
) -> tuple[dict[str, Any], Any]:
    m = make_machine(
        tmp_path, monkeypatch, tool={"test:criteria": crit, "test:builder": builder or {}}
    )
    for rel, text in (files or {}).items():
        flutter_target.write_file(m.ws, rel, text)
    return LiveFlutterKit(m.settings).check(m.request()), m


def _crit(result: dict[str, Any]) -> dict[str, tuple[bool, str]]:
    return {
        cid: (
            item(result, f"criterion:{cid}")["passed"],
            item(result, f"criterion:{cid}")["detail"],
        )
        for cid in IDS
    }


TEST_FILES = {
    "test/widget_test.dart": "void main() {}\n",
    "test/sub/more_test.dart": "void main() {}\n",
    "test/Odd_Name_test.dart": "void main() {}\n",
    "test/helper.dart": "void main() {}\n",
}


def test_the_criteria_file_runs_first_and_alone_then_the_builders_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result, m = _check(tmp_path, monkeypatch, {"pass": "all"}, files=TEST_FILES)
    calls = [c for c in m.tool_calls() if c["key"].startswith("test:")]
    assert [c["key"] for c in calls] == ["test:criteria", "test:builder"]
    crit, built = (c["argv"][c["argv"].index("--suppress-analytics") + 1 :] for c in calls)
    assert crit == [
        "test",
        "--no-pub",
        "--reporter=json",
        "--timeout=60s",
        "test/factory_criteria_test.dart",
    ]
    assert built == [
        "test",
        "--no-pub",
        "--reporter=json",
        "--timeout=60s",
        "test/sub/more_test.dart",
        "test/widget_test.dart",
    ]
    keys = m.commands()
    for n, k in enumerate(keys):
        if k.startswith("test:"):
            assert keys[n - 1] == "pub get --offline"
    assert _crit(result) == {cid: (True, "") for cid in IDS}
    it = item(result, "flutter-test")
    assert it["passed"] is True and it["detail"] == "1 not run"


def test_no_builder_tests_passes_flutter_test(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result, m = _check(tmp_path, monkeypatch, {"pass": "all"})
    assert "test:builder" not in m.commands()
    assert item(result, "flutter-test")["passed"] is True


def test_a_same_named_test_in_another_suite_or_twice_does_not_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result, _m = _check(
        tmp_path, monkeypatch, {"pass": ["c02", "c03"], "other_suite": ["c01"], "dupe": ["c02"]}
    )
    assert _crit(result) == {"c01": (False, "failed"), "c02": (False, "no test"), "c03": (True, "")}


def test_skipped_and_hidden_are_not_passed_and_a_missing_test_is_no_test(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result, _m = _check(
        tmp_path, monkeypatch, {"pass": "all", "skip": ["c01"], "hidden": ["c02"], "drop": ["c03"]}
    )
    assert _crit(result) == {
        "c01": (False, "skipped"),
        "c02": (False, "no test"),
        "c03": (False, "no test"),
    }


def test_error_and_failure_fail_a_criterion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result, _m = _check(tmp_path, monkeypatch, {"pass": ["c01"], "failure": ["c03"]})
    assert _crit(result) == {"c01": (True, ""), "c02": (False, "failed"), "c03": (False, "failed")}
    fb = result["feedback"]
    i = fb.index("test c02: error")
    assert fb[i + 1 : i + 4] == ["  Test failed. See exception logs above.", "  second", "  third"]
    j = fb.index("test c03: failure")
    assert fb[j + 1 : j + 4] == ["  Expected: one", "  Actual: none", "  line three"]


def test_lines_that_are_not_json_are_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    raw = ["test/x.dart:1:23: Error: Expected ';'", "{not json", "[1, 2]", ""]
    result, _m = _check(tmp_path, monkeypatch, {"pass": "all", "raw_lines": raw})
    assert _crit(result) == {cid: (True, "") for cid in IDS}


def test_the_suite_is_matched_by_the_resolved_path(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch, tool={"test:criteria": {"pass": "all"}})
    link = tmp_path / "ws-link"
    link.symlink_to(m.ws)
    import dataclasses

    req = dataclasses.replace(m.request(), workspace=link)
    result = LiveFlutterKit(m.settings).check(req)
    assert _crit(result) == {cid: (True, "") for cid in IDS}


def test_a_failing_builder_test_fails_flutter_test_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    results = {"test/widget_test.dart": ["success", "failure", "error"]}
    result, _m = _check(
        tmp_path,
        monkeypatch,
        {"pass": "all"},
        {"results": results},
        files={"test/widget_test.dart": "void main() {}\n"},
    )
    assert _crit(result) == {cid: (True, "") for cid in IDS}
    it = item(result, "flutter-test")
    assert it["passed"] is False and it["detail"] == "2 of 3 failed"
    assert any(f.startswith("test test/widget_test.dart test ") for f in result["feedback"])


def test_a_builder_load_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    result, _m = _check(
        tmp_path,
        monkeypatch,
        {"pass": "all"},
        {"load_error": ["test/widget_test.dart"]},
        files={"test/widget_test.dart": "void main() {}\n"},
    )
    assert item(result, "flutter-test")["detail"] == "load error"


def test_a_load_error_of_the_criteria_file_fails_every_criterion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    result, _m = _check(tmp_path, monkeypatch, {"pass": "all", "load_error": True})
    assert _crit(result) == {cid: (False, "load error") for cid in IDS}


def test_red_first_reports_each_outcome(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    m = make_machine(tmp_path, monkeypatch, tool={"test:criteria": {"pass": "all"}})
    red = m.artifacts / "red-first"
    kit = LiveFlutterKit()
    kit.prepare(red, m.settings)
    flutter_target.write_file(
        red,
        flutter_target.CRITERIA_TEST,
        flutter_target.generate(
            [{"id": c, "says": "x", "steps": [], "expect": [{"visible": "k"}]} for c in IDS]
        ),
    )
    out = kit.red_first(red, [{"id": c} for c in IDS], m.settings, 600.0)
    assert out == {cid: "error" for cid in IDS}  # "red-first" in the folder: the fake fails all
    assert m.commands() == ["create", "pub get --offline", "test:criteria"]
    assert not list(m.artifacts.glob("sandbox-*"))
