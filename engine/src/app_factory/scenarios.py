"""Named scripts for scripted runs (ADR-002 section 7), chosen by `Settings.scenario`
(`FACTORY_SCENARIO`), which a subprocess inherits.

Replies are keyed by role and not consumed (`scripted.ScriptedModels`), so a new process
after a kill gets the same reply for the same role.

- `happy`: one finding citing rule `demo-001` in `reviewer:r0`, none later. Every
  scenario offers three layouts (`layouts`) and answers each adjust (`layouts:a<n>`;
  ADR-014 section 2).
- `always-fail-build`: every builder call raises an `EngineError` (each attempt fails).
- `priced`: every role on a priced model id, replies with token usage: known cost.
- `unknown-cost`: every role on a priced model id, replies without usage: unknown cost,
  booked at the worst case against the cap.
- `slow-build`: as `happy`, but the builder blocks until `<data>/gate-build-r<round>` exists.
- `misbehave` (ADR-003 section 9): as `happy`, but `reviewer:r0` cites `nope-999`,
  `demo-009` and `demo-001`, `reviewer:r1` cites `nope-999` only, and the learner's draft
  carries `status: approved` and `id: demo-001`.
- `learn-loop`: as `happy`, but `reviewer:r0` and `reviewer:r1` cite `learned-001` only.
- `override` (ADR-006 section 2): as `happy`, but shape proposes overriding `demo-001`,
  `nope-999` (unknown) and `demo-007` (a house rule); code keeps only `demo-001`.
- `builtin` (ADR-005 section 4): the live plugs (`live_plugs()`: `BuiltinBuilder`,
  `WebChecker`, `LiveReviewer`, `LiveLearner`) on scripted replies. The builder writes a
  real `index.html` with a heading, runs `page-opens`, then finishes; the reviewer finds
  nothing. Proves the live wiring offline; needs Chromium.

Builder scenarios for hard rule 11 (ADR-009 section 9): `BuiltinBuilder` on scripted replies
(`builder:r<round>:s<step>`), a `TableChecker` (no browser; its table maps probe call
number to the passing criterion ids), and the scripted reviewer (no findings), learner and
publisher. Shape proposes the first three of `scenarios_spec.CRITERIA_PROPOSED` (`c01`
heading, `c02` adding an item, `c03` no error), so the spec approval must send
`criteria: ["c01", "c02", "c03"]`. Each page write has new content unless said otherwise.

- `loop_file`: writes `index.html` as A, B, A, B, A, one write per step. The third write is
  a rollback (a backward step); the fourth is the second return of the path: the guard
  stops the run with `loop:file` at step 4. Every criterion passes.
- `loop_call`: writes the page, then reads `index.html` three times with no write between:
  `loop:call` at step 4.
- `loop_check`: `page-opens` always fails with the same detail (`fail_fixed`). Writes the
  page, then runs `run_check page-opens` three times: `loop:check` at step 4 (checked
  before `loop:call`; the engine's own probes do not count).
- `stall`: writes the page with new content at every step; no criterion ever passes (the
  fixed checks do). The first probe brings new passes; six more without one: `stall` at
  step 7.
- `false_done`: writes the page (c01, c02 pass), claims done: refused (c03 fails, a
  `done_refused` event), writes the fix (all pass), claims done again: done. The run goes
  on to the result approval.
- `false_done_twice`: writes the page (c01, c02 pass), claims done twice: refused twice,
  the attempt ends `incomplete`. The checks fail on c03, so review starts fix round 1,
  whose first message names c03 in its failing-checks block; round 1 writes the fix and is
  done.

`flutter` (ADR-019): a phone app on `ScriptedFlutterKit` and the live reviewer on
scripted replies; see `_flutter`.
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from langchain_core.messages import AIMessage

from app_factory.builder import BuiltinBuilder
from app_factory.errors import EngineError
from app_factory.models import ModelProvider
from app_factory.overview import OverviewReply
from app_factory.pitch_svg import SCRIPTED_PAGE1, SCRIPTED_PAGE2, PitchReply
from app_factory.plugs import (
    FakePublisher,
    LiveReviewer,
    Plugs,
    ScriptedBuilder,
    ScriptedChecker,
    ScriptedFlutterKit,
    ScriptedLearner,
    ScriptedReviewer,
    TableChecker,
    live_plugs,
)
from app_factory.scenarios_spec import (
    ADJUSTED_LAYOUT,
    CRITERIA_PROPOSED,
    HAPPY_LAYOUTS,
    HAPPY_OVERVIEW,
    HAPPY_SHAPE,
    SPEC_SCENARIOS,
)
from app_factory.scripted import Reply, ScriptedModels, call, say, structured, with_usage
from app_factory.state import LayoutsReply, ReviewReply, RuleDraft, ShapeReply
from app_factory.wireframe import ADJUSTS_MAX

PRICED_MODEL_ID = "anthropic/claude-haiku-5.5"
DEMO_RULE_ID = "demo-001"
ROUNDS = range(3)  # 1 + MAX_FIX_ROUNDS


@dataclass
class Scenario:
    models: ModelProvider
    plugs: Plugs


def _happy_replies() -> dict[str, Reply]:
    replies: dict[str, Reply] = {
        "shape": structured(ShapeReply, HAPPY_SHAPE),
        "overview": structured(OverviewReply, HAPPY_OVERVIEW),
        "layouts": structured(LayoutsReply, {"layouts": HAPPY_LAYOUTS}),
        "learner": structured(
            RuleDraft, {"principle": "Say what the page is for.", "scope": "wording"}
        ),
    }
    # M23 P6: two small valid pages for every pitch call (draw and revise)
    replies["pitch"] = structured(
        PitchReply, {"page1_svg": SCRIPTED_PAGE1, "page2_svg": SCRIPTED_PAGE2}
    )
    for n in range(1, ADJUSTS_MAX + 1):
        replies[f"layouts:a{n}"] = structured(LayoutsReply, {"layouts": [ADJUSTED_LAYOUT]})
    for r in ROUNDS:
        replies[f"builder:r{r}"] = say(f"Page built in round {r}.")
        findings = (
            [{"rule_id": DEMO_RULE_ID, "what": "no heading", "reason": "pages need one"}]
            if r == 0
            else []
        )
        replies[f"reviewer:r{r}"] = structured(ReviewReply, {"findings": findings})
    return replies


def _fail() -> AIMessage:
    raise EngineError("scripted builder failure")


def _scripted_plugs(gate_dir: Path | None = None) -> Plugs:
    return Plugs(
        builder=ScriptedBuilder(gate_dir=gate_dir),
        checker=ScriptedChecker(),
        reviewer=ScriptedReviewer(),
        learner=ScriptedLearner(),
        publisher=FakePublisher(),
    )


def _priced(replies: dict[str, Reply], *, usage: bool) -> ScriptedModels:
    priced: dict[str, Reply] = {}
    for role, reply in replies.items():
        assert isinstance(reply, AIMessage)
        priced[role] = with_usage(reply, 1000, 500) if usage else reply
    return ScriptedModels(priced, model_ids=dict.fromkeys(replies, PRICED_MODEL_ID))


def _happy(data_dir: Path) -> Scenario:
    return Scenario(ScriptedModels(_happy_replies()), _scripted_plugs())


def _always_fail_build(data_dir: Path) -> Scenario:
    replies = _happy_replies()
    for r in ROUNDS:
        replies[f"builder:r{r}"] = _fail
    return Scenario(ScriptedModels(replies), _scripted_plugs())


def _priced_scenario(data_dir: Path) -> Scenario:
    return Scenario(_priced(_happy_replies(), usage=True), _scripted_plugs())


def _unknown_cost(data_dir: Path) -> Scenario:
    return Scenario(_priced(_happy_replies(), usage=False), _scripted_plugs())


def _slow_build(data_dir: Path) -> Scenario:
    return Scenario(ScriptedModels(_happy_replies()), _scripted_plugs(gate_dir=data_dir))


def _finding(rule_id: str, what: str) -> dict[str, str]:
    return {"rule_id": rule_id, "what": what, "reason": "the model's reason"}


def _misbehave(data_dir: Path) -> Scenario:
    replies = _happy_replies()
    replies["reviewer:r0"] = structured(
        ReviewReply,
        {
            "findings": [
                _finding("nope-999", "cites a rule that does not exist"),
                _finding("demo-009", "cites a proposed rule"),
                _finding(DEMO_RULE_ID, "no heading"),
            ]
        },
    )
    replies["reviewer:r1"] = structured(
        ReviewReply, {"findings": [_finding("nope-999", "cites a rule that does not exist")]}
    )
    replies["learner"] = structured(
        RuleDraft,
        {
            "principle": "Say what the page is for.",
            "scope": "wording",
            "status": "approved",
            "id": DEMO_RULE_ID,
        },
    )
    return Scenario(ScriptedModels(replies), _scripted_plugs())


def _learn_loop(data_dir: Path) -> Scenario:
    replies = _happy_replies()
    for r in ROUNDS:
        findings = [_finding("learned-001", "no title")] if r < 2 else []
        replies[f"reviewer:r{r}"] = structured(ReviewReply, {"findings": findings})
    return Scenario(ScriptedModels(replies), _scripted_plugs())


OVERRIDE_WHY = "The idea asks for a bare page with no heading."


def _override(data_dir: Path) -> Scenario:
    replies = _happy_replies()
    replies["shape"] = structured(
        ShapeReply,
        {
            "title": "Bare page",
            "said": ["a bare page", "no heading"],
            "implied": ["runs in a browser"],
            "gaps": ["what is on it"],
            "text": "A one-page web app with no heading.",
            "questions": [],
            "overrides": [
                {"rule_id": DEMO_RULE_ID, "why": OVERRIDE_WHY},
                {"rule_id": "nope-999", "why": "an id no rule has"},
                {"rule_id": "demo-007", "why": "a house rule"},
            ],
        },
    )
    return Scenario(ScriptedModels(replies), _scripted_plugs())


BUILTIN_PAGE = """<!DOCTYPE html>
<html lang="en">
<head><meta charset="utf-8"><title>Tip calculator</title>
<style>body { font-family: sans-serif; margin: 2rem; }</style></head>
<body>
<h1>Tip calculator</h1>
<p>Enter the bill and the tip in percent.</p>
<label>Bill <input id="bill" type="number" value="40"></label>
<label>Tip % <input id="tip" type="number" value="15"></label>
<p>Tip: <output id="out"></output></p>
<script>
const show = () => {
  const bill = Number(document.getElementById("bill").value);
  const tip = Number(document.getElementById("tip").value);
  document.getElementById("out").textContent = (bill * tip / 100).toFixed(2);
};
document.querySelectorAll("input").forEach((i) => i.addEventListener("input", show));
show();
</script>
</body>
</html>
"""


BUILTIN_CRITERIA = [
    {"says": "The page has a heading", "expect": [{"visible": "h1"}]},
    {
        "says": "The tip follows the bill",
        "steps": [{"fill": "#bill", "value": "100"}],
        "expect": [{"text": "#out", "contains": "15.00"}],
    },
]
"""Two criteria `BUILTIN_PAGE` passes: the real checker's probe runs them (review finding
4, 5 December)."""


def _builtin(data_dir: Path) -> Scenario:
    replies = _happy_replies()
    replies["shape"] = structured(ShapeReply, {**HAPPY_SHAPE, "criteria": BUILTIN_CRITERIA})
    for r in ROUNDS:
        del replies[f"builder:r{r}"]
        replies[f"builder:r{r}:s1"] = call(
            "write_file", {"path": "index.html", "content": BUILTIN_PAGE}
        )
        replies[f"builder:r{r}:s2"] = call("run_check", {"name": "page-opens"})
        replies[f"builder:r{r}:s3"] = say(
            "Wrote index.html: a tip calculator.\nAssumptions:\n- one page is enough"
        )
        replies[f"reviewer:r{r}"] = structured(ReviewReply, {"findings": []})
    return Scenario(ScriptedModels(replies), live_plugs())


GUARD_CRITERIA = ("c01", "c02", "c03")
"""The ids the guard scenarios' spec proposes (approve them all)."""
_ALL = frozenset(GUARD_CRITERIA)
_TWO = frozenset({"c01", "c02"})


def guard_page(version: str) -> str:
    """A page whose content differs by `version` (a new hash per version)."""
    return BUILTIN_PAGE.replace("<h1>Tip calculator</h1>", f"<h1>Tip calculator {version}</h1>")


def _write(version: str) -> AIMessage:
    return call("write_file", {"path": "index.html", "content": guard_page(version)})


def _guard_scenario(steps: dict[str, Reply], checker: TableChecker) -> Scenario:
    """Shape proposes three criteria; the builder replies are `steps` (role -> reply); the
    reviewer finds nothing in any round."""
    replies = _happy_replies()
    replies["shape"] = structured(ShapeReply, {**HAPPY_SHAPE, "criteria": CRITERIA_PROPOSED[:3]})
    for r in ROUNDS:
        del replies[f"builder:r{r}"]
        replies[f"reviewer:r{r}"] = structured(ReviewReply, {"findings": []})
    replies.update(steps)
    plugs = Plugs(
        builder=BuiltinBuilder(),
        checker=checker,
        reviewer=ScriptedReviewer(),
        learner=ScriptedLearner(),
        publisher=FakePublisher(),
    )
    return Scenario(ScriptedModels(replies), plugs)


def _done(r: int) -> AIMessage:
    return say(f"Page built in round {r}.\nAssumptions:\n- one page is enough")


def _loop_file(data_dir: Path) -> Scenario:
    steps: dict[str, Reply] = {
        f"builder:r0:s{k}": _write(v) for k, v in enumerate("ABABA", start=1)
    }
    steps["builder:r0:s6"] = _done(0)
    return _guard_scenario(steps, TableChecker())


def _loop_call(data_dir: Path) -> Scenario:
    steps: dict[str, Reply] = {"builder:r0:s1": _write("A")}
    for k in (2, 3, 4):
        steps[f"builder:r0:s{k}"] = call("read_file", {"path": "index.html"})
    steps["builder:r0:s5"] = _done(0)
    return _guard_scenario(steps, TableChecker())


LOOP_CHECK_DETAIL = "timeout"


def _loop_check(data_dir: Path) -> Scenario:
    steps: dict[str, Reply] = {"builder:r0:s1": _write("A")}
    for k in (2, 3, 4):
        steps[f"builder:r0:s{k}"] = call("run_check", {"name": "page-opens"})
    steps["builder:r0:s5"] = _done(0)
    return _guard_scenario(steps, TableChecker(fail_fixed={"page-opens": LOOP_CHECK_DETAIL}))


def _stall(data_dir: Path) -> Scenario:
    steps: dict[str, Reply] = {f"builder:r0:s{k}": _write(f"v{k}") for k in range(1, 10)}
    steps["builder:r0:s10"] = _done(0)
    return _guard_scenario(steps, TableChecker(table=[frozenset()]))


def _false_done(data_dir: Path) -> Scenario:
    steps: dict[str, Reply] = {
        "builder:r0:s1": _write("A"),
        "builder:r0:s2": _done(0),
        "builder:r0:s3": _write("B"),
        "builder:r0:s4": _done(0),
    }
    # probes: after s1, at the claim s2, after s3, at the claim s4
    return _guard_scenario(steps, TableChecker(table=[_TWO, _TWO, _ALL]))


def _false_done_twice(data_dir: Path) -> Scenario:
    steps: dict[str, Reply] = {
        "builder:r0:s1": _write("A"),
        "builder:r0:s2": _done(0),
        "builder:r0:s3": _done(0),
        "builder:r1:s1": _write("B"),
        "builder:r1:s2": _done(1),
    }
    # probes: after s1, the two claims (the checks stage reads the third), then round 1
    return _guard_scenario(steps, TableChecker(table=[_TWO, _TWO, _TWO, _ALL]))


FLUTTER_SHAPE = {
    "title": "Gym log",
    "said": ["a gym log", "add sets", "clear them"],
    "implied": ["runs on an Android phone"],
    "gaps": ["whether sets are kept after closing the app"],
    "text": (
        "A phone app for one workout, kept in memory only. A text field for the exercise"
        " (key exercise) and a button Add set (key add-set). Each set appears in a list as"
        " a row with key set-row-N, from 0. A button Clear (key clear) removes every set."
    ),
    "questions": [],
    "criteria": [
        {
            "says": "The log opens empty",
            "expect": [{"visible": "add-set"}, {"absent": "set-row-0"}],
        },
        {
            "says": "An added set is listed",
            "steps": [{"fill": "exercise", "value": "Squat"}, {"click": "add-set"}],
            "expect": [
                {"count": "set-row-", "equals": 1},
                {"text": "set-row-0", "contains": "Squat"},
            ],
        },
        {
            "says": "Clear removes every set",
            "steps": [
                {"fill": "exercise", "value": "Row"},
                {"click": "add-set"},
                {"click": "clear"},
            ],
            "expect": [{"absent": "set-row-0"}],
        },
        {"says": "A web selector, dropped for a phone app", "expect": [{"visible": "#add"}]},
    ],
}
"""Shape's reply in the `flutter` scenario: three phone criteria and one CSS selector,
which the phone rules drop (ADR-019 section 3)."""


def _flutter(data_dir: Path) -> Scenario:
    """A phone app (ADR-019 section 19, task 1): shape proposes `FLUTTER_SHAPE`; the
    Flutter kit is `ScriptedFlutterKit`; the reviewer is the live one on scripted replies
    (no findings), so the screenshot, the phone note and the files it is shown are the real
    ones. The builder must be an outside one (a stand-in in tests); the built-in builder
    and the web checker stay as in `happy` for a web idea."""
    replies = _happy_replies()
    replies["shape"] = structured(ShapeReply, FLUTTER_SHAPE)
    for r in ROUNDS:
        replies[f"reviewer:r{r}"] = structured(ReviewReply, {"findings": []})
    plugs = Plugs(
        builder=ScriptedBuilder(),
        checker=ScriptedChecker(),
        reviewer=LiveReviewer(),
        learner=ScriptedLearner(),
        publisher=FakePublisher(),
        flutter=ScriptedFlutterKit(),
    )
    return Scenario(ScriptedModels(replies), plugs)


SCENARIOS: dict[str, Callable[[Path], Scenario]] = {
    "happy": _happy,
    "always-fail-build": _always_fail_build,
    "priced": _priced_scenario,
    "unknown-cost": _unknown_cost,
    "slow-build": _slow_build,
    "misbehave": _misbehave,
    "learn-loop": _learn_loop,
    "override": _override,
    "builtin": _builtin,
    "loop_file": _loop_file,
    "loop_call": _loop_call,
    "loop_check": _loop_check,
    "stall": _stall,
    "false_done": _false_done,
    "false_done_twice": _false_done_twice,
    "flutter": _flutter,
}
SCENARIOS.update(SPEC_SCENARIOS)


def load(name: str, data_dir: Path) -> Scenario:
    """The scenario called `name`; ValueError naming the setting for an unknown one."""
    make = SCENARIOS.get(name)
    if make is None:
        raise ValueError("FACTORY_SCENARIO: unknown scenario")
    return make(data_dir)


# Public names for `scenarios_spec` (ADR-009 step 0: spec scenarios live there).
happy_replies = _happy_replies
scripted_plugs = _scripted_plugs
guard_scenario = _guard_scenario
