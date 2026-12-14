"""The `flutter-android` target's fixed parts (ADR-019 sections 6, 7.3, 9.2): the criteria
test file code writes, the protected files and their restore, the template app, and the
names the workspace checks know.

`generate` is pure and deterministic: the same criteria give the same bytes. No value of a
criterion reaches the Dart text as text: keys match `criteria.KEY` (checked again here) and
are written as plain single-quoted literals; every other value is written as
`String.fromCharCodes(const [<UTF-16 code units>])`, and `says` goes into a `//` comment
with every line-break and control character turned into a space (hard rule 6).

`check_protected` is the one function that restores the protected files; the outside
builder and the Flutter kit call it through this module, so a switch-off plugin patches
both (`off_rule11_criteria_tests`, ADR-019 section 16).
"""

import contextlib
import hashlib
import os
import re
import stat
import struct
import unicodedata
import zipfile
from collections.abc import Mapping
from pathlib import Path
from typing import Any

from app_factory import criteria

TARGET = "flutter-android"
CRITERIA_TEST = "test/factory_criteria_test.dart"
RED_PUB_GET = "pub get failed"
"""Red first's outcome for every criterion when `pub get --offline` failed in the
red-first skeleton (close-out N5): the tests never ran."""
"""The criteria test file, relative to the app's folder."""
PROTECTED: tuple[str, ...] = (CRITERIA_TEST, "analysis_options.yaml", ".gitignore")
"""The protected files (ADR-019 section 6.4), by hash from the tests stage on."""

_RES = "android/app/src/main/res"
ICON_FOREGROUND = f"{_RES}/drawable-nodpi/ic_launcher_foreground.png"
ICON_LEGACY = f"{_RES}/mipmap-xxxhdpi/ic_launcher.png"
ICON_ADAPTIVE = f"{_RES}/mipmap-anydpi-v26/ic_launcher.xml"
ICON_FILES: tuple[str, ...] = (ICON_FOREGROUND, ICON_LEGACY, ICON_ADAPTIVE)
"""The app's icon (ADR-021 section 4): the drawn image as the adaptive icon's foreground
and as the icon for Android before 8, and the adaptive icon's XML. Written by the icon
stage; after each builder step a changed or removed one is put back (`check_icon`). Not
`ENGINE_MADE`: they are hashed, listed and delivered like the app's own files."""
ICON_REMOVED: tuple[str, ...] = tuple(
    f"{_RES}/mipmap-{d}/ic_launcher.png" for d in ("mdpi", "hdpi", "xhdpi", "xxhdpi")
)
"""Flutter's own launcher icons, removed with the icon written, so Android scales the
xxxhdpi one."""
ICON_DIR = "icon"
"""The run's icon folder under its artifacts (`<artifacts>/<run_id>/icon/`)."""
ICON_STORE: dict[str, str] = {
    ICON_FOREGROUND: "icon.png",
    ICON_LEGACY: "icon.png",
    ICON_ADAPTIVE: "ic_launcher.xml",
}
"""Each icon file's copy in the run's icon folder (`<artifacts>/<run_id>/icon/`)."""
ICON_XML = """\
<?xml version="1.0" encoding="utf-8"?>
<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">
    <background><color android:color="{color}"/></background>
    <foreground><inset android:drawable="@drawable/ic_launcher_foreground" \
android:inset="19%"/></foreground>
</adaptive-icon>
"""
_COLOR = re.compile(r"^#[0-9A-F]{6}\Z")

ENGINE_MADE_DIRS: tuple[str, ...] = (
    ".dart_tool",
    "build",
    "android/.gradle",
    "android/.kotlin",
    "android/build",
)
ENGINE_MADE_FILES: tuple[str, ...] = (
    ".metadata",
    ".gitignore",
    ".flutter-plugins-dependencies",
    "android/local.properties",
    "android/.gitignore",
    "android/app/src/main/java/io/flutter/plugins/GeneratedPluginRegistrant.java",
)
ENGINE_MADE: tuple[str, ...] = ENGINE_MADE_DIRS + ENGINE_MADE_FILES
"""Entries Flutter and the engine make (ADR-019 section 9.2, spike F).
Neither refused nor removed for being dot entries; inside them only the
link, hard-link and special-file rules apply. Not counted, not hashed (the generated
paths)."""
FORBIDDEN: tuple[str, ...] = (
    "flutter_test_config.dart",
    "dart_test.yaml",
    "pubspec_overrides.yaml",
)
"""Names refused before and removed after at any depth (section 9.2): they wrap or skip
tests, or redirect packages. Besides, any `analysis_options.yaml` below the top."""
ANALYSIS_OPTIONS = "analysis_options.yaml"
EXTENSIONS = frozenset(
    {
        ".dart",
        ".yaml",
        ".json",
        ".xml",
        ".gradle",
        ".kts",
        ".properties",
        ".kt",
        ".java",
        ".png",
        ".md",
        ".txt",
        ".pro",
        ".jar",
        ".bat",
    }
)
NAMES = frozenset({"gradlew"})
"""Whole file names allowed in a phone app's workspace that have no extension (spike F:
the Gradle wrapper script)."""
MAX_FILES = 400
MAX_BYTES = 20_000_000
"""A phone app's workspace limits, generated paths not counted (reported only)."""

PACKAGE = "factory_app"
NAMESPACE = "dev.appfactory.factory_app"
"""Every phone app's Kotlin `namespace` and `MainActivity` package (ADR-029): the code
layout is the same in every app; only `applicationId` differs."""
LEGACY_APPLICATION_ID = NAMESPACE
"""The one application id every phone app had before M28 (ADR-021 B7). An app built then
keeps it until its next follow-up, which moves it to its own (`application_id`)."""
APPLICATION_ID_PREFIX = "dev.appfactory."
APPLICATION_ID_MAX = 100
GRADLE_FILES: tuple[str, ...] = ("android/app/build.gradle.kts", "android/app/build.gradle")
"""The app module's Gradle file as `flutter create` writes it (Kotlin script), or the
Groovy one of an older skeleton; the one that holds `applicationId`."""
APPLICATION_ID_CHANGED = "android: applicationId changed"
"""The checks' fixed reason when the workspace's `applicationId` is not the app's own
(ADR-029): the build is refused and the emulator never runs."""
APK_NOT_THE_APP = "the APK is not this app's package"
"""The fixed reason when an APK's own package name (`apk_package`) is not the run's
application id: nothing is installed (ADR-029, review)."""
_APP_ID_LINE = re.compile(r'^(\s*applicationId\s*=?\s*)"([^"\n]*)"([ \t]*(?://[^\n]*)?)$', re.M)
_PACKAGE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+\Z")
MANIFEST = "AndroidManifest.xml"
MANIFEST_MAX = 1 << 20
_APP_ID_TOKEN = re.compile(r"applicationId\w*")
_GRADLE_SKIP = frozenset({".gradle", ".kotlin", "build", ".cxx"})


def application_id(app_id: str) -> str:
    """The Android application id of the App Factory app `app_id` (ADR-029, M28 I1):
    `dev.appfactory.` plus the id lowercased with every character outside `[a-z0-9]`
    removed, `a` in front when that starts with a digit or is empty; at most 100
    characters. Derived, never stored: a rename or a follow-up cannot change it."""
    tail = re.sub(r"[^a-z0-9]", "", app_id.lower())
    if not tail or tail[0].isdigit():
        tail = "a" + tail
    return (APPLICATION_ID_PREFIX + tail)[:APPLICATION_ID_MAX]


def valid_package(package: object) -> bool:
    """An application id any `adb` argv may carry: lowercase segments, each starting with a
    letter, at least two, at most 100 characters."""
    return (
        isinstance(package, str)
        and len(package) <= APPLICATION_ID_MAX
        and _PACKAGE.match(package) is not None
    )


def adb_package(package: str) -> str:
    """`package` for an `adb` argv, or `ValueError`: the one gate every argv that names a
    package goes through (hard rule 3: no text from a workspace reaches a command
    unchecked)."""
    if not valid_package(package):
        raise ValueError("not an application id")
    return package


def _axml_string(data: bytes, pool: int, utf8: bool, start: int, index: int) -> str:
    count = struct.unpack_from("<I", data, pool + 8)[0]
    if not 0 <= index < count:
        raise ValueError("string index")
    at = pool + start + struct.unpack_from("<I", data, pool + 28 + 4 * index)[0]
    if utf8:
        n = data[at]
        at += 2 if n & 0x80 else 1  # the length in characters
        size = data[at]
        if size & 0x80:
            size = ((size & 0x7F) << 8) | data[at + 1]
            at += 1
        at += 1
        return data[at : at + size].decode("utf-8")
    n = struct.unpack_from("<H", data, at)[0]
    at += 2
    if n & 0x8000:
        n = ((n & 0x7FFF) << 16) | struct.unpack_from("<H", data, at)[0]
        at += 2
    return data[at : at + 2 * n].decode("utf-16-le")


def manifest_package(data: bytes) -> str | None:
    """The `package` attribute of the root `<manifest>` element of a compiled (binary XML)
    `AndroidManifest.xml`; None when it cannot be read. Stdlib only, every offset checked:
    the APK is a builder's output and is read as data."""
    try:
        if struct.unpack_from("<HH", data, 0)[0] != 0x0003:
            return None
        at = struct.unpack_from("<H", data, 2)[0]
        pool: int | None = None
        utf8 = False
        start = 0
        while at + 8 <= len(data):
            kind, head, size = struct.unpack_from("<HHI", data, at)
            if size < 8 or at + size > len(data):
                return None
            if kind == 0x0001 and pool is None:
                pool = at
                flags, start = struct.unpack_from("<II", data, at + 16)
                utf8 = bool(flags & (1 << 8))
            elif kind == 0x0102:  # the first start element: <manifest>
                if pool is None:
                    return None
                ext = at + head
                name = struct.unpack_from("<I", data, ext + 4)[0]
                if _axml_string(data, pool, utf8, start, name) != "manifest":
                    return None
                a_start, a_size, a_count = struct.unpack_from("<HHH", data, ext + 8)
                for i in range(a_count):
                    attr = ext + a_start + i * a_size
                    ns, a_name, raw = struct.unpack_from("<iII", data, attr)
                    if ns != -1 or _axml_string(data, pool, utf8, start, a_name) != "package":
                        continue
                    dtype, value = struct.unpack_from("<BI", data, attr + 15)
                    index = value if dtype == 0x03 else raw
                    return _axml_string(data, pool, utf8, start, index)
                return None
            at += size
    except (struct.error, IndexError, ValueError, UnicodeDecodeError):
        return None
    return None


def apk_package(apk: Path) -> str | None:
    """The package name the APK itself declares (its compiled manifest), when it is a
    valid application id; else None. The APK, not the Gradle text, is what `adb`
    installs, so every install checks this first (ADR-029, review)."""
    try:
        with zipfile.ZipFile(apk) as z:
            info = z.getinfo(MANIFEST)
            if info.file_size > MANIFEST_MAX:
                return None
            with z.open(info) as f:
                data = f.read(MANIFEST_MAX + 1)
    except (OSError, KeyError, zipfile.BadZipFile, RuntimeError, ValueError):
        return None
    if len(data) > MANIFEST_MAX:
        return None
    got = manifest_package(data)
    return got if valid_package(got) else None


def _gradle_file(ws: Path) -> tuple[str, str] | None:
    """`(rel, text)` of the app module's one Gradle file; None when there is none, both
    are there, or it cannot be read as a regular file."""
    found = [rel for rel in GRADLE_FILES if read_file(ws, rel) is not None]
    if len(found) != 1:
        return None
    data = read_file(ws, found[0])
    if data is None:
        return None
    return found[0], data.decode("utf-8", errors="replace")


def application_id_in(ws: Path) -> str | None:
    """The `applicationId` the workspace's app module sets, when it sets it once as a
    plain string literal; else None."""
    got = _gradle_file(ws)
    if got is None:
        return None
    lines = _APP_ID_LINE.findall(got[1])
    if len(lines) != 1 or len(_APP_ID_TOKEN.findall(got[1])) != 1:
        return None
    return str(lines[0][1])


def set_application_id(ws: Path, app_application_id: str) -> bool:
    """Write `app_application_id` into the app module's one `applicationId = "..."` line
    (a new app's skeleton, or an app built before M28 on its first follow-up). True when
    the file changed; False when it already had it or has no such single line."""
    got = _gradle_file(ws)
    if got is None:
        return False
    rel, text = got
    if len(_APP_ID_LINE.findall(text)) != 1:
        return False
    new = _APP_ID_LINE.sub(
        lambda m: f'{m.group(1)}"{app_application_id}"{m.group(3)}', text, count=1
    )
    if new == text:
        return False
    write_file(ws, rel, new)
    return True


def _android_gradle_texts(ws: Path) -> list[tuple[str, str]]:
    """Every `.gradle` and `.kts` file under `android/` (generated folders skipped, links
    never followed), as `(rel, text)`."""
    root = Path(os.path.realpath(ws))
    out: list[tuple[str, str]] = []
    for here, dirs, files in os.walk(root / "android", followlinks=False):
        dirs[:] = sorted(d for d in dirs if d not in _GRADLE_SKIP)
        for name in sorted(files):
            if not name.endswith((".gradle", ".kts")):
                continue
            rel = (Path(here) / name).relative_to(root).as_posix()
            data = read_file(root, rel)
            if data is not None:
                out.append((rel, data.decode("utf-8", errors="replace")))
    return out


def check_application_id(ws: Path, expected: str) -> str | None:
    """M28 I2: None when the app module sets `applicationId` to `expected`, once, and no
    other Gradle file under `android/` names an application id (no `applicationIdSuffix`,
    no second `applicationId`); else `APPLICATION_ID_CHANGED`."""
    if application_id_in(ws) != expected:
        return APPLICATION_ID_CHANGED
    own = _gradle_file(ws)
    for rel, text in _android_gradle_texts(ws):
        if own is not None and rel == own[0]:
            continue
        if _APP_ID_TOKEN.search(text):
            return APPLICATION_ID_CHANGED
    return None


MAIN_DART = """\
import 'package:flutter/widgets.dart';

void main() {
  runApp(const FactoryApp());
}

class FactoryApp extends StatelessWidget {
  const FactoryApp({super.key});

  @override
  Widget build(BuildContext context) {
    return const ColoredBox(color: Color(0xFFFFFFFF));
  }
}
"""
"""`lib/main.dart` of a new app (ADR-019 section 6.1): `FactoryApp` with a `const`
constructor, showing an empty screen."""

DEFAULT_GITIGNORE = """\
# Written by App Factory.
.dart_tool/
build/
.flutter-plugins
.flutter-plugins-dependencies
"""
"""Written when an app has no `.gitignore` at the tests stage: it keeps `build/` and
`.dart_tool/` out of the delivered commit."""

HEADER = """\
// Written by App Factory from the approved criteria.
// App Factory restores this file if it changes.
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:factory_app/main.dart';

Future<void> openApp(WidgetTester tester) async {
  tester.view.physicalSize = const Size(1080, 2400);
  tester.view.devicePixelRatio = 2.625;
  addTearDown(tester.view.reset);
  await tester.pumpWidget(const FactoryApp());
  await tester.pumpAndSettle();
}

Finder keyed(String key) => find.byKey(ValueKey<String>(key));

Finder keyedPrefix(String prefix) => find.byWidgetPredicate((w) =>
    w.key is ValueKey<String> &&
    (w.key! as ValueKey<String>).value.startsWith(prefix));

Finder hasText(String key, String part) => find.descendant(
    of: keyed(key), matching: find.textContaining(part), matchRoot: true);

Future<void> fillKey(WidgetTester tester, String key, String value) async {
  final field = find.descendant(
      of: keyed(key), matching: find.byType(EditableText), matchRoot: true);
  await tester.enterText(field.first, value);
  await tester.pumpAndSettle();
}

Future<void> tapKey(WidgetTester tester, String key) async {
  await tester.ensureVisible(keyed(key));
  await tester.tap(keyed(key));
  await tester.pumpAndSettle();
}

void main() {
"""
"""ADR-019 section 6.2's header, verbatim."""

_ID = re.compile(r"^c\d\d\Z")
_COMMENT_BREAKS = frozenset({"Cc", "Cf", "Zl", "Zp"})


# --- the generator (section 6.2) ---


def _key(value: Any) -> str:
    """A widget key as a Dart literal; a value outside `criteria.KEY` is a ValueError."""
    if not isinstance(value, str) or not criteria.KEY.match(value):
        raise ValueError("criteria: a key is not a widget key")
    return f"'{value}'"


def _codes(value: Any) -> str:
    """`value` as `String.fromCharCodes(const [...])` of its UTF-16 code units."""
    data = str(value).encode("utf-16-le")
    units = [int.from_bytes(data[i : i + 2], "little") for i in range(0, len(data), 2)]
    return "String.fromCharCodes(const [" + ", ".join(str(u) for u in units) + "])"


def comment_text(text: str) -> str:
    """`text` for a one-line `//` comment: every character of Unicode categories Cc, Cf, Zl
    and Zp (line feed, carriage return, U+2028, U+2029, U+0085, tab, NUL...) a space."""
    return "".join(" " if unicodedata.category(ch) in _COMMENT_BREAKS else ch for ch in text)


def _count(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError("criteria: a count is not an integer")
    if not 0 <= value <= criteria.COUNT_MAX:
        raise ValueError("criteria: a count is out of range")
    return value


def _step_line(step: dict[str, Any]) -> str:
    if "fill" in step:
        return f"await fillKey(tester, {_key(step['fill'])}, {_codes(step.get('value', ''))});"
    if "click" in step:
        return f"await tapKey(tester, {_key(step['click'])});"
    raise ValueError("criteria: a step a widget test cannot run")


def _expect_line(exp: dict[str, Any]) -> str:
    if "visible" in exp:
        return f"expect(keyed({_key(exp['visible'])}), findsOneWidget);"
    if "absent" in exp:
        return f"expect(keyed({_key(exp['absent'])}), findsNothing);"
    if "text" in exp:
        part = _codes(exp.get("contains", ""))
        return f"expect(hasText({_key(exp['text'])}, {part}), findsWidgets);"
    if "count" in exp:
        n = _count(exp.get("equals"))
        return f"expect(keyedPrefix({_key(exp['count'])}), findsNWidgets({n}));"
    raise ValueError("criteria: an expectation a widget test cannot check")


def _block(c: dict[str, Any]) -> str:
    cid = c.get("id")
    if not isinstance(cid, str) or not _ID.match(cid):
        raise ValueError("criteria: an id is not cNN")
    lines = [
        f"  // {cid}: {comment_text(str(c.get('says', '')))}",
        f"  testWidgets('{cid}', (tester) async {{",
        "    await openApp(tester);",
        *(f"    {_step_line(s)}" for s in c.get("steps") or []),
        *(f"    {_expect_line(e)}" for e in c.get("expect") or []),
        "  });",
    ]
    return "\n".join(lines) + "\n"


def generate(crits: list[dict[str, Any]]) -> str:
    """The criteria test file for `crits` (ADR-019 section 6.2): the header verbatim, one
    `testWidgets('<id>', ...)` per criterion in order with one line per part (section 3's
    table), then `}`. Pure and deterministic. A key outside the pattern, an id that is not
    `cNN` or a part a widget test cannot run is a ValueError (a tampered record cannot
    write Dart)."""
    return HEADER + "\n".join(_block(c) for c in crits) + "}\n"


def ids_in(text: str) -> list[str]:
    """The ids of the `testWidgets('<id>', ...)` lines of a generated file, in order."""
    return re.findall(r"^  testWidgets\('(c\d\d)', ", text, flags=re.MULTILINE)


# --- the protected files (sections 6.4, 7.3) ---


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


_DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC


def _drop(dfd: int, name: str) -> None:
    """Remove the entry `name` of the folder held as `dfd`, never following a link."""
    from app_factory import outside_builder  # outside_builder imports this module

    outside_builder._remove_at(dfd, name)


def _parent_fd(root: Path, rel: str, *, make: bool) -> int | None:
    """A handle on the folder of `rel` under `root`, walked part by part with `O_NOFOLLOW`:
    a part that is not a real folder is removed and made again (`make`), else None."""
    fd = os.open(root, _DIR_FLAGS)
    for part in Path(rel).parts[:-1]:
        try:
            info = os.stat(part, dir_fd=fd, follow_symlinks=False)
            is_dir = stat.S_ISDIR(info.st_mode)
        except FileNotFoundError:
            info, is_dir = None, False
        if not is_dir:
            if not make:
                os.close(fd)
                return None
            if info is not None:
                _drop(fd, part)
            os.mkdir(part, 0o755, dir_fd=fd)
        try:
            nxt = os.open(part, _DIR_FLAGS, dir_fd=fd)
        finally:
            os.close(fd)
        fd = nxt
    return fd


def _read_regular(dfd: int, name: str) -> bytes | None:
    """The bytes of `name` when it is a regular file with one link; else None."""
    try:
        info = os.stat(name, dir_fd=dfd, follow_symlinks=False)
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        return None
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC, dir_fd=dfd)
    with os.fdopen(fd, "rb") as f:
        return f.read()


def _exists(dfd: int, name: str) -> bool:
    try:
        os.stat(name, dir_fd=dfd, follow_symlinks=False)
    except FileNotFoundError:
        return False
    return True


def write_file(root: Path, rel: str, text: str) -> None:
    """Write `text` to `root/rel` never following a link: a parent that is not a real
    folder, or whatever stands at `rel`, is removed first; mode 0644."""
    write_bytes(root, rel, text.encode("utf-8"))


def write_bytes(root: Path, rel: str, data: bytes) -> None:
    """Write `data` to `root/rel` as `write_file` does: never following a link, mode
    0644."""
    dfd = _parent_fd(root, rel, make=True)
    assert dfd is not None
    name = Path(rel).name
    try:
        if _exists(dfd, name):
            _drop(dfd, name)
        fd = os.open(
            name,
            os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
            0o644,
            dir_fd=dfd,
        )
        with os.fdopen(fd, "wb") as f:
            os.fchmod(f.fileno(), 0o644)
            f.write(data)
    finally:
        os.close(dfd)


def _remove(root: Path, rel: str) -> bool:
    """Remove `root/rel` if it is there (never following a link); True when it was."""
    dfd = _parent_fd(root, rel, make=False)
    if dfd is None:
        return False
    try:
        name = Path(rel).name
        if not _exists(dfd, name):
            return False
        _drop(dfd, name)
        return True
    finally:
        os.close(dfd)


def remove_file(root: Path, rel: str) -> bool:
    """Remove `root/rel` if it is there, never following a link; True when it was."""
    return _remove(root, rel)


def read_file(root: Path, rel: str) -> bytes | None:
    """The bytes of `root/rel` when every part is a real folder and it is a regular file
    with one link; else None."""
    try:
        dfd = _parent_fd(root, rel, make=False)
    except OSError:
        return None
    if dfd is None:
        return None
    try:
        return _read_regular(dfd, Path(rel).name)
    except OSError:
        return None
    finally:
        os.close(dfd)


def protect(ws: Path, test_text: str) -> dict[str, dict[str, Any]]:
    """At the tests stage (section 6.4): write the criteria test file into the workspace
    and fix the protected files' texts. `.gitignore` absent gets `DEFAULT_GITIGNORE`; a
    file that is not UTF-8 is rewritten as read with replacement characters; an absent
    `analysis_options.yaml` is protected as absent (`text` and `sha256` None: one that
    appears later is removed). Returns `{path: {"text", "sha256"}}` for the state."""
    root = ws.resolve()
    out: dict[str, dict[str, Any]] = {}
    for rel in PROTECTED:
        if rel == CRITERIA_TEST:
            text: str | None = test_text
        else:
            data = read_file(root, rel)
            if data is None and rel == ".gitignore":
                text = DEFAULT_GITIGNORE
            elif data is None:
                _remove(root, rel)  # a link or a folder by that name: not the file
                text = None
            else:
                text = data.decode("utf-8", errors="replace")
        if text is not None and read_file(root, rel) != text.encode("utf-8"):
            write_file(root, rel, text)
        out[rel] = {"text": text, "sha256": None if text is None else sha256_text(text)}
    return out


def check_protected(ws: Path, protected: dict[str, Any]) -> list[str]:
    """Hash each protected file and restore a changed or deleted one byte for byte from
    `protected` (the state's copy; section 7.3); a file protected as absent that appeared
    is removed. Returns the names restored, in `PROTECTED` order. Never follows a link.
    Called through this module (a switch-off plugin patches it)."""
    root = ws.resolve()
    restored: list[str] = []
    for rel in sorted(protected, key=lambda r: PROTECTED.index(r) if r in PROTECTED else 99):
        entry = protected.get(rel) or {}
        text = entry.get("text")
        try:
            if text is None:
                if _remove(root, rel):
                    restored.append(rel)
                continue
            data = read_file(root, rel)
            if data is not None and hashlib.sha256(data).hexdigest() == entry.get("sha256"):
                continue
            write_file(root, rel, str(text))
            restored.append(rel)
        except OSError:
            with contextlib.suppress(OSError):
                write_file(root, rel, str(text))
            restored.append(rel)
    return restored


def icon_xml(color: str) -> str:
    """The adaptive icon's XML (ADR-021 section 4), exactly: `color` is `#RRGGBB`."""
    if not _COLOR.fullmatch(color):
        raise ValueError("not a colour")
    return ICON_XML.format(color=color)


def _stored(store: Path, rel: str, sha: str) -> bytes | None:
    """The kept copy of `rel` in the run's icon folder, only when it hashes to `sha`."""
    name = ICON_STORE.get(rel)
    if name is None:
        return None
    try:
        fd = os.open(store / name, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    except OSError:
        return None
    with os.fdopen(fd, "rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            return None
        data = f.read()
    return data if hashlib.sha256(data).hexdigest() == sha else None


def check_icon(ws: Path, files: Mapping[str, Any], store: Path) -> list[str]:
    """After a builder step (ADR-021 section 4): hash each icon file and put a changed or
    removed one back byte for byte from the run's icon folder, never following a link.
    `files` is the state's `icon.files` (`{path: sha256}`); a copy in `store` that does not
    hash to it is not used. With the icon set, a re-added `ICON_REMOVED` file (Flutter's
    smaller icons) is removed again, never following a link (M18 close-out item 5).
    Returns the names put back, in `ICON_FILES` order, then those removed, in
    `ICON_REMOVED` order. Called through this module."""
    root = ws.resolve()
    restored: list[str] = []
    for rel in ICON_FILES:
        sha = files.get(rel)
        if not isinstance(sha, str):
            continue
        try:
            data = read_file(root, rel)
        except OSError:
            data = None
        if data is not None and hashlib.sha256(data).hexdigest() == sha:
            continue
        kept = _stored(store, rel, sha)
        if kept is None:
            continue
        with contextlib.suppress(OSError):
            write_bytes(root, rel, kept)
            restored.append(rel)
    if any(isinstance(files.get(rel), str) for rel in ICON_FILES):
        for rel in ICON_REMOVED:
            with contextlib.suppress(OSError):
                if _remove(root, rel):
                    restored.append(rel)
    return restored
