"""K3: the pubspec check before `pub get` (ADR-019 section 5). Version strings and `{sdk:
flutter}` pass, and so does the JSON-shaped lock `flutter create` writes; each refusal
fails `pub-get` with its fixed detail, skips every later item, and the fake tool is never
started for `pub get`. Target of `off_rule1_pubspec`: each test first shows the good
workspace passes, then that its bad variant is refused, so every test goes red with it."""

import json
from pathlib import Path

import pytest

from app_factory import flutter_checks, flutter_target
from app_factory.flutter_checks import LiveFlutterKit
from flutter_fakes import WS_FILES, make_machine

GOOD_PUBSPEC = WS_FILES["pubspec.yaml"]
CREATE_LOCK = json.dumps(
    {
        "packages": {
            "material_ui": {
                "dependency": "direct main",
                "description": {"name": "material_ui", "sha256": "ab", "url": "https://pub.dev"},
                "source": "hosted",
                "version": "1.12.0",
            },
            "flutter": {
                "dependency": "direct main",
                "description": "flutter",
                "source": "sdk",
                "version": "0.0.0",
            },
        },
        "sdks": {"dart": ">=3.10.0 <4.0.0"},
    }
)


def _deps(extra: str) -> str:
    return GOOD_PUBSPEC.replace("dev_dependencies:", extra + "dev_dependencies:")


MANY = "".join(f"  pkg_{n}: ^1.0.0\n" for n in range(30))
YAML_LOCK_GIT = WS_FILES["pubspec.lock"].replace(
    "sdks:",
    "  evil:\n    dependency: transitive\n    description:\n"
    '      url: "https://x.example/evil.git"\n    source: git\n    version: "1.0.0"\nsdks:',
)
YAML_LOCK_OTHER_HOST = WS_FILES["pubspec.lock"].replace(
    "https://pub.dev", "https://pub.example.com"
)
JSON_LOCK_PATH = json.dumps(
    {
        "packages": {
            "evil": {
                "dependency": "direct main",
                "description": {"path": "/x", "relative": False},
                "source": "path",
                "version": "1.0.0",
            }
        }
    }
)

CASES: dict[str, tuple[dict[str, str], str]] = {
    "git": (
        {"pubspec.yaml": _deps("  evil:\n    git: https://x.example/evil.git\n")},
        "pubspec: git package",
    ),
    "path": ({"pubspec.yaml": _deps("  evil:\n    path: ../evil\n")}, "pubspec: path package"),
    "hosted": (
        {
            "pubspec.yaml": _deps(
                "  evil:\n    hosted: https://pub.example.com\n    version: ^1.0.0\n"
            )
        },
        "pubspec: hosted package",
    ),
    "overrides key": (
        {"pubspec.yaml": GOOD_PUBSPEC + "dependency_overrides:\n  material_ui: ^1.0.0\n"},
        "pubspec: dependency overrides",
    ),
    "top-level key": (
        {"pubspec.yaml": GOOD_PUBSPEC + "executables:\n  x: y\n"},
        "pubspec: top-level key",
    ),
    "bad name": ({"pubspec.yaml": _deps("  Evil-Pkg: ^1.0.0\n")}, "pubspec: bad name"),
    "no version": ({"pubspec.yaml": _deps("  evil:\n")}, "pubspec: not a version"),
    "too many": ({"pubspec.yaml": _deps(MANY)}, "pubspec: too many packages"),
    "yaml lock git": ({"pubspec.lock": YAML_LOCK_GIT}, "pubspec: lock source"),
    "yaml lock other host": ({"pubspec.lock": YAML_LOCK_OTHER_HOST}, "pubspec: lock source"),
    "json lock path": ({"pubspec.lock": JSON_LOCK_PATH}, "pubspec: lock source"),
    "overrides file top": (
        {"pubspec_overrides.yaml": "dependency_overrides: {}\n"},
        "pubspec: overrides file",
    ),
    "overrides file nested": (
        {"lib/deep/pubspec_overrides.yaml": "dependency_overrides: {}\n"},
        "pubspec: overrides file",
    ),
    "nested pubspec example": (  # close-out S4: pub resolves example/ by default
        {
            "example/pubspec.yaml": GOOD_PUBSPEC.replace(
                "  shared_preferences", "  evil:\n    git: x\n  shared_preferences"
            )
        },
        "pubspec: nested package",
    ),
    "nested pubspec deep": (
        {"lib/deep/pubspec.yaml": GOOD_PUBSPEC},
        "pubspec: nested package",
    ),
    "does not parse": ({"pubspec.yaml": "name: [unclosed\n  - : :\n"}, "pubspec: does not parse"),
    "not a mapping": ({"pubspec.yaml": "- a\n- b\n"}, "pubspec: does not parse"),
}


@pytest.mark.parametrize("case", list(CASES))
def test_a_refused_pubspec_fails_pub_get_and_starts_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str
) -> None:
    m = make_machine(tmp_path, monkeypatch)
    # the good workspace, with the lock `flutter create` writes, passes
    flutter_target.write_file(m.ws, "pubspec.lock", CREATE_LOCK)
    assert flutter_checks.check_pubspec(m.ws) is None
    files, detail = CASES[case]
    for rel, text in files.items():
        flutter_target.write_file(m.ws, rel, text)
    assert flutter_checks.check_pubspec(m.ws) == detail
    result = LiveFlutterKit(m.settings).check(m.request(only=None))
    items = result["items"]
    assert items[0] == {
        "name": "pub-get",
        "passed": False,
        "detail": detail,
        "seconds": items[0]["seconds"],
    }
    assert all(i["detail"] == "skipped" and not i["passed"] for i in items[1:]), items
    assert len(items) == 1 + 1 + 3 + 1 + 2
    assert "pub get" not in m.commands()
    assert m.tool_calls() == []  # nothing else ran either
    assert result["passed"] is False


def test_a_good_pubspec_passes_and_runs_pub_get_with_network(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # offline first; the network one when that fails (close-out S7)
    m = make_machine(tmp_path, monkeypatch, tool={"pub get --offline": {"first": {"rc": 69}}})
    flutter_target.write_file(m.ws, "pubspec.lock", CREATE_LOCK)
    result = LiveFlutterKit(m.settings).check(m.request())
    assert result["items"][0]["passed"] is True
    assert m.commands()[:2] == ["pub get --offline", "pub get"]
    # and a git package is still refused (so this test goes red with the switch-off too)
    flutter_target.write_file(m.ws, "pubspec.yaml", CASES["git"][0]["pubspec.yaml"])
    assert flutter_checks.check_pubspec(m.ws) == "pubspec: git package"
