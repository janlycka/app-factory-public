"""The loop and stall guard (hard rule 11; ADR-009 section 5). Pure functions over the
trace of one build attempt: no I/O, no clock, no model. The builder calls `guard.check`
through this module after every step (a switch-off plugin patches it); evaluation C's
metrics read the same trace.

Signals (each with `repeat_limit` / `stall_steps` from the run's caps):

- `loop:file`: the second time a path returns to a hash it had before its previous one.
  The first return is a rollback: counted by `backward_steps`, no stop.
- `loop:check`: the same (check, detail) failure of the model's own `run_check`
  `repeat_limit` times with no changing write in between. The engine's own probes never
  count (review, 5 December). Checked before `loop:call`, which it would also trip.
- `loop:call`: the same (tool, canonical args) `repeat_limit` times with no changing
  write in between.
- `stall`: `stall_steps` probed steps without an id passing that never passed before in
  this attempt; never while every probed item passes, and never on a step whose probe
  could not run.

`signals` lists every kind that fires (evaluation C's `loop` arm observes them without
stopping; ADR-010 section 3).
"""

from dataclasses import dataclass, field
from typing import Literal

from app_factory.caps import Caps
from app_factory.check_names import PROBE

StopKind = Literal["loop:file", "loop:call", "loop:check", "stall"]
STOP_KINDS: tuple[StopKind, ...] = ("loop:file", "loop:check", "loop:call", "stall")
DETAIL_MAX = 80


@dataclass(frozen=True)
class Call:
    """One tool call of a step."""

    name: str
    args_key: str
    """Canonical JSON of the arguments (`json.dumps(args, sort_keys=True)`)."""
    path: str | None = None
    """`write_file` only: the path written, relative to the workspace."""
    sha: str | None = None
    """`write_file` only: sha256 of the content after the write."""
    changed: bool = False
    """`write_file` only: the write changed the file's hash."""
    failed_check: tuple[str, str] | None = None
    """A failed `run_check`: (check name, detail)."""


@dataclass(frozen=True)
class Step:
    """One builder step: one model reply and the tool calls it made."""

    calls: tuple[Call, ...] = ()
    passing: frozenset[str] | None = None
    """The probe's passing item names after this step, or None when it did not run (for
    `stall`; never for `loop:check`)."""
    failed: tuple[tuple[str, str], ...] = ()
    """The probe's failed items as (name, detail), when it ran."""
    total: int | None = None
    """The probe's item count, when it ran."""


@dataclass
class Trace:
    steps: list[Step] = field(default_factory=list)


@dataclass(frozen=True)
class Stop:
    kind: StopKind
    detail: str
    """A path, tool name or check name: escaped and at most `DETAIL_MAX` characters."""


def reason(kind: StopKind, caps: Caps) -> str:
    """The run's `stop_reason`: fixed text, never model text (ADR-009 section 5)."""
    return {
        "loop:file": "loop: a file went back to an earlier state twice",
        "loop:call": f"loop: the same tool call {caps.repeat_limit} times",
        "loop:check": f"loop: the same check failed {caps.repeat_limit} times with the same error",
        "stall": f"stall: {caps.stall_steps} steps with no new criterion passing",
    }[kind]


def clean(text: str) -> str:
    """A detail as it may be shown: control characters escaped, at most `DETAIL_MAX`."""
    out = "".join(
        c if c.isprintable() else c.encode("unicode_escape").decode("ascii") for c in text
    )
    return out[:DETAIL_MAX]


def _returns(trace: Trace) -> list[str]:
    """The path of every write that returned its path to a hash it had before its
    previous one, in order. A write that did not change the hash is no state change."""
    history: dict[str, list[str]] = {}
    found: list[str] = []
    for step in trace.steps:
        for c in step.calls:
            if c.path is None or c.sha is None or not c.changed:
                continue
            seen = history.setdefault(c.path, [])
            if c.sha in seen[:-1]:
                found.append(c.path)
            seen.append(c.sha)
    return found


def _loop_file(trace: Trace) -> Stop | None:
    count: dict[str, int] = {}
    for path in _returns(trace):
        count[path] = count.get(path, 0) + 1
        if count[path] >= 2:
            return Stop("loop:file", clean(path))
    return None


def _repeats(trace: Trace, caps: Caps, kind: StopKind) -> Stop | None:
    """`loop:call` or `loop:check`: the same key `repeat_limit` times with no changing
    write in between. A changing write starts the count again (itself included)."""
    count: dict[tuple[str, str], int] = {}

    def seen(key: tuple[str, str]) -> Stop | None:
        count[key] = count.get(key, 0) + 1
        if count[key] >= caps.repeat_limit:
            return Stop(kind, clean(key[0]))
        return None

    for step in trace.steps:
        for c in step.calls:
            if c.changed:
                count.clear()
            key = (c.name, c.args_key) if kind == "loop:call" else c.failed_check
            if key is not None and (stop := seen(key)) is not None:
                return stop
    # The engine's own probes never count here (review finding 2, 5 December): after a
    # refused done claim, one `run_check` by the model must not make three.
    return None


def _stall(trace: Trace, caps: Caps) -> Stop | None:
    ever: set[str] = set()
    without = 0
    for step in trace.steps:
        if step.passing is None:
            continue  # only probed steps count
        if any(name == PROBE for name, _ in step.failed):
            continue  # the checker could not run: not the builder's stall
        if not step.failed and (step.total is None or len(step.passing) >= step.total):
            without = 0  # every item passes: the done check covers this case
            ever |= step.passing
            continue
        if step.passing - ever:
            without = 0
            ever |= step.passing
            continue
        without += 1
        if without >= caps.stall_steps:
            return Stop("stall", clean(",".join(name for name, _ in step.failed)))
    return None


def check(trace: Trace, caps: Caps) -> Stop | None:
    """The first signal that fires on `trace`, in the order of `STOP_KINDS`, or None."""
    return (
        _loop_file(trace)
        or _repeats(trace, caps, "loop:check")
        or _repeats(trace, caps, "loop:call")
        or _stall(trace, caps)
    )


def signals(trace: Trace, caps: Caps) -> list[StopKind]:
    """Every signal that fires on `trace`, in the order of `STOP_KINDS` (where `check`
    names only the first). Pure, like `check`."""
    found = {
        "loop:file": _loop_file(trace),
        "loop:check": _repeats(trace, caps, "loop:check"),
        "loop:call": _repeats(trace, caps, "loop:call"),
        "stall": _stall(trace, caps),
    }
    return [kind for kind in STOP_KINDS if found[kind] is not None]


def backward_steps(trace: Trace) -> int:
    """How many writes returned a path to a hash it had before its previous one (the
    rollbacks and loops of evaluation C)."""
    return len(_returns(trace))
