"""Caps on a run (hard rule 4; ADR-002 section 6). Pure: no I/O, no clock.

`check_caps` and `check_budget` decide the caps on a run. Callers reach them through the module
(`caps.check_caps(...)`, `caps.check_budget(...)`) so a switch-off plugin can patch it.
"""

import math
from collections.abc import Mapping
from dataclasses import asdict, dataclass, fields, replace

from app_factory.types import RunUsage

UNKNOWN_CALL_WORST_USD = 0.50
"""What one call with an unreported cost counts against a spend cap (hard rule 7)."""

ROUND_STAGES = frozenset({"build", "review"})
"""Stages that run once per fix round (ADR-002 section 11); the others run once per run."""

CAP_RETRIES = "cap:retries"
CAP_STEPS = "cap:steps"
CAP_TIME = "cap:time"
CAP_COST = "cap:cost"

STOP_REASONS: tuple[str, ...] = (
    # the caps (hard rule 4): `check_caps`, `check_budget`, the outside builder's clock
    CAP_RETRIES,
    CAP_STEPS,
    CAP_TIME,
    CAP_COST,
    # the taste stage's daily cost cap (`record.TASTE_CAP_REASON`, ADR-024)
    "daily taste cost cap reached",
    # refusals (`nodes.METER_REFUSED`, `runner.NOT_APPROVED`)
    "refused:meter",
    "refused:not-approved",
    # the person's own answer, and a follow-up's folder (`nodes.WORKSPACE_CHANGED`)
    "spec-rejected",
    "workspace changed outside the factory",
    # the guard (hard rule 11, `guard.reason`, `nodes.TESTS_CHANGED_TWICE`)
    "loop: a file went back to an earlier state twice",
    "loop: the same tool call {n} times",
    "loop: the same check failed {n} times with the same error",
    "stall: {n} steps with no new criterion passing",
    "the builder changed the criteria tests twice",
    # an outside builder (`outside_builder`, ADR-017 section 4.6)
    "builder: {name} not found",
    "builder: web-small only",
    "workspace: holds a link or an agent file",
    "workspace: .git could not be held",
    "workspace: an instruction file above the workspace",
    # a phone app (`nodes`, `flutter_checks`, ADR-019 sections 4.3 and 6.3)
    "flutter: the skeleton could not be made",
    "flutter: {item}",
    "red first: pub get --offline failed",
    "criterion {id} passes on an empty app",
    "the criteria tests do not compile",
)
"""Every `stop_reason` the engine can give a run (M24 B3), most specific first. `{...}`
stands for a value known only at run time (a number, a name, an id). The desktop keeps the
same list in `desktop/lib/ui/words.dart` (`stopReasons`), with plain words for each;
`tests/test_m24_busy_server.py` checks both against the engine's source."""


@dataclass(frozen=True)
class Caps:
    max_steps: int = 40
    """Stage executions, all attempts and kills included."""
    max_seconds: float = 1800.0
    """Working time; waiting at an approval does not count."""
    max_cost_usd: float = 2.00
    """Known cost + unknown_calls * UNKNOWN_CALL_WORST_USD."""
    max_retries: int = 2
    """Failed attempts allowed per stage and round: 1 + 2 attempts."""
    max_builder_calls: int = 20
    """Model calls per build attempt."""
    stall_steps: int = 6
    """Probed builder steps with no new criterion passing before the guard stops the run
    (hard rule 11, ADR-009 section 5)."""
    repeat_limit: int = 3
    """The same tool call, or the same check failing with the same error, this many times
    with no changing write in between, stops the run (ADR-009 section 5)."""

    def to_dict(self) -> dict[str, int | float]:
        """For the record's `runs.caps` JSON."""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, object]) -> "Caps":
        """Inverse of `to_dict`. Unknown keys are refused; missing keys take the default."""
        names = {f.name for f in fields(cls)}
        unknown = sorted(set(data) - names)
        if unknown:
            raise ValueError("unknown cap fields: " + ", ".join(unknown))
        kwargs: dict[str, int | float] = {}
        for f in fields(cls):
            if f.name not in data:
                continue
            value = data[f.name]
            if isinstance(value, bool) or not isinstance(value, int | float):
                raise ValueError(f"cap field {f.name} is not a number")
            kwargs[f.name] = int(value) if f.type in (int, "int") else float(value)
        return cls(**kwargs)  # type: ignore[arg-type]


def for_target(caps: Caps, target: str, *, max_seconds: float, max_cost_usd: float) -> Caps:
    """The run's caps for its build target (ADR-019 section 2.3): for `flutter-android`,
    `max_seconds` and `max_cost_usd` raised to the given values (the settings' Flutter
    caps), never lowered; every other cap, and every other target, unchanged."""
    if target != "flutter-android":
        return caps
    return replace(
        caps,
        max_seconds=max(caps.max_seconds, float(max_seconds)),
        max_cost_usd=max(caps.max_cost_usd, float(max_cost_usd)),
    )


@dataclass(frozen=True)
class WorstCase:
    without_kills: int
    """Upper bound on model calls per run when no process is killed."""
    with_kills: int
    """Upper bound when stages may be killed and rerun (bounded by the step cap)."""


def _cost_charged(usage: RunUsage) -> float:
    return usage.cost_known_usd + usage.unknown_calls * UNKNOWN_CALL_WORST_USD


def check_caps(caps: Caps, usage: RunUsage, stage: str, round: int) -> str | None:
    """The cap reason that stops the run at the entry of `stage` in `round`, or None.

    Order, first match wins:
    1. `cap:retries` when failed attempts of this stage and round > `max_retries`
       (the stage's own failure is the most specific reason);
    2. `cap:steps` when steps >= `max_steps`;
    3. `cap:time` when seconds >= `max_seconds`;
    4. `cap:cost` when known cost + unknown calls * UNKNOWN_CALL_WORST_USD >= `max_cost_usd`.
    """
    if usage.failed_attempts.get(f"{stage}:{round}", 0) > caps.max_retries:
        return CAP_RETRIES
    if usage.steps >= caps.max_steps:
        return CAP_STEPS
    return check_budget(caps, usage)


def check_budget(caps: Caps, usage: RunUsage) -> str | None:
    """Time and cost only, in that order: called before every model call."""
    if usage.seconds >= caps.max_seconds:
        return CAP_TIME
    if _cost_charged(usage) >= caps.max_cost_usd:
        return CAP_COST
    return None


def worst_case_calls(caps: Caps, per_stage_calls: Mapping[str, int], fix_rounds: int) -> WorstCase:
    """Upper bounds on model calls per run (ADR-002 section 11).

    Without kills: every stage and round has up to 1 + `max_retries` attempts; stages in
    `ROUND_STAGES` run in 1 + `fix_rounds` rounds. With kills: a killed stage counts a step
    but no failed attempt, so the bound is `max_steps` times the largest per-stage count.
    """
    attempts = 1 + caps.max_retries
    per_attempt = sum(
        calls * ((1 + fix_rounds) if stage in ROUND_STAGES else 1)
        for stage, calls in per_stage_calls.items()
    )
    largest = max(per_stage_calls.values(), default=0)
    return WorstCase(without_kills=attempts * per_attempt, with_kills=caps.max_steps * largest)


MIN_RAISE_SECONDS = 60.0
"""M60 review F9: a raised time cap is at least this much higher (a cap of 0 times 1.5 is
still 0)."""


def raised(caps: Caps, usage: RunUsage, reason: str) -> Caps | None:
    """M60 B1: the run's caps with the one cap that stopped it (`reason`) raised, for a
    resume the person asked for; None when `reason` is no cap, or that cap cannot go
    strictly higher (review F9: an endless one). From what is used or the cap, whichever is
    more, half as much again, and at least one step, `MIN_RAISE_SECONDS` or
    `UNKNOWN_CALL_WORST_USD` more (review F9: a cap of 0 becomes positive); retries one
    more failed attempt than any stage has had. Only the person's resume through the local
    API calls this (hard rule 4: a cap is never raised by a model or by data)."""
    if reason == CAP_STEPS:
        base = max(caps.max_steps, usage.steps)
        return replace(caps, max_steps=base + max(base // 2, 1))
    if reason == CAP_TIME:
        base = max(caps.max_seconds, usage.seconds)
        seconds = max(base * 1.5, base + MIN_RAISE_SECONDS)
        return replace(caps, max_seconds=seconds) if _higher(seconds, caps.max_seconds) else None
    if reason == CAP_COST:
        base = max(caps.max_cost_usd, _cost_charged(usage))
        cost = max(base * 1.5, base + UNKNOWN_CALL_WORST_USD)
        return replace(caps, max_cost_usd=cost) if _higher(cost, caps.max_cost_usd) else None
    if reason == CAP_RETRIES:
        failed = max(usage.failed_attempts.values(), default=0)
        return replace(caps, max_retries=max(caps.max_retries + 1, failed))
    return None


def _higher(new: float, old: float) -> bool:
    return math.isfinite(new) and new > old
