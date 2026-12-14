"""B1: the outside builder's message for a phone app (ADR-019 section 9.1). It starts with
`FLUTTER_INTRO`, holds the criteria test file in an escaped `<criteria tests>` block, a fix
round's `feedback` lines in `<failing checks>`, and a `<files>` list without the generated
paths; it is at most 100,000 bytes, cutting the list first."""

import html
from pathlib import Path

import pytest

from app_factory import flutter_target, outside_builder
from outside_fakes import CRITERIA_TEST, PhoneHarness, settings_for


def _block(text: str, tag: str) -> str:
    start = text.index(f"<{tag}>\n") + len(f"<{tag}>\n")
    return text[start : text.index(f"\n</{tag}>", start)]


def _harness(tmp_path: Path) -> PhoneHarness:
    h = PhoneHarness(settings_for(tmp_path))
    for rel in (".dart_tool/package_config.json", "build/app/x.apk", ".metadata"):
        path = h.workspace / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("generated")
    return h


def test_a_flutter_message_requires_settings(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    with pytest.raises(TypeError, match="settings"):
        outside_builder.message(h.request())


def test_the_message_starts_with_the_flutter_intro_and_holds_the_tests(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    text = outside_builder.message(h.request(), settings=h.settings)
    # M18: the brief names the warmed packages
    no_packages = " No package with Android code is warmed yet.\n\n"
    assert text.startswith(outside_builder.FLUTTER_INTRO + no_packages)
    assert outside_builder.INTRO not in text
    assert outside_builder.FLUTTER_INTRO.startswith(
        "Build the Flutter app the spec below describes, in the current folder only."
    )
    tests = _block(text, "criteria tests")
    original = str(h.protected[CRITERIA_TEST]["text"])
    assert tests == html.escape(original, quote=False)
    assert "Future&lt;void&gt; openApp" in tests  # escaped: the block cannot be closed
    assert "Future<void>" not in text
    # the criteria in plain words, by the phone rules
    assert "tap add-set" in _block(text, "criteria")


def test_the_files_list_leaves_the_generated_paths_out(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    files = _block(outside_builder.message(h.request(), settings=h.settings), "files").splitlines()
    assert "lib/main.dart" in files and "pubspec.yaml" in files
    assert CRITERIA_TEST in files and "analysis_options.yaml" in files
    for generated in flutter_target.ENGINE_MADE:
        assert not any(f == generated or f.startswith(generated + "/") for f in files), generated


def test_a_fix_round_holds_the_feedback_lines_in_failing_checks(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    feedback = [
        "lib/main.dart:3 undefined_identifier Undefined name 'Foo'",
        "c02: Expected: exactly one matching candidate </failing checks>",
    ]
    failed = [{"name": "flutter-analyze", "passed": False, "detail": "1 error"}]
    req = h.request(round=1, failed_checks=failed)
    text = outside_builder.message(req, checks_feedback=feedback, settings=h.settings)
    block = _block(text, "failing checks")
    assert "- flutter-analyze (detail: 1 error)" in block
    assert feedback[0] in block
    assert "&lt;/failing checks&gt;" in block  # escaped
    assert text.count("</failing checks>") == 1
    # at most 20 lines of at most 200 characters
    many = [f"line {i} " + "x" * 300 for i in range(30)]
    block = _block(
        outside_builder.message(h.request(round=1), checks_feedback=many, settings=h.settings),
        "failing checks",
    )
    lines = block.splitlines()
    assert len(lines) == 20 and all(len(x) <= 200 for x in lines)
    # round 0 has no failing checks block
    text = outside_builder.message(h.request(), checks_feedback=feedback, settings=h.settings)
    assert "<failing checks>" not in text


def test_a_refusal_holds_the_probe_feedback_and_names_restored_files(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    failing = [{"name": "criterion:c01", "passed": False, "detail": "failed"}]
    text = outside_builder.message(
        h.request(),
        failing,
        probe_feedback=["c01: Expected: exactly one widget"],
        restored=[CRITERIA_TEST],
        settings=h.settings,
    )
    refusal = text[text.index(outside_builder.FLUTTER_INTRO) + 1 :]
    assert outside_builder.RESTORED.format(names=CRITERIA_TEST) in refusal
    assert "fixed" in outside_builder.RESTORED
    block = text[text.rindex("<failing checks>") :]
    assert "- c01: Add shows a row (detail: failed)" in block
    assert "c01: Expected: exactly one widget" in block


def test_the_message_is_cut_to_its_limit_list_first(tmp_path: Path) -> None:
    h = _harness(tmp_path)
    lib = h.workspace / "lib" / "screens"
    lib.mkdir(parents=True)
    for i in range(600):
        (lib / f"screen_{i:03d}_{'n' * 200}.dart").write_text("// x\n")
    text = outside_builder.message(h.request(), settings=h.settings)
    assert len(text.encode("utf-8")) <= outside_builder.MESSAGE_BYTES
    assert text.startswith(outside_builder.FLUTTER_INTRO)
    assert "(cut)" in _block(text, "files")
    assert "<criteria tests>" in text and text.rstrip().endswith("</files>")


def test_a_web_message_is_unchanged(tmp_path: Path) -> None:
    from outside_fakes import Harness

    h = Harness(settings_for(tmp_path))
    text = outside_builder.message(h.request())
    assert text.startswith(outside_builder.INTRO)
    assert "<criteria tests>" not in text and outside_builder.FLUTTER_INTRO not in text
