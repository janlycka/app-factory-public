"""The Flutter checks on the real tools (ADR-019 sections 5 to 8): `LiveFlutterKit`, the
pubspec check before `pub get`, the parsers of `dart analyze --format=machine` and of the
JSON test reporter, and `TIMEOUTS`.

Every check is a fixed command with fixed argv (hard rule 3), run in the sandbox through
`flutter_env` (hard rules 2 and 9). The protected files are checked first and right before
and after every sandboxed command (`flutter_target.check_protected`, through its module),
and the workspace check runs after each (`outside_builder.check_workspace`, through its
module). Command output is parsed into fixed details and capped `feedback` lines and is
never stored raw (hard rule 10). The emulator is `flutter_device`.

The reporter's and the analyzer's formats are spike F's
(`docs/spikes/M16-flutter-sandbox.md` section 4).
"""

import hashlib
import json
import os
import re
import shutil
import stat
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from app_factory import (
    config,
    criteria,
    flutter_device,
    flutter_env,
    flutter_target,
    outside_builder,
)
from app_factory.config import Settings
from app_factory.errors import FlutterStopError
from app_factory.plugs import CheckRequest

TIMEOUTS: dict[str, float] = {
    "create": 120.0,
    "pub_get": 180.0,
    "pub_get_offline": 60.0,
    "analyze": 180.0,
    "test": 300.0,
    "build": 900.0,
    "emulator_lock": 600.0,
    "emulator_boot": 300.0,
    "install": 120.0,
    "start": 90.0,
    "screenshot": 30.0,
    "setup_build": 1800.0,
}
"""Per-command timeouts in seconds (ADR-019 section 10), each capped by the run's time
left. "start" covers `am start -W` and the first frame."""

CREATE: tuple[str, ...] = (
    "create",
    "--platforms=android",
    "--org=dev.appfactory",
    f"--project-name={flutter_target.PACKAGE}",
    "--empty",
    "--no-pub",
    ".",
)
CREATE_REMOVE: tuple[str, ...] = (
    "README.md",
    ".idea",
    f"{flutter_target.PACKAGE}.iml",
    f"android/{flutter_target.PACKAGE}_android.iml",
)
"""What `flutter create` writes that a factory app does not keep (spike F)."""
PUB_GET: tuple[str, ...] = ("pub", "get", "--no-example")
PUB_GET_OFFLINE: tuple[str, ...] = ("pub", "get", "--offline", "--no-example")
"""`--no-example`: pub would also resolve an `example/` package by default, which the
pubspec check does not read (close-out S4)."""
ANALYZE: tuple[str, ...] = ("analyze", "--format=machine")
TEST: tuple[str, ...] = ("test", "--no-pub", "--reporter=json", "--timeout=60s")
BUILD: tuple[str, ...] = (
    "build",
    "apk",
    "--debug",
    "--no-pub",
    "--target-platform=android-x64",
)
BUILD_ARM64: tuple[str, ...] = (*BUILD[:-1], "--target-platform=android-arm64")
APK = flutter_device.APK

PUBSPEC_KEYS = frozenset(
    {
        "name",
        "description",
        "version",
        "publish_to",
        "environment",
        "dependencies",
        "dev_dependencies",
        "flutter",
    }
)
PACKAGE_NAME = re.compile(r"^[a-z][a-z0-9_]{0,63}\Z")
PACKAGES_MAX = 30
PUB_DEV = "https://pub.dev"
OVERRIDES = "pubspec_overrides.yaml"
BUILDER_TEST = re.compile(r"^[a-z0-9_/]+_test\.dart\Z")
FEEDBACK_LINES = 20
FEEDBACK_CHARS = 200
ERROR_LINES = 3

NO_PUBSPEC = "pubspec: missing"
BAD_PUBSPEC = "pubspec: does not parse"
TOP_KEY = "pubspec: top-level key"
OVERRIDES_KEY = "pubspec: dependency overrides"
GIT_PACKAGE = "pubspec: git package"
PATH_PACKAGE = "pubspec: path package"
HOSTED_PACKAGE = "pubspec: hosted package"
BAD_ENTRY = "pubspec: not a version"
BAD_NAME = "pubspec: bad name"
TOO_MANY = "pubspec: too many packages"
BAD_LOCK = "pubspec: lock does not parse"
LOCK_SOURCE = "pubspec: lock source"
OVERRIDES_FILE = "pubspec: overrides file"
NESTED = "pubspec: nested package"
GENERATED = frozenset({".git", ".dart_tool", "build"})
"""Top-level folders the nested-package walk skips: the repository and what the tools
write; pub resolves no package there."""

FAILED = "failed"
SKIPPED = "skipped"
TIMEOUT = "timeout"
NO_TEST = "no test"
LOAD_ERROR = "load error"
TESTS_CHANGED = "tests changed"
NEEDS_DOWNLOAD = "needs a download"
SKELETON_FAILED = "flutter: the skeleton could not be made"


# --- the pubspec check (section 5) ---


def _read_regular(ws: Path, rel: str) -> bytes | None:
    return flutter_target.read_file(ws, rel)


def _overrides_anywhere(ws: Path) -> bool:
    """A `pubspec_overrides.yaml` anywhere in the workspace (links not followed)."""
    for here, dirs, names in os.walk(ws, followlinks=False):
        if Path(here) == ws:
            dirs[:] = [d for d in dirs if d != ".git"]
        if OVERRIDES in names or OVERRIDES in dirs:
            return True
    return False


def _nested_pubspec(ws: Path) -> bool:
    """A `pubspec.yaml` below the top (links not followed; `.git`, `.dart_tool` and
    `build` at the top skipped): pub could resolve it as another package (close-out S4)."""
    for here, dirs, names in os.walk(ws, followlinks=False):
        if Path(here) == ws:
            dirs[:] = [d for d in dirs if d not in GENERATED]
            continue
        if "pubspec.yaml" in names:
            return True
    return False


def _entry_reason(value: Any) -> str | None:
    if isinstance(value, str) and value.strip():
        return None
    if isinstance(value, dict):
        if "git" in value:
            return GIT_PACKAGE
        if "path" in value:
            return PATH_PACKAGE
        if "hosted" in value:
            return HOSTED_PACKAGE
        if value == {"sdk": "flutter"}:
            return None
    return BAD_ENTRY


def check_pubspec(ws: Path) -> str | None:
    """Why `pub get` must not run on this workspace, as fixed words, or None (ADR-019
    section 5): `pubspec.yaml` parses with only the allowed top-level keys; every
    dependency is a version string or `{sdk: flutter}` with a valid name, at most 30;
    `pubspec.lock`, when there, names only pub.dev and `sdk` sources (read as YAML, which
    also reads the JSON-shaped lock `flutter create` writes); no `pubspec_overrides.yaml`
    anywhere; no `pubspec.yaml` below the top. Called through this module (a switch-off
    plugin patches it)."""
    root = Path(os.path.realpath(ws))
    raw = _read_regular(root, "pubspec.yaml")
    if raw is None:
        return NO_PUBSPEC
    try:
        doc = yaml.safe_load(raw.decode("utf-8"))
    except (yaml.YAMLError, UnicodeDecodeError):
        return BAD_PUBSPEC
    if not isinstance(doc, dict):
        return BAD_PUBSPEC
    if "dependency_overrides" in doc:
        return OVERRIDES_KEY
    if any(not isinstance(k, str) or k not in PUBSPEC_KEYS for k in doc):
        return TOP_KEY
    count = 0
    for section in ("dependencies", "dev_dependencies"):
        deps = doc.get(section)
        if deps is None:
            continue
        if not isinstance(deps, dict):
            return BAD_PUBSPEC
        for name, value in deps.items():
            if not isinstance(name, str) or not PACKAGE_NAME.match(name):
                return BAD_NAME
            reason = _entry_reason(value)
            if reason is not None:
                return reason
            count += 1
    if count > PACKAGES_MAX:
        return TOO_MANY
    lock = _read_regular(root, "pubspec.lock")
    if lock is not None:
        try:
            data = yaml.safe_load(lock.decode("utf-8"))
        except (yaml.YAMLError, UnicodeDecodeError):
            return BAD_LOCK
        packages = data.get("packages") if isinstance(data, dict) else None
        if packages is not None and not isinstance(packages, dict):
            return BAD_LOCK
        for entry in (packages or {}).values():
            if not isinstance(entry, dict):
                return LOCK_SOURCE
            source = entry.get("source")
            desc = entry.get("description")
            if source == "sdk":
                continue
            url = desc.get("url") if isinstance(desc, dict) else None
            if source != "hosted" or url != PUB_DEV:
                return LOCK_SOURCE
    if _overrides_anywhere(root):
        return OVERRIDES_FILE
    if _nested_pubspec(root):
        return NESTED
    return None


# --- parsing (section 7.1) ---


def _clean(text: str) -> str:
    """One feedback line: control characters escaped, at most 200 characters."""
    shown = "".join(
        c if c.isprintable() else c.encode("unicode_escape").decode("ascii") for c in text
    )
    return shown[:FEEDBACK_CHARS]


@dataclass
class Analysis:
    errors: int = 0
    warnings: int = 0
    infos: int = 0
    feedback: list[str] = field(default_factory=list)

    @property
    def detail(self) -> str:
        def n(k: int, word: str) -> str:
            return f"{k} {word}" + ("" if k == 1 else "s")

        return f"{n(self.errors, 'error')}, {n(self.warnings, 'warning')}, {n(self.infos, 'info')}"


def _relative(path: str, ws: Path) -> str:
    root = os.path.realpath(ws)
    real = os.path.realpath(path) if os.path.isabs(path) else path
    if real.startswith(root + os.sep):
        return real[len(root) + 1 :]
    return Path(path).name


def parse_analyze(stdout: str, ws: Path) -> Analysis:
    """`dart analyze --format=machine`: one line per issue,
    `SEVERITY|TYPE|CODE|path|line|column|length|message` (a `|` in the message kept);
    other lines ignored. Errors and warnings become feedback `path:line code message`."""
    out = Analysis()
    for line in stdout.splitlines():
        parts = line.split("|", 7)
        if len(parts) != 8 or parts[0] not in ("ERROR", "WARNING", "INFO"):
            continue
        severity, _type, code, path, lineno, _col, _len, message = parts
        if severity == "INFO":
            out.infos += 1
            continue
        if severity == "ERROR":
            out.errors += 1
        else:
            out.warnings += 1
        out.feedback.append(_clean(f"{_relative(path, ws)}:{lineno} {code.lower()} {message}"))
    return out


@dataclass
class TestCase:
    name: str
    suite: Any
    result: str | None = None
    skipped: bool = False
    hidden: bool = False
    errors: list[str] = field(default_factory=list)


@dataclass
class TestRun:
    suites: dict[Any, str] = field(default_factory=dict)
    """suite id -> resolved absolute path."""
    tests: dict[Any, TestCase] = field(default_factory=dict)

    def in_suite(self, path: Path) -> list[TestCase]:
        want = os.path.realpath(path)
        ids = {sid for sid, p in self.suites.items() if p == want}
        return [t for t in self.tests.values() if t.suite in ids]

    def load_error(self, cases: list[TestCase]) -> bool:
        return any(t.name.startswith("loading ") and t.result == "error" for t in cases)


def parse_tests(stdout: str) -> TestRun:
    """The JSON reporter: one object per line; lines that are not JSON are skipped
    (compile errors are printed as plain lines)."""
    run = TestRun()
    for line in stdout.splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if not isinstance(ev, dict):
            continue
        kind = ev.get("type")
        if kind == "suite" and isinstance(ev.get("suite"), dict):
            s = ev["suite"]
            path = s.get("path")
            if isinstance(path, str):
                run.suites[s.get("id")] = os.path.realpath(path)
        elif kind == "testStart" and isinstance(ev.get("test"), dict):
            t = ev["test"]
            run.tests[t.get("id")] = TestCase(name=str(t.get("name", "")), suite=t.get("suiteID"))
        elif kind == "testDone":
            case = run.tests.get(ev.get("testID"))
            if case is not None:
                case.result = str(ev.get("result"))
                case.skipped = bool(ev.get("skipped"))
                case.hidden = bool(ev.get("hidden"))
        elif kind == "error":
            case = run.tests.get(ev.get("testID"))
            if case is not None:
                case.errors.append(str(ev.get("error", "")))
    return run


def criteria_outcome(run: TestRun, criteria_file: Path, ids: list[str]) -> dict[str, str]:
    """Per criterion id: `passed`, `failed` (a `failure`), `error`, `skipped`, `no test`
    or `load error`. Only the suite whose path is the criteria file counts, and only
    exactly one test named `<id>` in it; a skipped or hidden test is not passed."""
    cases = run.in_suite(criteria_file)
    if not cases or run.load_error(cases):
        return {cid: LOAD_ERROR for cid in ids}
    out: dict[str, str] = {}
    for cid in ids:
        named = [t for t in cases if t.name == cid]
        if len(named) != 1 or named[0].result is None:
            out[cid] = NO_TEST
            continue
        t = named[0]
        if t.skipped:
            out[cid] = SKIPPED
        elif t.hidden:
            out[cid] = NO_TEST
        elif t.result == "success":
            out[cid] = "passed"
        elif t.result == "failure":
            out[cid] = "failed"
        else:
            out[cid] = "error"
    return out


def _error_lines(case: TestCase) -> list[str]:
    lines = [ln for e in case.errors for ln in e.splitlines() if ln.strip()]
    return [_clean(f"  {ln.strip()}") for ln in lines[:ERROR_LINES]]


def _failing_feedback(cases: list[TestCase]) -> list[str]:
    out: list[str] = []
    for t in cases:
        if t.hidden and not t.name.startswith("loading "):
            continue
        if t.result in ("failure", "error"):
            out.append(_clean(f"test {t.name}: {t.result}"))
            out.extend(_error_lines(t))
    return out


def builder_tests(ws: Path) -> tuple[list[str], int]:
    """The builder's test files under `test/` (relative paths matching
    `^[a-z0-9_/]+_test\\.dart$`, the criteria file left out) and how many other
    `_test.dart`-like files were not run. Links are neither followed nor listed."""
    root = Path(os.path.realpath(ws))
    top = root / "test"
    files: list[str] = []
    odd = 0
    if top.is_symlink() or not top.is_dir():
        return files, odd
    for here, dirs, names in os.walk(top, followlinks=False):
        dirs.sort()
        for name in sorted(names):
            path = Path(here) / name
            rel = path.relative_to(root).as_posix()
            if rel == flutter_target.CRITERIA_TEST:
                continue
            try:
                info = path.lstat()
            except OSError:
                continue
            if not stat.S_ISREG(info.st_mode) or not name.endswith(".dart"):
                continue
            if BUILDER_TEST.match(rel):
                files.append(rel)
            elif name.endswith("_test.dart") or "test" in name.lower():
                odd += 1
    return sorted(files), odd


# --- the kit ---


def _scratch_root(folder: Path, settings: Settings) -> Path:
    """Where a command's copies go: the run's artifacts folder. The red-first skeleton
    lies in `<artifacts>/<run_id>/red-first/`, so its parent; for a workspace (prepare
    knows no run id) the artifacts folder itself."""
    artifacts = Path(os.path.realpath(settings.artifacts_dir))
    real = Path(os.path.realpath(folder))
    if real.is_relative_to(artifacts) and real != artifacts:
        return real.parent
    return artifacts


def _remove(root: Path, rel: str) -> None:
    path = root / rel
    try:
        info = path.lstat()
    except OSError:
        return
    if stat.S_ISDIR(info.st_mode):
        shutil.rmtree(path, ignore_errors=True)
    else:
        path.unlink(missing_ok=True)


def _item(name: str, passed: bool, detail: str, seconds: float) -> dict[str, Any]:
    return {"name": name, "passed": passed, "detail": detail, "seconds": round(seconds, 1)}


@dataclass
class _Run:
    """One check run on one workspace."""

    req: CheckRequest
    settings: Settings
    ws: Path
    deadline: float
    restored: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)

    def left(self) -> float:
        return self.deadline - time.monotonic()

    def protect(self) -> None:
        for name in flutter_target.check_protected(self.ws, self.req.protected):
            if name not in self.restored:
                self.restored.append(name)

    def after(self) -> None:
        result = outside_builder.check_workspace(self.ws, "after", flutter_target.TARGET)
        removed = result.get("removed", {})
        for key in ("forbidden", "dot_entries", "agent_files"):
            self.removed.extend(str(n) for n in removed.get(key, []) or [])
        for key in ("links", "hard_links", "special"):
            if removed.get(key):
                self.removed.append(f"{key}: {removed[key]}")

    def command(self, args: tuple[str, ...] | list[str], key: str, **kw: Any) -> flutter_env.Result:
        """One sandboxed command, with the protected check right before and after and
        the workspace check after."""
        self.protect()
        res: flutter_env.Result | None = None
        try:
            res = flutter_env.execute(
                list(args),
                self.ws,
                self.settings,
                timeout=min(TIMEOUTS[key], self.left()),
                scratch_root=self.req.artifacts,
                **kw,
            )
            return res
        finally:
            self.protect()
            self.after()
            if res is not None and res.git_removed:
                self.removed.append(flutter_env.GIT)


def _hold_apk(artifacts: Path) -> list[tuple[Path, Path]]:
    """Copies of the kept x86_64 APK and its sha256 beside them, before the icon build
    replaces them: `(kept, copy)` pairs, for the ones that are regular files."""
    from app_factory import devices  # devices imports this module

    name = devices.APK_NAMES["x86_64"]
    held: list[tuple[Path, Path]] = []
    for kept in (artifacts / name, artifacts / f"{name}{devices.SHA_SUFFIX}"):
        try:
            if not stat.S_ISREG(kept.lstat().st_mode):
                continue
        except OSError:
            continue
        copy = kept.with_name(kept.name + ".before-icon")
        shutil.copyfile(kept, copy, follow_symlinks=False)
        held.append((kept, copy))
    return held


def _fail_detail(res: flutter_env.Result) -> str:
    if res.refused:
        return res.refused
    return TIMEOUT if res.timed_out else FAILED


@dataclass
class LiveFlutterKit:
    """The `FlutterKit` that runs Flutter, `adb` and the emulator for real (ADR-019).
    `check` uses the request's settings (close-out S9: a resume at `build` runs no `ready`
    in this process, and evaluation C makes a new kit per call); only a request without
    them falls back to those `ready`, `prepare` or `red_first` got, else the
    environment's."""

    settings: Settings | None = None

    def _settings(self) -> Settings:
        if self.settings is None:
            self.settings = config.Settings.from_env()
        return self.settings

    def ready(self, settings: Settings) -> list[str]:
        self.settings = settings
        return flutter_env.ready(settings)

    def prepare(
        self,
        folder: Path,
        settings: Settings,
        *,
        artifacts: Path | None = None,
        seconds_left: float | None = None,
    ) -> None:
        """The skeleton (ADR-019 section 6.1): `flutter create` with the fixed flags in the
        sandbox, the listed files removed, `lib/main.dart` from the template. Nothing when
        `pubspec.yaml` exists. The command's copies go under `artifacts` (the run's folder)
        when given, and its timeout never passes `seconds_left` (close-out N7)."""
        self.settings = settings
        if os.path.lexists(folder / "pubspec.yaml"):
            return
        folder.mkdir(parents=True, exist_ok=True)
        timeout = TIMEOUTS["create"]
        if seconds_left is not None:
            timeout = min(timeout, seconds_left)
        res = flutter_env.execute(
            list(CREATE),
            folder,
            settings,
            timeout=timeout,
            scratch_root=artifacts if artifacts is not None else _scratch_root(folder, settings),
        )
        if res.rc != 0:
            raise FlutterStopError(SKELETON_FAILED)
        root = Path(os.path.realpath(folder))
        for rel in CREATE_REMOVE:
            _remove(root, rel)
        flutter_target.write_file(root, "lib/main.dart", flutter_target.MAIN_DART)

    def red_first(
        self,
        folder: Path,
        criteria: list[dict[str, Any]],
        settings: Settings,
        seconds_left: float,
    ) -> dict[str, str]:
        """In the red-first skeleton: `pub get --offline`, then the criteria file's own
        test run; per criterion id its outcome (`criteria_outcome`)."""
        self.settings = settings
        deadline = time.monotonic() + seconds_left
        ids = [str(c.get("id")) for c in criteria]
        scratch = _scratch_root(folder, settings)
        res = flutter_env.execute(
            list(PUB_GET_OFFLINE),
            folder,
            settings,
            timeout=min(TIMEOUTS["pub_get_offline"], deadline - time.monotonic()),
            scratch_root=scratch,
        )
        if res.rc != 0:
            return {cid: flutter_target.RED_PUB_GET for cid in ids}
        res = flutter_env.execute(
            [*TEST, flutter_target.CRITERIA_TEST],
            folder,
            settings,
            timeout=min(TIMEOUTS["test"], deadline - time.monotonic()),
            scratch_root=scratch,
        )
        return criteria_outcome(parse_tests(res.stdout), folder / flutter_target.CRITERIA_TEST, ids)

    def check(self, req: CheckRequest) -> dict[str, Any]:
        """The fixed checks (ADR-019 section 7): the probe (`only` set) runs `pub-get`,
        `flutter-analyze`, the criterion items and `flutter-test`; a full run adds
        `flutter-build-debug` and `emulator-run` with the screenshot."""
        settings = req.settings if req.settings is not None else self._settings()
        ws = Path(os.path.realpath(req.workspace))
        full = req.only is None
        run = _Run(req, settings, ws, time.monotonic() + req.seconds_left)
        flutter_env.sweep_scratch(req.artifacts)  # a killed engine's copies (close-out N8)
        if full:  # with the emulator lock held (a demo may be starting)
            flutter_device.recover_locked(settings, req.artifacts)
        run.protect()  # first
        ids = [str(c["id"]) for c in req.criteria]
        items: list[dict[str, Any]] = []
        feedback: list[str] = []
        extra: dict[str, Any] = {}

        # pub-get
        t0 = time.monotonic()
        reason = check_pubspec(ws)
        if reason is not None:
            pub_ok, pub_detail = False, reason
        else:
            # offline first, so the versions setup warmed are kept; the network only when
            # the cache cannot resolve the pubspec (close-out S7)
            res = run.command(PUB_GET_OFFLINE, "pub_get_offline")
            if res.rc != 0 and not res.timed_out and not res.refused:
                res = run.command(PUB_GET, "pub_get", net=True)
            pub_ok = res.rc == 0 and not res.timed_out
            pub_detail = "" if pub_ok else _fail_detail(res)
        items.append(_item("pub-get", pub_ok, pub_detail, time.monotonic() - t0))

        def offline() -> flutter_env.Result:
            return run.command(PUB_GET_OFFLINE, "pub_get_offline")

        # flutter-analyze
        t0 = time.monotonic()
        if not pub_ok:
            items.append(_item("flutter-analyze", False, SKIPPED, 0.0))
        else:
            res = offline()
            if res.rc != 0:
                items.append(
                    _item("flutter-analyze", False, _fail_detail(res), time.monotonic() - t0)
                )
            else:
                res = run.command(ANALYZE, "analyze", kind="dart")
                found = parse_analyze(res.stdout, ws)
                if res.timed_out or res.refused or res.rc is None or not 0 <= res.rc <= 3:
                    ok, detail = False, _fail_detail(res)
                elif (res.rc == 3 and found.errors == 0) or (
                    res.rc == 2 and found.errors + found.warnings == 0
                ):
                    # it found errors (3) or warnings (2) and no line said which: the
                    # output could not be read (close-out S5)
                    ok, detail = False, FAILED
                else:
                    ok, detail = found.errors == 0 and found.warnings == 0, found.detail
                feedback.extend(found.feedback)
                items.append(_item("flutter-analyze", ok, detail, time.monotonic() - t0))

        # the criteria file, first and on its own
        t0 = time.monotonic()
        outcome: dict[str, str]
        if not pub_ok:
            outcome = {cid: SKIPPED for cid in ids}
        else:
            res = offline()
            if res.rc != 0:
                outcome = {cid: _fail_detail(res) for cid in ids}
            else:
                res = run.command([*TEST, flutter_target.CRITERIA_TEST], "test")
                tests = parse_tests(res.stdout)
                outcome = criteria_outcome(tests, ws / flutter_target.CRITERIA_TEST, ids)
                if res.timed_out or res.refused:
                    outcome = {
                        c: (o if o == "passed" else _fail_detail(res)) for c, o in outcome.items()
                    }
                feedback.extend(
                    _failing_feedback(tests.in_suite(ws / flutter_target.CRITERIA_TEST))
                )
        crit_seconds = time.monotonic() - t0
        crit_items: list[dict[str, Any]] = []
        for cid in ids:
            got = outcome.get(cid, NO_TEST)
            ok = got == "passed"
            detail = "" if ok else {"error": FAILED, "failed": FAILED}.get(got, got)
            crit_items.append(_item(criteria.item_name(cid), ok, detail, crit_seconds))

        # the builder's tests
        t0 = time.monotonic()
        if not pub_ok:
            test_item = _item("flutter-test", False, SKIPPED, 0.0)
        else:
            files, odd = builder_tests(ws)
            note = f"{odd} not run" if odd else ""
            if not files:
                test_item = _item("flutter-test", True, note, 0.0)
            else:
                res = offline()
                if res.rc != 0:
                    test_item = _item(
                        "flutter-test", False, _fail_detail(res), time.monotonic() - t0
                    )
                else:
                    res = run.command([*TEST, *files], "test")
                    tests = parse_tests(res.stdout)
                    cases = [
                        t
                        for t in tests.tests.values()
                        if tests.suites.get(t.suite)
                        != os.path.realpath(ws / flutter_target.CRITERIA_TEST)
                    ]
                    shown = [t for t in cases if not t.hidden and not t.name.startswith("loading ")]
                    failed = [t for t in shown if t.result != "success"]
                    if res.timed_out or res.refused:
                        ok, detail = False, _fail_detail(res)
                    elif tests.load_error(cases):
                        ok, detail = False, LOAD_ERROR
                    elif failed:
                        ok, detail = False, f"{len(failed)} of {len(shown)} failed"
                    elif res.rc != 0:
                        ok, detail = False, FAILED
                    else:
                        ok, detail = True, ""
                    if note:
                        detail = f"{detail}; {note}" if detail else note
                    feedback.extend(_failing_feedback(cases))
                    test_item = _item("flutter-test", ok, detail, time.monotonic() - t0)

        # the build and the emulator (full run)
        build_ok = False
        tail: list[dict[str, Any]] = []
        screenshot: str | None = None
        if full:
            t0 = time.monotonic()
            if not pub_ok:
                tail.append(_item("flutter-build-debug", False, SKIPPED, 0.0))
            else:
                build_ok, detail, apk = self._build(run)
                if apk is not None:
                    extra["apk"] = apk
                tail.append(_item("flutter-build-debug", build_ok, detail, time.monotonic() - t0))
            if not build_ok:
                tail.append(_item("emulator-run", False, SKIPPED, 0.0))
            else:
                # an evaluation passes no id: the APK's own package (never Gradle text)
                emu = flutter_device.emulator_run(
                    ws,
                    settings,
                    req.artifacts,
                    req.data_dir,
                    req.round,
                    max(run.left(), 0.0),
                    package=req.application_id,
                )
                screenshot = emu["screenshot"]
                extra["emulator"] = emu["emulator"]
                tail.append(
                    _item("emulator-run", bool(emu["passed"]), emu["detail"], emu["seconds"])
                )

        if run.restored:
            for it in crit_items:
                if it["detail"] != SKIPPED:
                    it.update(passed=False, detail=TESTS_CHANGED)
        items += crit_items
        items.append(test_item)
        items += tail
        result: dict[str, Any] = {
            "passed": all(i["passed"] for i in items),
            "items": items,
            "feedback": feedback[:FEEDBACK_LINES],
            "screenshot": screenshot,
            "review_image": screenshot,
            "protected_restored": list(run.restored),
            **extra,
        }
        if run.removed:
            result["workspace_removed"] = [_clean(n) for n in run.removed[:FEEDBACK_LINES]]
        return result

    def icon_build(self, req: CheckRequest) -> dict[str, Any]:
        """The icon stage's one build (ADR-021 section 4): `_build` as a full check runs
        it, with the protected check before and after and the workspace check after. The
        APK kept for the emulator is this build's; when it fails, the copy kept before it
        (the checks') is put back."""
        settings = req.settings if req.settings is not None else self._settings()
        ws = Path(os.path.realpath(req.workspace))
        run = _Run(req, settings, ws, time.monotonic() + req.seconds_left)
        flutter_env.sweep_scratch(req.artifacts)
        run.protect()
        held = _hold_apk(req.artifacts)
        try:
            ok, detail, apk = self._build(run)
        except (OSError, FlutterStopError):
            ok, detail, apk = False, FAILED, None
        for kept, copy in held:
            if ok:
                copy.unlink(missing_ok=True)
            else:
                os.replace(copy, kept)
        return {"passed": ok, "detail": detail, "apk": apk if ok else None}

    def _build(self, run: _Run) -> tuple[bool, str, dict[str, Any] | None]:
        res = run.command(PUB_GET_OFFLINE, "pub_get_offline")
        if res.rc != 0:
            return False, _fail_detail(res), None
        warmed = {
            (str(p.get("name")), str(p.get("version")))
            for p in flutter_env.read_ready(run.settings).get("android_plugins", []) or []
            if isinstance(p, dict)
        }
        for p in flutter_env.android_plugins(run.ws):
            if (p["name"], p["version"]) not in warmed:
                return False, NEEDS_DOWNLOAD, None
        # ADR-021 section 1: an earlier build's copy goes first, so a failed build leaves
        # nothing to install on the emulator
        from app_factory import devices  # devices imports this module

        devices.forget_apk(run.req.artifacts, "x86_64")
        # ADR-029: the builder cannot move the app to another application id
        expected = run.req.application_id
        if expected is not None:
            refusal = flutter_target.check_application_id(run.ws, expected)
            if refusal is not None:
                return False, refusal, None
        wait = min(TIMEOUTS["build"], run.left())
        with flutter_env.machine_lock(run.settings, flutter_env.BUILD_LOCK, wait) as got:
            if not got:  # another build held the machine for the whole time
                return False, TIMEOUT, None
            res = run.command(BUILD, "build")
            if res.rc != 0:
                return False, _fail_detail(res), None
            # still under the build lock: another build in this workspace (a phone's arm64
            # one) writes the same `app-debug.apk` (M18 close-out item 1)
            return self._keep_built(run)

    def _keep_built(self, run: _Run) -> tuple[bool, str, dict[str, Any] | None]:
        from app_factory import devices  # devices imports this module

        apk = run.ws / APK
        try:
            info = apk.lstat()
        except OSError:
            return False, FAILED, None
        if not stat.S_ISREG(info.st_mode) or Path(os.path.realpath(apk)) != apk:
            return False, FAILED, None
        digest = hashlib.sha256()
        with open(apk, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                digest.update(chunk)
        # ADR-021 section 1: kept in the run's artifacts right after the build, for an
        # install on the factory's emulator (a later arm64 build overwrites this one); its
        # sha256 is the check result's, so an install compares the copy with the record
        if devices.keep_apk(apk, run.req.artifacts, "x86_64") != digest.hexdigest():
            devices.forget_apk(run.req.artifacts, "x86_64")
            return False, FAILED, None
        return True, "", {"sha256": digest.hexdigest(), "bytes": info.st_size}
