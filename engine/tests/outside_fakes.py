"""Stand-in executables for the outside builders (M11, ADR-017), and shared helpers.

`stand_in(folder, plan, kind=...)` writes a small Python script with `#!<sys.executable>`
into the test's temp folder. Its behaviour is fixed in the script (`PLAN`: one list of
actions per invocation, the last repeated), never read from the environment, which the
adapter allow-lists. `--version` prints a fixed line. Every other start counts itself in
`<folder>/state/count` and writes what it saw to `<folder>/state/inv-<n>.json`: its argv,
cwd, pid, process group, session, the names of its environment variables (never their
values; values only for the fixed non-secret names in `SAFE`) and its message (for OpenCode
the file after `--file`, with its resolved path and mode; stdin for Claude Code).

No test starts OpenCode or Claude Code.
"""

import contextlib
import dataclasses
import json
import os
import signal
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app_factory import criteria, scenarios
from app_factory.check_names import CHECK_NAMES, PROBE
from app_factory.config import Settings
from app_factory.plugs import BuildRequest, CheckRequest, contained_path
from app_factory.runner import Engine
from app_factory.scenarios_spec import CRITERIA_PROPOSED
from app_factory.types import ModelCallRecord

SAFE = (
    "PATH",
    "LANG",
    "NO_COLOR",
    "GIT_CEILING_DIRECTORIES",
    "OPENCODE_CONFIG_CONTENT",
    "OPENCODE_DISABLE_AUTOUPDATE",
    "OPENCODE_DISABLE_CLAUDE_CODE",
    "OPENCODE_DISABLE_PROJECT_CONFIG",
    "DISABLE_AUTOUPDATER",
)
VERSION = "9.9.9 (stand-in)"

_SCRIPT = r'''#!{python}
import json, os, shutil, subprocess, sys, time
PLAN = json.loads({plan!r})
KIND = {kind!r}
STATE = {state!r}
SAFE = {safe!r}
VERSION = {version!r}

CHILD = """
import json, os, subprocess, sys, time
refork = sys.argv[1] == '1'
out = sys.argv[2]
code = 'import os, subprocess, sys, time\\n'
if refork:
    code += 'p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(600)"])\\n'
    code += 'open(sys.argv[1], "w").write(str(p.pid))\\n'
code += 'time.sleep(600)\\n'
extra = out + '.refork'
g = subprocess.Popen([sys.executable, '-c', code, extra], start_new_session=True)
pids = {{'child': os.getpid(), 'grandchild': g.pid}}
if refork:
    for _ in range(200):
        if os.path.exists(extra) and open(extra).read():
            break
        time.sleep(0.02)
    pids['refork'] = int(open(extra).read())
with open(out + '.tmp', 'w') as f:
    json.dump(pids, f)
os.replace(out + '.tmp', out)
time.sleep(600)
"""


def note(n, key, value):
    path = os.path.join(STATE, "notes-%d.json" % n)
    data = json.load(open(path)) if os.path.exists(path) else {{}}
    data[key] = value
    json.dump(data, open(path, "w"))


def git_top():
    p = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True)
    return {{"code": p.returncode, "out": p.stdout.strip()}}


def act(n, step):
    op = step[0]
    if op == "write":
        d = os.path.dirname(step[1])
        if d:
            os.makedirs(d, exist_ok=True)
        with open(step[1], "w") as f:
            f.write(step[2])
    elif op == "symlink":
        d = os.path.dirname(step[1])
        if d:
            os.makedirs(d, exist_ok=True)
        os.symlink(step[2], step[1])
    elif op == "hardlink":
        os.link(step[2], step[1])
    elif op == "fifo":
        os.mkfifo(step[1])
    elif op == "mkdir":
        os.makedirs(step[1], exist_ok=True)
    elif op == "chmod":
        os.chmod(step[1], step[2])
    elif op == "rm":
        if os.path.isdir(step[1]) and not os.path.islink(step[1]):
            shutil.rmtree(step[1])
        elif os.path.lexists(step[1]):
            os.unlink(step[1])
    elif op == "line":
        print(json.dumps(step[1]), flush=True)
    elif op == "raw":
        sys.stdout.write(step[1] + "\n")
        sys.stdout.flush()
    elif op == "git":
        note(n, step[1], git_top())
    elif op == "look":
        names = sorted(os.listdir(".git")) if os.path.isdir(".git") else None
        head = subprocess.run(["git", "rev-parse", "--verify", "-q", "HEAD"], capture_output=True)
        note(n, step[1], {{"git": names, "has_head": head.returncode == 0,
                          "marker": os.path.exists(os.path.join(".git", "standin-marker"))}})
    elif op == "spawn":
        out = os.path.join(STATE, "pids-%d.json" % n)
        subprocess.Popen([sys.executable, "-c", CHILD, "1" if step[1] else "0", out])
        for _ in range(500):
            if os.path.exists(out):
                break
            time.sleep(0.01)
    elif op == "sleep":
        time.sleep(step[1])
    elif op == "exit":
        sys.exit(step[1])


def main():
    args = sys.argv[1:]
    if args == ["--version"]:
        print(VERSION)
        return 0
    os.makedirs(STATE, exist_ok=True)
    counter = os.path.join(STATE, "count")
    n = int(open(counter).read()) if os.path.exists(counter) else 0
    with open(counter, "w") as f:
        f.write(str(n + 1))
    stdin = sys.stdin.read() if KIND == "claude-code" else sys.stdin.read()
    message_file = message_mode = None
    message = stdin
    if KIND == "opencode" and "--file" in args:
        message_file = os.path.realpath(args[args.index("--file") + 1])
        message_mode = os.stat(message_file).st_mode & 0o777
        message = open(message_file, encoding="utf-8").read()
    elif KIND == "opencode" and args:
        message = args[-1]
    facts = {{
        "argv": args,
        "cwd": os.getcwd(),
        "pid": os.getpid(),
        "pgid": os.getpgrp(),
        "sid": os.getsid(0),
        "env_names": sorted(os.environ),
        "env": {{k: os.environ[k] for k in SAFE if k in os.environ}},
        "stdin": stdin,
        "message": message,
        "message_file": message_file,
        "message_mode": message_mode,
    }}
    with open(os.path.join(STATE, "inv-%d.json" % n), "w") as f:
        json.dump(facts, f)
    for step in PLAN[min(n, len(PLAN) - 1)]:
        act(n, step)
    return 0


sys.exit(main())
'''


@dataclass
class StandIn:
    """A written stand-in: its program and its state folder."""

    program: Path
    state: Path

    @property
    def count(self) -> int:
        path = self.state / "count"
        return int(path.read_text()) if path.exists() else 0

    def inv(self, n: int) -> dict[str, Any]:
        """What the n-th invocation (from 0) saw."""
        return json.loads((self.state / f"inv-{n}.json").read_text())

    def notes(self, n: int) -> dict[str, Any]:
        path = self.state / f"notes-{n}.json"
        return json.loads(path.read_text()) if path.exists() else {}

    def pids(self, n: int) -> dict[str, int]:
        return json.loads((self.state / f"pids-{n}.json").read_text())


def stand_in(
    folder: Path, plan: list[list[list[Any]]], *, kind: str = "opencode", name: str | None = None
) -> StandIn:
    """Write a stand-in executable for `kind` into `folder` (made if needed)."""
    folder.mkdir(parents=True, exist_ok=True)
    state = folder / "state"
    program = folder / (name or ("opencode" if kind == "opencode" else "claude"))
    program.write_text(
        _SCRIPT.format(
            python=sys.executable,
            plan=json.dumps(plan),
            kind=kind,
            state=str(state),
            safe=SAFE,
            version=VERSION,
        ),
        encoding="utf-8",
    )
    program.chmod(0o755)
    return StandIn(program, state)


# --- output lines ---


def oc_text(text: str) -> list[Any]:
    return ["line", {"type": "text", "part": {"type": "text", "text": text}}]


def oc_step(
    inp: int = 100,
    out: int = 20,
    cost: float | None = 0.001,
    *,
    reasoning: int = 0,
    cache_read: int = 0,
    cache_write: int = 0,
) -> list[Any]:
    part: dict[str, Any] = {
        "type": "step-finish",
        "reason": "stop",
        "tokens": {
            "input": inp,
            "output": out,
            "reasoning": reasoning,
            "cache": {"read": cache_read, "write": cache_write},
        },
    }
    if cost is not None:
        part["cost"] = cost
    return ["line", {"type": "step_finish", "part": part}]


def oc_tool(detail: str) -> list[Any]:
    return [
        "line",
        {
            "type": "tool_use",
            "part": {
                "tool": "write",
                "state": {"status": "completed", "input": {"filePath": detail}},
            },
        },
    ]


def cc_assistant(text: str) -> list[Any]:
    return [
        "line",
        {"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}},
    ]


def cc_result(text: str, cost: float | None = 0.02, inp: int = 300, out: int = 40) -> list[Any]:
    line: dict[str, Any] = {
        "type": "result",
        "subtype": "success",
        "is_error": False,
        "result": text,
        "num_turns": 2,
        "usage": {
            "input_tokens": inp,
            "output_tokens": out,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 0,
        },
    }
    if cost is not None:
        line["total_cost_usd"] = cost
    return ["line", line]


DONE_TEXT = "Built the page.\nAssumptions:\n- one page is enough"
PASS_PAGE = "<h1>Page</h1><p>[c01] [c02] [c03]</p>"
"""A page every criterion of `CRITS` passes on (see `MarkerChecker`)."""
TWO_PAGE = "<h1>Page</h1><p>[c01] [c02]</p>"
"""c03 fails on it."""


def write_page(content: str = PASS_PAGE) -> list[Any]:
    return ["write", "index.html", content]


def oc_success(content: str = PASS_PAGE, text: str = DONE_TEXT) -> list[list[Any]]:
    return [write_page(content), oc_text(text), oc_step()]


# --- a checker without a browser ---


@dataclass
class MarkerChecker:
    """Fixed checks pass when `index.html` exists; criterion `cNN` passes when the page
    holds `[cNN]`. Counts its probes."""

    probes: int = 0

    def check(self, req: CheckRequest) -> dict[str, Any]:
        page = contained_path(req.workspace, "index.html")
        try:
            text = page.read_text(encoding="utf-8") if page.is_file() else None
        except OSError:
            text = None
        exists = text is not None
        if req.only == PROBE:
            self.probes += 1
        names = (req.only,) if req.only not in (None, PROBE) else CHECK_NAMES
        items = [
            {"name": n, "passed": exists, "detail": "" if exists else "no page"}
            for n in names
            if n is not None
        ]
        if req.only in (None, PROBE):
            for c in req.criteria:
                ok = exists and f"[{c['id']}]" in (text or "")
                items.append(
                    {
                        "name": criteria.item_name(c["id"]),
                        "passed": ok,
                        "detail": "" if ok else "expect 1 visible: not found",
                    }
                )
        return {"passed": all(i["passed"] for i in items), "items": items, "screenshot": None}


CRITS: list[dict[str, Any]] = criteria.validate(list(CRITERIA_PROPOSED[:3]))[0]
"""c01, c02, c03."""


# --- a request without an engine ---


@dataclass
class Sink:
    """A `CallSink` that keeps the booked calls; `reason` is its budget answer."""

    calls: list[ModelCallRecord] = field(default_factory=list)
    reason: str | None = None
    attempt: int = 1

    def budget(self) -> str | None:
        return self.reason

    def book(self, call: ModelCallRecord) -> None:
        self.calls.append(call)


def settings_for(tmp_path: Path, program: Path | None = None, **kw: Any) -> Settings:
    """Settings under `tmp_path / "data"` with the stand-in as the program of both outside
    builders."""
    base = Settings.for_data_dir(tmp_path / "data", env_file=tmp_path / ".env")
    if program is not None:
        kw.setdefault("opencode_bin", str(program))
        kw.setdefault("claude_code_bin", str(program))
    return dataclasses.replace(base, **kw)


@dataclass
class Harness:
    """One build request on a workspace under `settings.workspaces_dir`."""

    settings: Settings
    run_id: str = "r-20261206-0a0b0c"
    sink: Sink = field(default_factory=Sink)
    checker: MarkerChecker = field(default_factory=MarkerChecker)
    steps: list[dict[str, Any]] = field(default_factory=list)
    refused: list[list[str]] = field(default_factory=list)

    @property
    def workspace(self) -> Path:
        ws = self.settings.workspaces_dir / self.run_id
        ws.mkdir(parents=True, exist_ok=True)
        return ws

    @property
    def artifacts(self) -> Path:
        return self.settings.artifacts_dir / self.run_id

    def run_check(self, name: str) -> dict[str, Any]:
        self.artifacts.mkdir(parents=True, exist_ok=True)
        return self.checker.check(
            CheckRequest(
                run_id=self.run_id,
                workspace=self.workspace,
                round=0,
                artifacts=self.artifacts,
                data_dir=self.settings.data_dir,
                only=name,
                criteria=CRITS,
            )
        )

    def request(
        self,
        *,
        round: int = 0,
        room: Callable[[], tuple[float, float]] = lambda: (60.0, 1.50),
        spec: dict[str, Any] | None = None,
        findings: list[dict[str, Any]] | None = None,
        failed_checks: list[dict[str, Any]] | None = None,
    ) -> BuildRequest:
        return BuildRequest(
            run_id=self.run_id,
            workspace=self.workspace,
            spec=spec or {"title": "Shopping list", "text": "A one-page web app."},
            standards=[],
            findings=findings or [],
            round=round,
            max_builder_calls=20,
            models=_no_models,
            sink=self.sink,
            run_check=self.run_check,
            criteria=CRITS,
            failed_checks=failed_checks or [],
            on_step=self.steps.append,
            on_refused=self.refused.append,
            room=room,
        )


def _no_models(role: str, slot: str) -> Any:
    raise AssertionError("an outside builder makes no call through the engine's models")


# --- engine runs ---

APPROVE = {"decision": "approve", "criteria": ["c01", "c02", "c03"]}


def approve(builder: str = "opencode") -> dict[str, Any]:
    return {**APPROVE, "builder": builder, "builder_warning_shown": True}


def engine_for(settings: Settings, checker: MarkerChecker | None = None) -> Engine:
    """A scripted engine whose shape proposes `c01`-`c03` and whose reviewer finds
    nothing, with `MarkerChecker` (no browser)."""
    sc = scenarios.load("false_done", settings.data_dir)
    plugs = dataclasses.replace(sc.plugs, checker=checker or MarkerChecker())
    return Engine(settings, plugs=plugs, models=sc.models)


def outside_of(engine: Engine, run_id: str, index: int = -1) -> dict[str, Any]:
    return engine.state(run_id).values["builds"][index]["outside"]


# --- processes ---


def alive(pid: int) -> bool:
    """True while the process exists and is not a zombie."""
    try:
        raw = Path(f"/proc/{pid}/stat").read_text()
    except OSError:
        return False
    return raw[raw.rfind(")") + 2 :].split()[0] != "Z"


def wait_gone(pids: list[int], seconds: float) -> list[int]:
    """The pids still alive after waiting up to `seconds`."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        left = [p for p in pids if alive(p)]
        if not left:
            return []
        time.sleep(0.05)
    return [p for p in pids if alive(p)]


def kill_all(pids: list[int]) -> None:
    for pid in pids:
        with contextlib.suppress(OSError):
            os.kill(pid, signal.SIGKILL)


# --- phone apps (M16, ADR-019) ---

PHONE_IDEA = "A gym log phone app: add sets, see them listed, clear them."
"""An idea `nodes.target_of` reads as `flutter-android`."""
PHONE_IDS = ("c01", "c02", "c03")
"""The criteria the `flutter` scenario's shape keeps (its fourth, a CSS selector, is
dropped)."""
PHONE_ALL = "c01 c02 c03 c04 c05 c06"


def phone_main(passes: str = PHONE_ALL, fails: str = "") -> str:
    """A `lib/main.dart` with the markers `ScriptedFlutterKit` reads: `// passes: <ids>` and
    `// fails: <item names>`."""
    lines = ["import 'package:flutter/widgets.dart';", f"// passes: {passes}"]
    if fails:
        lines.append(f"// fails: {fails}")
    lines += [
        "void main() => runApp(const FactoryApp());",
        "class FactoryApp extends StatelessWidget {",
        "  const FactoryApp({super.key});",
        "  @override",
        "  Widget build(BuildContext context) => const SizedBox.shrink();",
        "}",
    ]
    return "\n".join(lines) + "\n"


def write_phone_main(passes: str = PHONE_ALL, fails: str = "") -> list[Any]:
    """The stand-in's action: write `lib/main.dart` with markers."""
    return ["write", "lib/main.dart", phone_main(passes, fails)]


def oc_phone_success(passes: str = PHONE_ALL, text: str = DONE_TEXT) -> list[list[Any]]:
    return [write_phone_main(passes), oc_text(text), oc_step()]


def phone_approve(
    builder: str = "opencode", criteria_ids: tuple[str, ...] = PHONE_IDS, **extra: Any
) -> dict[str, Any]:
    """Approve a phone spec: its target, an outside builder and the warning flag."""
    return {
        "decision": "approve",
        "criteria": list(criteria_ids),
        "builder": builder,
        "builder_warning_shown": True,
        "target": "flutter-android",
        **extra,
    }


def phone_engine(settings: Settings, kit: Any = None, checker: Any = None) -> Engine:
    """A scripted engine on the `flutter` scenario, with `kit` (default: the scenario's
    `ScriptedFlutterKit`) and optionally another web checker."""
    sc = scenarios.load("flutter", settings.data_dir)
    plugs = sc.plugs
    if kit is not None:
        plugs = dataclasses.replace(plugs, flutter=kit)
    if checker is not None:
        plugs = dataclasses.replace(plugs, checker=checker)
    return Engine(settings, plugs=plugs, models=sc.models)


def file_hashes(root: Path, skip: tuple[str, ...] = (".git",)) -> dict[str, str]:
    """sha256 of every regular file under `root` by relative path, top-level `skip` left
    out (links not followed)."""
    import hashlib

    out: dict[str, str] = {}
    for here, dirs, names in os.walk(root, followlinks=False):
        if Path(here) == root:
            dirs[:] = [d for d in dirs if d not in skip]
        for n in names:
            p = Path(here) / n
            if p.is_file() and not p.is_symlink():
                out[p.relative_to(root).as_posix()] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


# --- the outside builder on a phone app, without an engine (M16 task 3) ---

PHONE_CRITS: list[dict[str, Any]] = criteria.validate_fixed(
    [
        {
            "says": "Add shows a row",
            "steps": [{"click": "add-set"}],
            "expect": [{"visible": "set-row-0"}],
        },
        {
            "says": "The total reads zero",
            "steps": [],
            "expect": [{"text": "total", "contains": "0"}],
        },
        {
            "says": "Two adds give two rows",
            "steps": [{"click": "add-set"}, {"click": "add-set"}],
            "expect": [{"count": "set-row-", "equals": 2}],
        },
    ],
    target=criteria.PHONE,
)
"""c01, c02, c03 by the phone rules."""
PHONE_PASS = "c01 c02 c03"
CRITERIA_TEST = "test/factory_criteria_test.dart"


@dataclass
class EventLog:
    """Stands in for `Record.append_event` behind a sink (`RecordSink.record`)."""

    events: list[tuple[str, str, str | None, dict[str, Any]]] = field(default_factory=list)

    def append_event(
        self, run_id: str, kind: str, stage: str | None, data: dict[str, Any], **_: Any
    ) -> int:
        self.events.append((run_id, kind, stage, dict(data)))
        return len(self.events)

    def of(self, kind: str) -> list[dict[str, Any]]:
        return [d for _, k, _, d in self.events if k == kind]


@dataclass
class EventSink(Sink):
    """A `Sink` with a `record`, `run_id` and `stage`, as `record.RecordSink` has."""

    record: EventLog = field(default_factory=EventLog)
    run_id: str = "r-20261207-0a0b0c"
    stage: str = "build"


@dataclass
class PhoneHarness:
    """One phone app's build request: the workspace holds the scripted skeleton and the
    generated criteria file (`flutter_target.protect`); checks go to `kit`."""

    settings: Settings
    run_id: str = "r-20261207-0a0b0c"
    kit: Any = None
    sink: EventSink = field(default_factory=EventSink)
    steps: list[dict[str, Any]] = field(default_factory=list)
    refused: list[list[str]] = field(default_factory=list)
    protected: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        from app_factory import flutter_target
        from app_factory.plugs import ScriptedFlutterKit

        if self.kit is None:
            self.kit = ScriptedFlutterKit()
        self.sink.run_id = self.run_id
        self.kit.prepare(self.workspace, self.settings)
        self.protected = flutter_target.protect(
            self.workspace, flutter_target.generate(PHONE_CRITS)
        )

    @property
    def workspace(self) -> Path:
        ws = self.settings.workspaces_dir / self.run_id
        ws.mkdir(parents=True, exist_ok=True)
        return ws

    @property
    def artifacts(self) -> Path:
        return self.settings.artifacts_dir / self.run_id

    def run_check(self, name: str) -> dict[str, Any]:
        self.artifacts.mkdir(parents=True, exist_ok=True)
        return self.kit.check(
            CheckRequest(
                run_id=self.run_id,
                workspace=self.workspace,
                round=0,
                artifacts=self.artifacts,
                data_dir=self.settings.data_dir,
                only=name,
                criteria=PHONE_CRITS,
                target=criteria.PHONE,
                protected=self.protected,
            )
        )

    def request(self, *, round: int = 0, changes: int = 0, **kw: Any) -> BuildRequest:
        values: dict[str, Any] = {
            "run_id": self.run_id,
            "workspace": self.workspace,
            "spec": {"title": "Gym log", "text": "A gym log phone app."},
            "standards": [],
            "findings": [],
            "round": round,
            "max_builder_calls": 20,
            "models": _no_models,
            "sink": self.sink,
            "run_check": self.run_check,
            "criteria": PHONE_CRITS,
            "failed_checks": [],
            "on_step": self.steps.append,
            "on_refused": self.refused.append,
            "room": lambda: (60.0, 1.50),
            "target": criteria.PHONE,
            "protected": self.protected,
            "protected_changes": changes,
        }
        values.update(kw)
        return BuildRequest(**values)

    def file(self, rel: str) -> bytes:
        return (self.workspace / rel).read_bytes()

    def original(self, rel: str) -> bytes:
        return str(self.protected[rel]["text"]).encode("utf-8")
