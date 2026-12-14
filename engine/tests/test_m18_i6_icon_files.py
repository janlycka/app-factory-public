"""I6 (ADR-021 section 4): the engine writes the three `ICON_FILES` (the XML exactly as
ADR-021, with the top-left pixel's colour) and removes the mdpi to xxhdpi
`ic_launcher.png`. A builder step that changes or removes an icon file is followed by a
byte-level restore (never following a link). That restore does not trip the loop guard
(any other file put back still does), and the hash pass does not skip these files. The
phone brief names them as fixed."""

import hashlib
import os
from pathlib import Path
from typing import Any

import pytest

from app_factory import builder, flutter_target, icons, outside_builder
from app_factory.errors import GuardStopError
from app_factory.outside_builder import OutsideBuilder
from icon_fakes import ICON, png
from outside_fakes import (
    PHONE_PASS,
    PhoneHarness,
    oc_step,
    oc_text,
    settings_for,
    stand_in,
    write_phone_main,
)

RES = "android/app/src/main/res"
XML = (
    '<?xml version="1.0" encoding="utf-8"?>\n'
    '<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">\n'
    '    <background><color android:color="#123456"/></background>\n'
    '    <foreground><inset android:drawable="@drawable/ic_launcher_foreground"'
    ' android:inset="19%"/></foreground>\n'
    "</adaptive-icon>\n"
)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_i6_the_three_files_and_not_engine_made() -> None:
    assert (
        f"{RES}/drawable-nodpi/ic_launcher_foreground.png",
        f"{RES}/mipmap-xxxhdpi/ic_launcher.png",
        f"{RES}/mipmap-anydpi-v26/ic_launcher.xml",
    ) == flutter_target.ICON_FILES
    for rel in flutter_target.ICON_FILES:
        assert rel not in flutter_target.ENGINE_MADE
        assert not any(rel.startswith(d + "/") for d in flutter_target.ENGINE_MADE_DIRS)
        assert rel not in flutter_target.PROTECTED
    assert (
        tuple(f"{RES}/mipmap-{d}/ic_launcher.png" for d in ("mdpi", "hdpi", "xhdpi", "xxhdpi"))
        == flutter_target.ICON_REMOVED
    )


def _ws(tmp_path: Path) -> Path:
    ws = tmp_path / "ws"
    for rel in flutter_target.ICON_REMOVED:
        (ws / rel).parent.mkdir(parents=True, exist_ok=True)
        (ws / rel).write_bytes(b"flutter's icon")
    return ws


def test_i6_the_engine_writes_the_files_and_removes_the_smaller_ones(tmp_path: Path) -> None:
    ws = _ws(tmp_path)
    store = tmp_path / "store"
    files = icons.write_files(ws, ICON, store)
    fg, legacy, adaptive = flutter_target.ICON_FILES
    assert (ws / fg).read_bytes() == ICON and (ws / legacy).read_bytes() == ICON
    assert (ws / adaptive).read_text() == XML  # the ADR's XML, top-left #123456
    assert flutter_target.icon_xml("#123456") == XML
    for rel in flutter_target.ICON_REMOVED:
        assert not (ws / rel).exists(), rel
    assert files == {fg: _sha(ICON), legacy: _sha(ICON), adaptive: _sha(XML.encode())}
    assert not (ws / "assets").exists()
    # the bytes are kept beside the run, outside the workspace
    assert (store / "icon.png").read_bytes() == ICON
    assert (store / "ic_launcher.xml").read_text() == XML
    for rel in flutter_target.ICON_FILES:
        assert ((ws / rel).stat().st_mode & 0o777) == 0o644


def test_i6_another_colour(tmp_path: Path) -> None:
    ws = _ws(tmp_path)
    icons.write_files(ws, png(512, ctype=6, corner=(0, 128, 255, 255)), tmp_path / "s")
    assert '<color android:color="#0080FF"/>' in (ws / flutter_target.ICON_ADAPTIVE).read_text()


def test_i6_a_changed_or_removed_file_is_restored_byte_for_byte(tmp_path: Path) -> None:
    ws = _ws(tmp_path)
    store = tmp_path / "store"
    files = icons.write_files(ws, ICON, store)
    fg, _legacy, adaptive = flutter_target.ICON_FILES
    (ws / fg).write_bytes(b"other")
    (ws / adaptive).unlink()
    assert flutter_target.check_icon(ws, files, store) == [fg, adaptive]
    assert (ws / fg).read_bytes() == ICON and (ws / adaptive).read_text() == XML
    assert flutter_target.check_icon(ws, files, store) == []


def test_i6_the_restore_never_follows_a_link(tmp_path: Path) -> None:
    ws = _ws(tmp_path)
    store = tmp_path / "store"
    files = icons.write_files(ws, ICON, store)
    outside = tmp_path / "outside.png"
    outside.write_bytes(b"keep me")
    legacy = ws / flutter_target.ICON_LEGACY
    legacy.unlink()
    legacy.symlink_to(outside)
    folder = ws / flutter_target.ICON_ADAPTIVE
    folder.unlink()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    folder.parent.rmdir()
    folder.parent.symlink_to(elsewhere)
    restored = flutter_target.check_icon(ws, files, store)
    assert restored == [flutter_target.ICON_LEGACY, flutter_target.ICON_ADAPTIVE]
    assert outside.read_bytes() == b"keep me"
    assert list(elsewhere.iterdir()) == []
    assert not legacy.is_symlink() and legacy.read_bytes() == ICON
    assert not folder.parent.is_symlink() and folder.read_text() == XML


def test_i6_a_store_that_changed_is_not_copied_in(tmp_path: Path) -> None:
    ws = _ws(tmp_path)
    store = tmp_path / "store"
    files = icons.write_files(ws, ICON, store)
    (store / "icon.png").write_bytes(b"swapped")
    (ws / flutter_target.ICON_FOREGROUND).write_bytes(b"builder's")
    flutter_target.check_icon(ws, files, store)
    assert (ws / flutter_target.ICON_FOREGROUND).read_bytes() != b"swapped"


def test_i6_the_hash_pass_and_the_file_list_count_them(tmp_path: Path) -> None:
    ws = _ws(tmp_path)
    icons.write_files(ws, ICON, tmp_path / "store")
    hashed = outside_builder._hashes(ws, flutter_target.TARGET)
    listed = outside_builder.flutter_files(ws)
    for rel in flutter_target.ICON_FILES:
        assert hashed[rel] == _sha((ws / rel).read_bytes())
        assert rel in listed


def test_i6_the_phone_brief_names_them_as_fixed() -> None:
    for rel in flutter_target.ICON_FILES:
        assert f"`{rel}`" in outside_builder.FLUTTER_INTRO


# --- after each builder step, and the loop guard ---


def _setup(tmp_path: Path, plan: list[list[list[Any]]]) -> tuple[PhoneHarness, Any, dict[str, str]]:
    fake = stand_in(tmp_path / "bin", plan)
    settings = settings_for(tmp_path, fake.program)
    h = PhoneHarness(settings)
    files = icons.write_files(h.workspace, ICON, h.artifacts / icons.ICON_DIR)
    return h, fake, files


def _earlier(rel: str, *texts: str) -> list[dict[str, Any]]:
    """Earlier invocations of the run (the guard's trace spans it) that wrote `rel`."""
    return [
        {
            "message": f"m{i}",
            "changed": {builder.path_hash(rel): _sha(t.encode())},
            "passing": None,
            "failed": [],
            "total": None,
        }
        for i, t in enumerate(texts)
    ]


def _plan(rel: str, last: str = PHONE_PASS) -> list[list[list[Any]]]:
    """Two invocations writing `rel` as "A" then "B"; the second claim passes `last`."""
    return [
        [write_phone_main("c01"), ["write", rel, "A"], oc_text("not yet"), oc_step()],
        [write_phone_main(last), ["write", rel, "B"], oc_text("done"), oc_step()],
    ]


def test_i6_each_step_is_followed_by_a_restore(tmp_path: Path) -> None:
    rel = flutter_target.ICON_ADAPTIVE
    h, fake, files = _setup(tmp_path, _plan(rel))
    seen: list[bytes] = []
    inner = h.kit.check

    def spy(req: Any) -> dict[str, Any]:
        seen.append((req.workspace / rel).read_bytes())
        return inner(req)

    h.kit.check = spy  # type: ignore[method-assign]
    result = OutsideBuilder("opencode", fake.program, h.settings).build(h.request(icon=files))
    assert result["status"] == "done" and fake.count == 2
    assert (h.workspace / rel).read_text() == XML
    assert seen == [XML.encode(), XML.encode()]  # put back before each probe
    # not a change of the criteria tests: no restore counted, no event
    assert result["protected_restored"] == 0
    assert h.sink.record.of("criteria_tests_restored") == []


def test_i6_the_icon_restore_does_not_trip_the_loop_guard(tmp_path: Path) -> None:
    rel = flutter_target.ICON_ADAPTIVE
    # both claims refused, so the guard checks both steps
    h, fake, files = _setup(tmp_path, _plan(rel, last="c01"))
    earlier = _earlier(rel, "A", "B")
    ob = OutsideBuilder("opencode", fake.program, h.settings, earlier=earlier)
    result = ob.build(h.request(icon=files))
    assert result["status"] == "incomplete" and fake.count == 2
    assert all(row["guard"] is None for row in h.steps)


def test_i6_any_other_file_put_back_still_trips_it(tmp_path: Path) -> None:
    rel = "lib/extra.dart"
    h, fake, files = _setup(tmp_path, _plan(rel, last="c01"))
    earlier = _earlier(rel, "A", "B")
    ob = OutsideBuilder("opencode", fake.program, h.settings, earlier=earlier)
    with pytest.raises(GuardStopError) as caught:
        ob.build(h.request(icon=files))
    assert caught.value.kind == "loop:file"


def test_i6_no_icon_yet_means_nothing_to_restore(tmp_path: Path) -> None:
    rel = flutter_target.ICON_ADAPTIVE
    fake = stand_in(tmp_path / "bin", [[write_phone_main(PHONE_PASS), ["write", rel, "mine"],
                                        oc_text("done"), oc_step()]])  # fmt: skip
    h = PhoneHarness(settings_for(tmp_path, fake.program))
    result = OutsideBuilder("opencode", fake.program, h.settings).build(h.request())
    assert result["status"] == "done"
    assert (h.workspace / rel).read_text() == "mine"


# --- M18 close-out item 5: Flutter's smaller icons stay removed ---


def test_i6_readded_smaller_icons_are_removed_again(tmp_path: Path) -> None:
    """With the icon set, a re-added mdpi to xxhdpi `ic_launcher.png` is removed again
    after the step, never following a link; the names removed follow the ones put back."""
    ws = _ws(tmp_path)
    store = tmp_path / "store"
    files = icons.write_files(ws, ICON, store)
    mdpi, hdpi, xhdpi, _xxhdpi = flutter_target.ICON_REMOVED
    (ws / mdpi).write_bytes(b"builder's icon")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "ic_launcher.png").write_bytes(b"keep me")
    (ws / hdpi).symlink_to(outside / "ic_launcher.png")  # a link at the name
    (ws / xhdpi).parent.rmdir()
    (ws / xhdpi).parent.symlink_to(outside)  # a linked folder: never walked into
    fg = flutter_target.ICON_FOREGROUND
    (ws / fg).write_bytes(b"other")
    assert flutter_target.check_icon(ws, files, store) == [fg, mdpi, hdpi]
    assert not (ws / mdpi).exists()
    assert not os.path.lexists(ws / hdpi)
    assert (outside / "ic_launcher.png").read_bytes() == b"keep me"
    assert (ws / fg).read_bytes() == ICON
    assert flutter_target.check_icon(ws, files, store) == []


def test_i6_without_an_icon_the_smaller_icons_stay(tmp_path: Path) -> None:
    ws = _ws(tmp_path)
    assert flutter_target.check_icon(ws, {}, tmp_path / "store") == []
    for rel in flutter_target.ICON_REMOVED:
        assert (ws / rel).read_bytes() == b"flutter's icon"


def test_i6_removing_a_readded_smaller_icon_does_not_trip_the_loop_guard(
    tmp_path: Path,
) -> None:
    rel = flutter_target.ICON_REMOVED[1]
    h, fake, files = _setup(tmp_path, _plan(rel, last="c01"))
    earlier = _earlier(rel, "A", "B")
    ob = OutsideBuilder("opencode", fake.program, h.settings, earlier=earlier)
    result = ob.build(h.request(icon=files))
    assert result["status"] == "incomplete" and fake.count == 2
    assert all(row["guard"] is None for row in h.steps)
    assert not (h.workspace / rel).exists()


def test_i6_an_icon_file_not_put_back_still_counts_for_the_loop_guard(
    tmp_path: Path,
) -> None:
    """Icon paths leave the loop guard's facts only when the engine undid the change: with
    no usable copy to restore from, the builder's writes count like any other file's."""
    rel = flutter_target.ICON_ADAPTIVE
    h, fake, files = _setup(tmp_path, _plan(rel, last="c01"))
    (h.artifacts / icons.ICON_DIR / "ic_launcher.xml").write_text("swapped")
    earlier = _earlier(rel, "A", "B")
    ob = OutsideBuilder("opencode", fake.program, h.settings, earlier=earlier)
    with pytest.raises(GuardStopError) as caught:
        ob.build(h.request(icon=files))
    assert caught.value.kind == "loop:file"
