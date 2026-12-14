"""Criteria a build is checked against (ADR-009 sections 1-2; hard rule 11).

A criterion is data in a small fixed language that `webcheck.py` interprets with
Playwright. No criterion holds JavaScript, a command line or a URL (hard rules 3 and 6):
selectors are plain CSS, and the checker always sends them as `css=<selector>`.

A model proposes criteria (`CriterionProposal`, no `id`); code validates them, drops the
invalid ones with a reason and sets the ids (`c01`...). A person approves them with the
spec. Criteria fixed when a run is created (evaluation C's cases) go through
`validate_fixed`, which refuses rather than drops.
"""

import re
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, ValidationError

PROPOSALS_MAX = 12
"""Shape may propose at most this many; the rest are dropped with a reason."""
LOOKED_AT_MAX = 24
"""Proposals past this many are not read at all, only counted (one dropped line)."""
FIXED_MAX = 20
"""Criteria fixed at run creation: at most `c01`..`c20`."""
SAYS_MAX = 120
SELECTOR_MAX = 200
VALUE_MAX = 200
STEPS_MAX = 8
EXPECT_MAX = 4
COUNT_MAX = 100
DETAIL_MAX = 60
"""A criterion result's `detail`: index and kind of the failing part, never page text."""
ITEM_PREFIX = "criterion:"
"""A criterion's result item is named `criterion:<id>` among the checks' items."""

KEYS = ("Enter", "Tab", "Escape", "ArrowUp", "ArrowDown")

_ENGINE_PREFIX = re.compile(r"^\s*[A-Za-z_][A-Za-z0-9_-]*\s*=")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def _selector(value: str) -> str:
    """Plain CSS only. Reasons name the rule, never the value."""
    if not value.strip():
        raise ValueError("empty selector")
    if _CONTROL.search(value):
        raise ValueError("control character in selector")
    if ">>" in value:
        raise ValueError("selector chains (>>) are not allowed")
    if "javascript:" in value.lower():
        raise ValueError("javascript: is not allowed")
    if _ENGINE_PREFIX.match(value):
        raise ValueError("selector engine prefixes are not allowed")
    if value.lstrip().startswith(("/", "..", "(")):
        raise ValueError("XPath is not allowed")
    return value


Selector = Annotated[str, Field(min_length=1, max_length=SELECTOR_MAX), AfterValidator(_selector)]
Value = Annotated[str, Field(max_length=VALUE_MAX)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Fill(_Strict):
    fill: Selector
    value: Value


class Click(_Strict):
    click: Selector


class Press(_Strict):
    press: Selector
    key: Literal["Enter", "Tab", "Escape", "ArrowUp", "ArrowDown"]


class Reload(_Strict):
    reload: Literal[True]


class Visible(_Strict):
    visible: Selector


class Absent(_Strict):
    absent: Selector


class Text(_Strict):
    text: Selector
    contains: Annotated[str, Field(min_length=1, max_length=VALUE_MAX)]


class Count(_Strict):
    count: Selector
    equals: Annotated[int, Field(ge=0, le=COUNT_MAX, strict=True)]


Action = Fill | Click | Press | Reload
Expectation = Visible | Absent | Text | Count


class CriterionProposal(_Strict):
    """What a model may send. No `id`: extra fields are refused, so a model cannot even
    send one."""

    says: Annotated[str, Field(min_length=1, max_length=SAYS_MAX)]
    steps: list[Action] = Field(default_factory=list, max_length=STEPS_MAX)
    expect: list[Expectation] = Field(min_length=1, max_length=EXPECT_MAX)


class Criterion(CriterionProposal):
    """A validated criterion with the id code gave it."""

    id: Annotated[str, Field(pattern=r"^c\d\d$")]


def _reason(exc: ValidationError) -> str:
    """The first error's location and kind: field names only, never the value."""
    err = exc.errors()[0]
    loc = ".".join(str(p) for p in err.get("loc", ())) or "criterion"
    return f"{loc}: {err.get('type', 'invalid')}"[:120]


def _says_of(raw: Any) -> str:
    says = raw.get("says") if isinstance(raw, dict) else None
    return says[:SAYS_MAX] if isinstance(says, str) else ""


def criterion_id(n: int) -> str:
    """The id of the n-th accepted criterion, from 1: `c01`."""
    return f"c{n:02d}"


# --- phone apps (ADR-019 section 3) ---

WEB = "web-small"
PHONE = "flutter-android"
TARGETS: tuple[str, ...] = (WEB, PHONE)
KEY = re.compile(r"^[a-z][a-z0-9-]{0,39}\Z")
"""A widget key of a phone criterion (`ValueKey<String>`): only `a-z`, `0-9` and `-`, so
the generator can write it as a plain single-quoted Dart literal."""
EMPTY_APP = "passes on an empty app"
_STEP_FIELDS = ("fill", "click", "press", "reload")
_EXPECT_FIELDS = ("visible", "absent", "text", "count")


def _field_of(part: BaseModel, names: tuple[str, ...]) -> str:
    return next(n for n in names if n in type(part).model_fields)


def phone_problem(c: CriterionProposal) -> str | None:
    """Why a valid criterion does not fit a phone app, naming the field, never the value;
    None when it fits. Keys only; a `count` takes a key prefix ending in `-`; no `press`
    and no `reload` (a widget test has neither); and it must not pass on an empty app: a
    step, or a `visible`, `text` or `count` above 0 (ADR-019 section 3)."""
    for i, step in enumerate(c.steps):
        name = _field_of(step, _STEP_FIELDS)
        if name in ("press", "reload"):
            return f"steps.{i}.{name}: not for a phone app"
        if not KEY.match(str(getattr(step, name))):
            return f"steps.{i}.{name}: not a widget key"
    for i, exp in enumerate(c.expect):
        name = _field_of(exp, _EXPECT_FIELDS)
        value = str(getattr(exp, name))
        if not KEY.match(value):
            return f"expect.{i}.{name}: not a widget key"
        if name == "count" and not value.endswith("-"):
            return f"expect.{i}.count: not a key prefix ending in -"
    if not c.steps and all(
        isinstance(e, Absent) or (isinstance(e, Count) and e.equals == 0) for e in c.expect
    ):
        return f"criterion: {EMPTY_APP}"
    return None


def _proposal(raw: Any, target: str) -> CriterionProposal:
    """`raw` as a proposal for `target`; ValueError with a reason that names fields only."""
    try:
        proposal = CriterionProposal.model_validate(raw)
    except ValidationError as exc:
        raise ValueError(_reason(exc)) from None
    if target == PHONE and (problem := phone_problem(proposal)) is not None:
        raise ValueError(problem)
    return proposal


def validate(
    proposals: list[Any], target: str = WEB
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """A model's proposals: (accepted criteria with ids, dropped `{says, reason}`).

    Invalid ones are dropped with a one-line reason; past `PROPOSALS_MAX` the rest are
    dropped as too many. Ids are `c01`... in order of the accepted ones, set here. For
    `flutter-android` the phone rules apply too (`phone_problem`)."""
    accepted: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    if len(proposals) > LOOKED_AT_MAX:
        dropped.append({"says": "", "reason": f"{len(proposals) - LOOKED_AT_MAX} more not read"})
        proposals = proposals[:LOOKED_AT_MAX]
    for raw in proposals:
        if len(accepted) >= PROPOSALS_MAX:
            dropped.append({"says": _says_of(raw), "reason": "too many criteria"})
            continue
        if not isinstance(raw, dict):
            dropped.append({"says": "", "reason": "criterion: not an object"})
            continue
        try:
            proposal = _proposal(raw, target)
        except ValueError as exc:
            dropped.append({"says": _says_of(raw), "reason": str(exc)})
            continue
        accepted.append(
            Criterion(id=criterion_id(len(accepted) + 1), **proposal.model_dump()).model_dump()
        )
    return accepted, dropped


def validate_fixed(items: list[Any], target: str = WEB) -> list[dict[str, Any]]:
    """Criteria fixed at run creation (evaluation C, CLI `--criteria-file`). Any invalid
    one is a ValueError naming its index and field, never a value. Ids set here. For
    `flutter-android` the phone rules apply too, and refuse rather than drop."""
    if not isinstance(items, list) or not items:
        raise ValueError("criteria: a non-empty list is required")
    if len(items) > FIXED_MAX:
        raise ValueError(f"criteria: at most {FIXED_MAX}")
    out: list[dict[str, Any]] = []
    for i, raw in enumerate(items):
        try:
            proposal = _proposal(raw, target)
        except ValueError as exc:
            raise ValueError(f"criteria[{i}] {exc}") from None
        out.append(Criterion(id=criterion_id(i + 1), **proposal.model_dump()).model_dump())
    return out


def parse(criteria: list[dict[str, Any]]) -> list[Criterion]:
    """Stored criteria back into types (the checker's input). Raises on anything invalid."""
    return [Criterion.model_validate(c) for c in criteria]


def _describe_phone(criterion: dict[str, Any]) -> tuple[list[str], list[str]]:
    """A phone criterion's steps and expectations in plain words, keys as they are."""
    steps: list[str] = []
    for s in criterion.get("steps") or []:
        if "fill" in s:
            steps.append(f'enter "{s.get("value", "")}" in {s["fill"]}')
        elif "click" in s:
            steps.append(f"tap {s['click']}")
    expect: list[str] = []
    for e in criterion.get("expect") or []:
        if "visible" in e:
            expect.append(f"{e['visible']} is on screen")
        elif "absent" in e:
            expect.append(f"{e['absent']} is not on screen")
        elif "text" in e:
            expect.append(f'{e["text"]} shows "{e.get("contains", "")}"')
        elif "count" in e:
            expect.append(f"exactly {e.get('equals', '')} widgets with keys starting {e['count']}")
    return steps, expect


def describe(criterion: dict[str, Any], target: str = WEB) -> str:
    """One criterion as plain text for the builder (ADR-009 section 3, review finding 1):
    id, says, then the steps and expectations with their selectors, as the desktop shows
    them; for `flutter-android` with widget keys in plain words ("tap add-set"). Data: the
    caller puts it in an escaped block."""
    if target == PHONE:
        steps, expect = _describe_phone(criterion)
        line = f"- {criterion.get('id', '')}: {criterion.get('says', '')}"
        if steps:
            line += "\n  do: " + "; ".join(steps)
        return line + "\n  then: " + "; ".join(expect)
    steps: list[str] = []
    for s in criterion.get("steps") or []:
        if "fill" in s:
            steps.append(f'fill {s["fill"]} with "{s.get("value", "")}"')
        elif "click" in s:
            steps.append(f"click {s['click']}")
        elif "press" in s:
            steps.append(f"press {s.get('key', '')} in {s['press']}")
        elif "reload" in s:
            steps.append("reload the page")
    expect: list[str] = []
    for e in criterion.get("expect") or []:
        if "visible" in e:
            expect.append(f"{e['visible']} is visible")
        elif "absent" in e:
            expect.append(f"{e['absent']} is absent")
        elif "text" in e:
            expect.append(f'{e["text"]} contains "{e.get("contains", "")}"')
        elif "count" in e:
            expect.append(f"{e['count']}: exactly {e.get('equals', '')}")
    line = f"- {criterion.get('id', '')}: {criterion.get('says', '')}"
    if steps:
        line += "\n  do: " + "; ".join(steps)
    return line + "\n  then: " + "; ".join(expect)


def playwright_selector(selector: str) -> str:
    """What the checker hands Playwright: always the CSS engine, so nothing is XPath."""
    return "css=" + _selector(selector)


def item_name(criterion_id: str) -> str:
    return ITEM_PREFIX + criterion_id


def results(items: list[dict[str, Any]]) -> dict[str, bool]:
    """Criterion id -> passed, from a checker result's items."""
    return {
        str(i["name"])[len(ITEM_PREFIX) :]: bool(i.get("passed"))
        for i in items
        if str(i.get("name", "")).startswith(ITEM_PREFIX)
    }


def progress(items: list[dict[str, Any]]) -> tuple[int, int]:
    """(passed, total) over every item of a checker result: the fixed checks and the
    criteria (ADR-009 section 1: the total is never 0 when any check ran)."""
    return sum(1 for i in items if i.get("passed")), len(items)
