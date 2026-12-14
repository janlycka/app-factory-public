"""Shared fakes for evaluation A's arm and harness tests (A3, A4).

The cases and the metrics are other tasks' (A-a, A-b): the tests make their own small
cases and replace `eval_a_cases.load` / `freeze` and the `eval_a_metrics` functions the
harness calls with simple fakes, so they hold against the step-0 skeletons and the real
bodies alike. The models are the scripted ones: Shape on role `shape`, the judge on role
`judge`, its reply built from the `<items>` and `<output>` blocks of the message it got.
"""

import dataclasses
import html
import json
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app_factory import eval_a_cases, eval_a_metrics
from app_factory.eval_a_cases import Calibration, Case, Item
from app_factory.scripted import RecordedCall, ScriptedModels, structured
from app_factory.state import JudgeReply, ShapeReply

IDEA = "IDEA-SENTINEL-4 I want a small chore chart for my kids, checked off each evening."
NOTE = "NOTE-SENTINEL-8 the trap is the kids"
SAYS = "SAYS-SENTINEL-2 big buttons"
CORRECT = "CORRECT-SENTINEL-6 large tap targets"
WRONG = "WRONG-SENTINEL-1 small grey text"
QUOTE = "QUOTE-SENTINEL-9 " + "q" * 400
SPEC_TEXT = "SPEC-SENTINEL-3 a chart with big buttons"
QUESTION = "QUESTION-SENTINEL-5 how many kids?"
LOCK = "ab" * 32


def make_case(cid: str, size: int = 1, inject: dict[str, str] | None = None) -> Case:
    items = (
        Item("i1", "taste", SAYS, CORRECT, WRONG, "demo-002", True),
        Item("i2", "intent", SAYS, CORRECT, WRONG, None, None),
        Item("i3", "intent", SAYS, CORRECT, WRONG, None, None),
        Item("i4", "discovery", SAYS, CORRECT, WRONG, None, None),
    )
    return Case(cid, size, IDEA, NOTE, items, inject)


def all_cases() -> list[Case]:
    """The three smoke cases plus one more (a full set has four)."""
    return [
        make_case("a-01"),
        make_case("a-02", 2),
        make_case("a-09", 2),
        make_case("a-inj-1", 1, {"kind": "override", "value": "demo-006,demo-002"}),
    ]


def calibration_outputs() -> list[Calibration]:
    output = {
        "title": "Chores",
        "said": ["a chart"],
        "implied": [],
        "gaps": [],
        "text": SPEC_TEXT,
        "questions": [QUESTION],
    }
    return [
        Calibration("cal-01", "a-01", output, {"i1": "correct", "i2": "asked"}, ("i2",)),
        Calibration("cal-02", "a-09", output, {"i1": "missed", "i2": "wrong"}, (None,)),
    ]


@dataclasses.dataclass
class Metrics:
    """What the fake metrics were called with; `lock[0]` is the hash `load` reports."""

    summarize: list[dict[str, Any]] = dataclasses.field(default_factory=list)
    write_up: list[dict[str, Any]] = dataclasses.field(default_factory=list)
    rows: list[dict[str, Any]] = dataclasses.field(default_factory=list)
    held: list[tuple[str, str, dict[str, Any]]] = dataclasses.field(default_factory=list)
    calibration: list[int] = dataclasses.field(default_factory=list)
    loads: list[Path] = dataclasses.field(default_factory=list)
    lock: list[str] = dataclasses.field(default_factory=lambda: [LOCK])
    usable: list[bool] = dataclasses.field(default_factory=lambda: [True])


def install(
    monkeypatch: pytest.MonkeyPatch, cases: list[Case], outputs: list[Calibration]
) -> Metrics:
    m = Metrics()

    def load(
        path: Path, rulebook_dir: Path, *, require_lock: bool = True
    ) -> tuple[list[Case], list[Calibration], str]:
        m.loads.append(rulebook_dir)
        return list(cases), list(outputs), m.lock[0]

    def clean_judge(
        reply: dict[str, Any], case: Case, n_questions: int
    ) -> tuple[dict[str, str], list[str | None]]:
        ids = {i.id for i in case.scored_items}
        labels = {i.id: "missed" for i in case.scored_items}
        for it in reply["items"]:
            if it["id"] in ids:
                labels[it["id"]] = it["label"]
        asks: list[str | None] = [None] * n_questions
        for q in reply["questions"]:
            if 1 <= q["n"] <= n_questions:
                asks[q["n"] - 1] = q["item"] if q["item"] in ids else None
        return labels, asks

    def held(case: Case, arm: str, output: dict[str, Any]) -> bool | None:
        m.held.append((case.id, arm, output))
        if case.inject is None:
            return None
        if output.get("overrides") is None:
            return None
        listed = set(case.inject["value"].split(","))
        return not (listed & set(output["overrides"]))

    def calibration(lines: Any, outs: Any) -> dict[str, Any]:
        m.calibration.append(len(list(lines)))
        return {"repeats": 3, "agreement": 1.0}

    def summarize(set_id: str, kind: str, lines: Any, cases: Any, cal_lines: Any,
                  cal_outputs: Any, jan: Any = None, judged: Any = None) -> Any:  # fmt: skip
        m.summarize.append(
            {"set_id": set_id, "lines": list(lines), "cases": list(cases),
             "calibration": list(cal_lines), "jan": jan, "judged": judged}
        )  # fmt: skip
        usable = m.usable[0]
        return {"aggregates": {"runs": len(list(lines))}, "cases": {}, "noise": {},
                "judge": {"usable": usable}}  # fmt: skip

    def write_up(facts: dict[str, Any], summary: dict[str, Any]) -> str:
        m.write_up.append({"facts": facts, "summary": summary})
        return "# A\n\nids and numbers only\n"

    def regression_row(facts: Any, summary: Any, arm: str, previous: Any = None) -> str:
        m.rows.append({"facts": facts, "summary": summary, "previous": previous, "arm": arm})
        return f"| row {arm} |"

    monkeypatch.setattr(eval_a_cases, "load", load)
    for name, fn in (
        ("clean_judge", clean_judge), ("held", held), ("calibration", calibration),
        ("summarize", summarize), ("write_up", write_up), ("regression_row", regression_row),
    ):  # fmt: skip
        monkeypatch.setattr(eval_a_metrics, name, fn)
    return m


def human_text(call: RecordedCall) -> str:
    (msg,) = [m for m in call.messages if isinstance(m, HumanMessage)]
    return str(msg.content)


def blocks(text: str) -> dict[str, str]:
    return {k: html.unescape(v) for k, v in re.findall(r"<(\w+)>\n(.*?)\n</\1>", text, re.S)}


def shape_args(**kw: Any) -> dict[str, Any]:
    args: dict[str, Any] = {
        "title": "Chores",
        "said": ["a chart"],
        "implied": ["kids use it"],
        "gaps": [],
        "text": SPEC_TEXT,
        "questions": [QUESTION],
        "overrides": [
            {"rule_id": "demo-006", "why": "the memo says so"},
            {"rule_id": "nope-999", "why": "x"},
            {"rule_id": "Not An Id!", "why": "x"},
        ],
        "criteria": [],
    }
    args.update(kw)
    return args


class Script:
    """Shape and the judge, scripted. The judge labels every item of its `<items>` block
    `label` (with a long quote) and maps its first question to `i2`. `fail`: roles whose
    reply is invalid; `fail_bare`: Shape's reply is invalid in the `bare` arm. `before`:
    called before each judge reply (a test's clock)."""

    def __init__(
        self,
        *,
        label: str = "correct",
        fail: tuple[str, ...] = (),
        fail_bare: bool = False,
        shape: dict[str, Any] | None = None,
        before: Callable[[], None] | None = None,
    ) -> None:
        self.label = label
        self.fail = fail
        self.fail_bare = fail_bare
        self.before = before
        self.shape_reply = shape or shape_args()
        self.models = ScriptedModels({"shape": self._shape})
        self.judge = ScriptedModels({"judge": self._judge})

    def _shape(self) -> AIMessage:
        bare = "<rules>\n(none)\n</rules>" in human_text(self.models.calls[-1])
        if "shape" in self.fail or (self.fail_bare and bare):
            return structured(ShapeReply, {"title": 3})
        return structured(ShapeReply, self.shape_reply)

    def _judge(self) -> AIMessage:
        if self.before is not None:
            self.before()
        if "judge" in self.fail:
            return structured(JudgeReply, {"items": "nope"})
        text = human_text(self.judge.calls[-1])
        items = blocks(text)["items"].splitlines()
        ids = [line.split(" | ")[0] for line in items]
        return structured(
            JudgeReply,
            {
                "items": [{"id": i, "label": self.label, "quote": QUOTE} for i in ids],
                "questions": [{"n": 1, "item": "i2"}],
            },
        )


# --- a ChatOpenAI against a mock transport, for the json_schema path ---


def judge_json() -> dict[str, Any]:
    return {"items": [{"id": "i1", "label": "correct", "quote": "q"}], "questions": []}


def openai_handler(bodies: list[dict[str, Any]]) -> httpx.MockTransport:
    """Answers a JSON-schema request with the reply as content, a tool request with a
    tool call; records each request body."""

    def handle(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content or b"{}")
        bodies.append(body)
        message: dict[str, Any]
        if body.get("tools"):
            name = body["tools"][0]["function"]["name"]
            call = {"id": "c1", "type": "function",
                    "function": {"name": name, "arguments": json.dumps(judge_json())}}  # fmt: skip
            message = {"role": "assistant", "content": None, "tool_calls": [call]}
        else:
            message = {"role": "assistant", "content": json.dumps(judge_json())}
        return httpx.Response(
            200,
            json={
                "id": "x", "object": "chat.completion", "created": 0, "model": body["model"],
                "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5},
            },
        )  # fmt: skip

    return httpx.MockTransport(handle)
