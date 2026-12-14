"""Close-out S4: pub resolves only the checked top package. Both `pub get` and `pub get
--offline` run with `--no-example` (pub's `--example` is on by default and would resolve an
`example/` folder the pubspec check never read); a `pubspec.yaml` below the top is refused
(`engine/tests/test_m16_k3_pubspec.py`), but one in the tools' own `build/` or
`.dart_tool/` is not."""

from pathlib import Path

import pytest

from app_factory import flutter_checks, flutter_target
from app_factory.flutter_checks import LiveFlutterKit
from flutter_fakes import WS_FILES, make_machine


def test_every_pub_get_runs_with_no_example(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    LiveFlutterKit(m.settings).check(m.request())
    pubs = [c for c in m.tool_calls() if c["key"].startswith("pub get")]
    assert pubs
    for c in pubs:
        assert "--no-example" in c["argv"], c["argv"]
    assert "--no-example" in flutter_checks.PUB_GET
    assert "--no-example" in flutter_checks.PUB_GET_OFFLINE


def test_a_pubspec_in_the_tools_own_folders_is_not_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    for rel in ("build/x/pubspec.yaml", ".dart_tool/y/pubspec.yaml"):
        flutter_target.write_file(m.ws, rel, WS_FILES["pubspec.yaml"])
    assert flutter_checks.check_pubspec(m.ws) is None
    flutter_target.write_file(m.ws, "example/pubspec.yaml", WS_FILES["pubspec.yaml"])
    assert flutter_checks.check_pubspec(m.ws) == "pubspec: nested package"
