"""Close-out S5: analyze does not pass silently when its output cannot be read. `dart
analyze` exits 3 when it found errors and 2 when it found warnings: exit 3 with no `ERROR`
line parsed, or exit 2 with no `ERROR` or `WARNING` line parsed, fails `flutter-analyze`
with `failed`. Infos alone still pass whatever the exit code (K4)."""

from pathlib import Path

import pytest

from app_factory.flutter_checks import LiveFlutterKit
from flutter_fakes import analyze_line, item, make_machine

INFO = analyze_line("INFO", "PREFER_CONST", "lib/main.dart", 3, "Use const.")
WARN = analyze_line("WARNING", "UNUSED_IMPORT", "lib/main.dart", 1, "Unused import.")
ERROR = analyze_line("ERROR", "UNDEFINED_IDENTIFIER", "lib/main.dart", 2, "Undefined name.")


@pytest.mark.parametrize(
    "rc,stdout,passed,detail",
    [
        (3, "", False, "failed"),
        (3, "Analyzing app...\nsome new format\n", False, "failed"),
        (3, WARN, False, "failed"),
        (2, "", False, "failed"),
        (2, INFO, False, "failed"),
        (3, ERROR, False, "1 error, 0 warnings, 0 infos"),
        (2, WARN, False, "0 errors, 1 warning, 0 infos"),
        (1, INFO, True, "0 errors, 0 warnings, 1 info"),
        (0, "", True, "0 errors, 0 warnings, 0 infos"),
    ],
)
def test_an_exit_code_with_nothing_parsed_to_match_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    rc: int,
    stdout: str,
    passed: bool,
    detail: str,
) -> None:
    m = make_machine(tmp_path, monkeypatch, tool={"analyze": {"rc": rc, "stdout": stdout}})
    result = LiveFlutterKit(m.settings).check(m.request())
    got = item(result, "flutter-analyze")
    assert (got["passed"], got["detail"]) == (passed, detail)
