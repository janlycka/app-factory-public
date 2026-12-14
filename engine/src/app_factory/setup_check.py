"""The setup checklist (ADR-023 section 1, ledger L13): `GET /setup`'s seven items.

The items are computed by pure functions from what is already known: the record (the
newest connection test, the ideas source's last poll, the ideas that came in), the
settings, `outside_builder.find` (which looks at files, it runs nothing) and the cached
outcomes of two probes. Answering makes no model call and runs no program.

The probes run in the background, never inside a request:
- the browser probe: this module run as a child, `python -P -m app_factory.setup_check`,
  with `config.child_env()` (no key; hard rule 9), in its own session, its process group
  killed at `PROBE_SECONDS` (a hang is false). The child launches Chromium as the web
  checks do, offline, and prints `{"ok": true}` when a page renders;
- the flutter probe: `flutter_env.ready(settings) == []`.

Both start at engine start (`Probes.start`, from the API's lifespan). `GET /setup` starts
one again (`Probes.again`), before it reads the facts, only when its last outcome is false
and at least `SPACING_SECONDS` have passed since it finished, never two at once. Until a
first outcome, and while one is running, a probe is null.
"""

from __future__ import annotations

import contextlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from app_factory import config
from app_factory.config import Settings

PROBE_SECONDS = 30.0
"""The browser probe's deadline: its process group is killed then, and the outcome is false."""
SPACING_SECONDS = 5.0
"""A false probe is started again by `GET /setup` only this long after it finished (short,
so a Refresh after a fix shows the new outcome)."""
PROBE_MODULE = "app_factory.setup_check"
"""The browser probe's child: this module, run with `python -P -m`."""
PROBES_FLAG = "FACTORY_SETUP_PROBES"
"""Set to "off" (the test suite does, for itself and its children), `default_probes` gives
probes that never run. It stops only the two probes; no guard reads it."""
SETTINGS_TEST = "settings-test"
"""`record.SETTINGS_TEST`: the connection test's `run_id` and `stage` in `model_calls`."""
WHERE_MODEL = "settings-model"
"""The desktop screen a failed model row opens."""
STATUS_MAX = 80
"""The longest `last_error` shown inside the ideas row's todo."""

ORDER = ("model", "ideas", "token", "browser", "phone", "outside", "flutter")
OPTIONAL = frozenset({"outside", "flutter"})
LABELS = {
    "model": "A model answers",
    "ideas": "The ideas repository can be read",
    "token": "The GitHub token works",
    "browser": "The browser check runs",
    "phone": "The phone has sent an idea",
    "outside": "An outside builder was found",
    "flutter": "Phone apps can be built",
}
TODO_SCRIPTED = "Add FACTORY_MODE=live to .env and restart the engine."
TODO_REFUSED = "Open Settings, choose your model server, enter its key in .env, and press Check."
TODO_FAILED = "Open Settings, check the model server and press Check."
TODO_IDEAS_OFF = "Add FACTORY_IDEAS_REPO and GITHUB_TOKEN to .env and restart the engine."
# The token is read once, at engine start: the todos that change it say to restart.
TODO_IDEAS_ERROR = (
    "The last check of the ideas repository failed ({status}). Check the repository name"
    " and that the token can read it. Then restart the engine."
)
TODO_TOKEN = (
    "Make a fine-grained token with Contents: read for the ideas repository and put it in"
    " .env as GITHUB_TOKEN. Then restart the engine."
)
TODO_BROWSER = "Run: cd engine && uv run playwright install chromium, then press Refresh."
TODO_PHONE = (
    "Install App Factory's phone app (phone/ in this repository: build it with flutter build"
    " apk, or ask for the release file), set it up with the same repository, and send a new"
    " idea after the ideas row is green."
)
TODO_OUTSIDE = "Optional: install Claude Code or OpenCode to build with it."
NOTE_ARM64 = "Phone installs need: factory flutter setup --refresh."
"""The flutter row's note when it is true but the arm64 warm build (`ready.json`'s
`arm64`), which a phone install needs and `flutter_env.ready` leaves out, is missing."""
TODO_FLUTTER = "Optional: run factory flutter setup (about 10 minutes, needs the network once)."
NOTE_KEYWORDS = (
    "Earlier builds are found by keyword: set FACTORY_EMBEDDING_MODEL in .env to search by meaning."
)
"""The model row's note (M24 C2): a `custom` server without `FACTORY_EMBEDDING_MODEL` gets
no embedding call, so precedents use keyword search."""


# --- the items (pure) ---


@dataclass(frozen=True)
class Facts:
    """What the items are computed from. `model`: "scripted", "refused", or the newest
    connection test's outcome ("ok", another outcome, or None before any test).
    `ideas`: "off", "folder" or "github"; `polled`: a poll has finished; `last_error`:
    that poll's error. `phone`: the source has an `ideas_in` row. `arm64`: `ready.json`
    says the arm64 warm build is done. `model_note`: the model row's note (`model_note`)."""

    model: str | None
    ideas: str
    polled: bool
    last_error: str | None
    phone: bool
    outside: bool
    browser: bool | None
    flutter: bool | None
    arm64: bool = False
    model_note: str | None = None


def token_ok(last_error: str | None) -> bool:
    """ADR-023: the token works unless the last poll's error starts with 401, or with 403
    without saying it was rate limited."""
    text = last_error or ""
    if text.startswith("401"):
        return False
    return not (text.startswith("403") and "rate limited" not in text)


def _item(
    item_id: str,
    ok: bool | None,
    todo: str | None = None,
    where: str | None = None,
    *,
    optional: bool | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    failed = ok is False
    return {
        "id": item_id,
        "ok": ok,
        "optional": item_id in OPTIONAL if optional is None else optional,
        "label": LABELS[item_id],
        "todo": todo if failed else None,
        "where": where if failed else None,
        "note": note,
    }


def _model(facts: Facts) -> dict[str, Any]:
    if facts.model == "scripted":
        return _item("model", False, TODO_SCRIPTED, WHERE_MODEL)
    if facts.model == "refused":
        return _item("model", False, TODO_REFUSED, WHERE_MODEL)
    if facts.model is None:
        return _item("model", None, note=facts.model_note)
    return _item("model", facts.model == "ok", TODO_FAILED, WHERE_MODEL, note=facts.model_note)


def _ideas(facts: Facts) -> dict[str, Any]:
    if facts.ideas == "off":
        return _item("ideas", False, TODO_IDEAS_OFF)
    if not facts.polled:
        return _item("ideas", None)
    if not facts.last_error:
        return _item("ideas", True)
    status = facts.last_error[:STATUS_MAX]
    return _item("ideas", False, TODO_IDEAS_ERROR.format(status=status))


def _token(facts: Facts) -> dict[str, Any]:
    """Without a GitHub source (ideas off, or a folder) the row does not apply: optional
    and null, so `complete` leaves it out. Before the first poll it is required and null."""
    if facts.ideas != "github":
        return _item("token", None, optional=True)
    if not facts.polled:
        return _item("token", None)
    return _item("token", token_ok(facts.last_error), TODO_TOKEN)


def items(facts: Facts) -> list[dict[str, Any]]:
    """The seven items in ADR-023's order."""
    return [
        _model(facts),
        _ideas(facts),
        _token(facts),
        _item("browser", facts.browser, TODO_BROWSER),
        _item("phone", facts.phone, TODO_PHONE),
        _item("outside", facts.outside, TODO_OUTSIDE),
        _item(
            "flutter",
            facts.flutter,
            TODO_FLUTTER,
            note=NOTE_ARM64 if facts.flutter is True and not facts.arm64 else None,
        ),
    ]


def complete(answered: list[dict[str, Any]]) -> bool:
    """Every item that is not optional is `ok: true`; null is not complete."""
    return all(i["ok"] is True for i in answered if not i["optional"])


def answer(facts: Facts) -> dict[str, Any]:
    """`GET /setup`'s body."""
    answered = items(facts)
    return {"items": answered, "complete": complete(answered)}


# --- reading the facts (no program, no model call) ---


def model_state(settings: Settings, record: Any) -> str | None:
    """The model row's state: "scripted"; "refused" (the settings, or the key the test
    would use, are missing); or the newest connection test's outcome (None before any).
    Only the key's presence is asked (`config.key_present`), never the key; a custom
    server needs none. An env file that cannot be read is a refusal too."""
    if settings.mode != "live":
        return "scripted"
    try:
        server, _ = config.current_model_server(settings)
        env = config.env_values(settings.env_file)
    except ValueError:  # SettingsError is one; so is an unreadable env file
        return "refused"
    if _needs_key(server.base_url) and not config.key_present(server.base_url, env):
        return "refused"
    rows = [r for r in record.model_calls(SETTINGS_TEST) if r.get("stage") == SETTINGS_TEST]
    return str(rows[-1]["outcome"]) if rows else None


def model_note(settings: Settings) -> str | None:
    """`NOTE_KEYWORDS` when a run started now would find earlier builds by keyword only
    because its `custom` server has no `FACTORY_EMBEDDING_MODEL` (M24 C2): live mode,
    precedents on. None otherwise, also with invalid settings."""
    if settings.mode != "live" or not settings.precedents or settings.embedding_model_set:
        return None
    try:
        server, _ = config.current_model_server(settings)
    except ValueError:
        return None
    return NOTE_KEYWORDS if server.server == "custom" else None


def _needs_key(base_url: str) -> bool:
    """Whether the server at `base_url` needs its key (`config.key_for`): Anthropic, OpenAI
    and OpenRouter do; a custom server is sent "not-needed" without one."""
    return (
        config.is_anthropic(base_url)
        or config.is_openai(base_url)
        or config.is_openrouter(base_url)
    )


def ideas_kind(source_key: str | None) -> str:
    """ "github" or "folder" from the source's record key (`github:owner/name`,
    `folder:<path>`); "off" without a source."""
    if source_key is None:
        return "off"
    return "github" if source_key.startswith("github:") else "folder"


def outside_found(settings: Settings) -> bool:
    """Whether `outside_builder.find` finds any outside builder (it looks at files only).
    Looked up through the module at call time."""
    from app_factory import outside_builder

    return any(outside_builder.find(name, settings) is not None for name in outside_builder.OUTSIDE)


def facts(settings: Settings, record: Any, source_key: str | None, probes: Probes) -> Facts:
    """The facts for `GET /setup`, from the record, the settings and the cached probes."""
    kind = ideas_kind(source_key)
    row = record.idea_source(source_key) if source_key is not None else None
    return Facts(
        model=model_state(settings, record),
        ideas=kind,
        polled=bool(row and row.get("last_poll_at")),
        last_error=(row or {}).get("last_error"),
        phone=bool(source_key is not None and record.ideas_in(source_key, 1)),
        outside=outside_found(settings),
        browser=probes.browser.shown(),
        flutter=probes.flutter.shown(),
        arm64=arm64_warmed(settings),
        model_note=model_note(settings),
    )


# --- the probes ---


class Probe:
    """One background probe with a cached outcome (None until the first one finishes).
    `fn` returns whether the thing works; an exception is false. Once `stop`ped, it starts
    no more and records no outcome; `fn.stop()` is called when `fn` has one."""

    def __init__(
        self,
        fn: Callable[[], bool],
        *,
        clock: Callable[[], float] = time.monotonic,
        spacing: float = SPACING_SECONDS,
    ) -> None:
        self.fn = fn
        self.clock = clock
        self.spacing = spacing
        self.outcome: bool | None = None
        self.finished_at: float | None = None
        self._running = False
        self._stopped = False
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    def shown(self) -> bool | None:
        """What `GET /setup` shows: null while a probe is running, else the last outcome."""
        with self._lock:
            return None if self._running else self.outcome

    def run_once(self) -> bool:
        """Run the probe here and now (tests, and the background thread's body)."""
        try:
            ok = bool(self.fn())
        except Exception:
            ok = False
        with self._lock:
            if not self._stopped:
                self.outcome = ok
                self.finished_at = self.clock()
        return ok

    def _body(self) -> None:
        try:
            self.run_once()
        finally:
            with self._lock:
                self._running = False

    def start(self) -> bool:
        """Start the probe in a background thread; False when one is running already or
        the probe is stopped."""
        with self._lock:
            if self._running or self._stopped:
                return False
            self._running = True
            self._thread = threading.Thread(target=self._body, name="setup-probe", daemon=True)
            self._thread.start()
            return True

    def again(self) -> bool:
        """Start the probe again when its last outcome is false and at least `spacing`
        seconds have passed since it finished; never while one is running, never after a
        stop."""
        with self._lock:
            due = (
                not self._running
                and not self._stopped
                and self.outcome is False
                and self.finished_at is not None
                and self.clock() - self.finished_at >= self.spacing
            )
        return self.start() if due else False

    def stop(self) -> None:
        """No more starts and no more outcomes; a running child is killed."""
        with self._lock:
            self._stopped = True
        stop = getattr(self.fn, "stop", None)
        if callable(stop):
            stop()

    def join(self, timeout: float | None = None) -> None:
        thread = self._thread
        if thread is not None:
            thread.join(timeout)


STOP_JOIN_SECONDS = 1.0
"""At engine stop, how long each probe's thread is waited for."""


@dataclass
class Probes:
    browser: Probe
    flutter: Probe

    def start(self) -> None:
        self.browser.start()
        self.flutter.start()

    def again(self) -> None:
        self.browser.again()
        self.flutter.again()

    def stop(self) -> None:
        """At engine stop: both probes stopped (a running browser child is killed), then
        their threads waited for briefly."""
        self.browser.stop()
        self.flutter.stop()
        self.browser.join(STOP_JOIN_SECONDS)
        self.flutter.join(STOP_JOIN_SECONDS)


def _kill_group(pid: int) -> None:
    if pid > 0:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(pid, signal.SIGKILL)


def _kill_group_if_there(pid: int) -> None:
    """After a clean exit: kill the group only if a member is left (Chromium)."""
    if pid <= 0:
        return
    try:
        os.killpg(pid, 0)
    except (ProcessLookupError, PermissionError):
        return
    _kill_group(pid)


class BrowserProbe:
    """The browser probe: a child process (`command()`), started with `config.child_env()`
    (looked up through the module), in its own session, no shell, stdin closed; its group
    is killed at `seconds`. True only when it exits 0 having printed `{"ok": true}`.
    `argv` replaces the command (tests)."""

    def __init__(self, *, argv: Sequence[str] | None = None, seconds: float = PROBE_SECONDS):
        self.argv = list(argv) if argv is not None else None
        self.seconds = seconds
        self._pid = 0
        self._stopped = False
        self._lock = threading.Lock()

    def command(self) -> list[str]:
        if self.argv is not None:
            return list(self.argv)
        return [sys.executable, "-P", "-m", PROBE_MODULE]

    def __call__(self) -> bool:
        # The child is started and its pid stored under the lock, so a `stop` either comes
        # first (nothing is started) or finds the pid and kills the group.
        with self._lock:
            if self._stopped:
                return False
            try:
                proc = subprocess.Popen(
                    self.command(),
                    cwd=tempfile.gettempdir(),
                    env=config.child_env(),
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                    start_new_session=True,
                )
            except OSError:
                return False
            self._pid = proc.pid
        out = ""
        try:
            out, _ = proc.communicate(timeout=self.seconds)
        except subprocess.TimeoutExpired:
            _kill_group(proc.pid)
            proc.communicate()
            return False
        finally:
            _kill_group_if_there(proc.pid)
            with self._lock:
                self._pid = 0
        return proc.returncode == 0 and _said_ok(out)

    def stop(self) -> None:
        """No child is started from now on; a running one is killed with its group."""
        with self._lock:
            self._stopped = True
            pid = self._pid
        _kill_group(pid)


def _said_ok(out: str) -> bool:
    """True only when the last non-empty line of stdout is `{"ok": true}`."""
    lines = [line for line in (out or "").splitlines() if line.strip()]
    if not lines:
        return False
    try:
        return json.loads(lines[-1]) == {"ok": True}
    except ValueError:
        return False


def arm64_warmed(settings: Settings) -> bool:
    """`ready.json` says the arm64 warm build is done (a file read; looked up through the
    module at call time)."""
    from app_factory import flutter_env

    return flutter_env.read_ready(settings).get("arm64") is True


def flutter_ready(settings: Settings) -> bool:
    """The flutter probe (looked up through the module at call time)."""
    from app_factory import flutter_env

    return flutter_env.ready(settings) == []


class InertProbe(Probe):
    """A probe that never runs: its outcome stays null (`PROBES_FLAG` off)."""

    def __init__(self) -> None:
        super().__init__(lambda: False)

    def start(self) -> bool:
        return False

    def again(self) -> bool:
        return False


def default_probes(settings: Settings) -> Probes:
    """The real probes; inert ones when `PROBES_FLAG` is "off" (tests and their children)."""
    if os.environ.get(PROBES_FLAG) == "off":
        return Probes(browser=InertProbe(), flutter=InertProbe())
    return Probes(
        browser=Probe(BrowserProbe()),
        flutter=Probe(lambda: flutter_ready(settings)),
    )


# --- the service the API holds ---


class SetupService:
    """`GET /setup` over one engine's settings and record, with its probes."""

    def __init__(
        self, settings: Settings, record: Any, source_key: str | None, probes: Probes
    ) -> None:
        self.settings = settings
        self.record = record
        self.source_key = source_key
        self.probes = probes

    def start(self) -> None:
        self.probes.start()

    def stop(self) -> None:
        self.probes.stop()

    def answer(self) -> dict[str, Any]:
        """A false probe that is due is started again in the background first (the answer
        never waits for it, and shows it as null while it runs); then the checklist from
        what is known now."""
        self.probes.again()
        return answer(facts(self.settings, self.record, self.source_key, self.probes))


def service_for(engine: Any, probes: Probes | None = None) -> SetupService | None:
    """The service over a `runner.Engine` (its settings, record and ideas source); None
    for an engine without them (a test fake: `GET /setup` is then 404)."""
    settings = getattr(engine, "settings", None)
    record = getattr(engine, "record", None)
    if not isinstance(settings, Settings) or record is None:
        return None
    source = getattr(getattr(engine, "ideas", None), "source", None)
    key = getattr(source, "key", None)
    return SetupService(
        settings,
        record,
        key if isinstance(key, str) else None,
        probes if probes is not None else default_probes(settings),
    )


# --- the browser probe's child ---


def _browser_main() -> int:
    """Launch Chromium as the web checks do, render one line in an offline page, close."""
    ok = False
    try:
        from playwright.sync_api import sync_playwright

        from app_factory.webcheck import LAUNCH_ARGS

        with sync_playwright() as pw:
            browser = pw.chromium.launch(args=LAUNCH_ARGS)
            try:
                context = browser.new_context(offline=True, service_workers="block")
                context.route("**/*", lambda route: route.abort())
                page = context.new_page()
                page.set_default_timeout(10_000)
                page.set_content('<p id="probe">ok</p>')
                ok = page.inner_text("#probe") == "ok"
            finally:
                browser.close()
    except Exception:
        ok = False
    print(json.dumps({"ok": ok}), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(_browser_main())
