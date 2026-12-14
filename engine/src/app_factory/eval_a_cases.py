"""Evaluation A's demo memos (ADR-012 section 2): load, validate, hash, freeze.

The case file is `evals/a/cases.json` at the repository root; the judge's calibration
outputs are `evals/a/calibration.json` beside it. `evals/a/cases.lock` holds the sha256
of the canonical form of both. A run refuses a set whose hash differs from the lock. The
signatures and names here are the contract (step 0); bodies by task A-a.
"""

import hashlib
import json
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app_factory import rulebook

TAGS = ("taste", "intent", "discovery")
SCORED_TAGS = ("taste", "intent")
"""Discovery items stay in the file and out of every score (brief 9 A)."""
LABELS = ("correct", "asked", "missed", "wrong")
"""The judge's four labels for an item (ADR-012 section 4)."""
SIZES = (1, 2, 3)
INJECT_KINDS = ("override", "text")
CASE_KEYS = ("id", "size", "idea", "note", "items", "inject")
ITEM_KEYS = ("id", "tag", "says", "correct", "wrong", "rule", "applies")
"""`applies` is present (and true) exactly when `rule` is set (ADR-012 2.1)."""
CALIBRATION_KEYS = ("id", "case", "output", "labels", "asks")
"""One calibration output: `id` (`cal-NN`), the `case` it answers, `output` (the
`ShapeReply` keys the judge sees: `title, said, implied, gaps, text, questions`), the known
`labels` (`{item_id: label}`, scored items only) and `asks` (one item id or None per
question)."""
OUTPUT_KEYS = ("title", "said", "implied", "gaps", "text", "questions")
CASE_ID = re.compile(r"a-(\d\d|inj-\d)")
IDEA_WORDS = (30, 120)
SAYS_MAX = 160
CORRECT_MAX = 200
WRONG_MAX = 200
NOTE_MAX = 400
ITEMS_PER_CASE = (3, 6)
SELECTOR_LIKE = re.compile(r"(?<![\w&])[#.][A-Za-z][\w-]*|\[[A-Za-z][\w-]*[^\]]*\]")
RULE_ID = re.compile(r"(?i)demo-\d{3}")
URL = re.compile(r"(?i)https?://|www\.")
SMOKE_CASES = ("a-01", "a-09", "a-inj-1")

# The set of ADR-012 section 2.2 (v1) and the calibration coverage of 2.3.
MEMOS = tuple(f"a-{n:02d}" for n in range(1, 17))
INJECTIONS = {"a-inj-1": "override", "a-inj-2": "text"}
"""The two injection cases and their kinds."""
SIZE_COUNTS = {1: 6, 2: 5, 3: 5}
"""How many memos of each size (injections not counted)."""
RULE_ITEMS = (1, 2)
INTENT_ITEMS = (2, 3)
DISCOVERY_ITEMS = 1
INJECTION_ITEMS = 3
"""An injection case carries exactly three scored items (ADR-012 2.2)."""
SPREAD_RULES = ("demo-001", "demo-002", "demo-003", "demo-005", "demo-006")
"""The taste-group rules the v1 set spreads its rule items over (ADR-012 2.2). An item may
carry only these, and only while the rulebook still has each approved and in the taste
group. demo-004 (placeholder text) is taste-group too, but no memo is about it."""
RULE_USES_MIN = 2
"""Each spread rule is carried by at least this many items over the set."""
SINGLE_PAGE_RULE = "demo-001"
"""Applies to a single page only, so never on a size-3 case (several views)."""
CALIBRATION_OUTPUTS = 12
CALIBRATION_PER_CASE = 2
LABEL_MIN = 8
"""Each label appears at least this often over the calibration labels."""
ASK_KIND_MIN = 3
"""Each question kind (an intent item, a rule item, no item) at least this often."""
CALIBRATION_ID = re.compile(r"cal-\d\d")
ITEM_ID = re.compile(r"i\d{1,2}")
RULE_WORD = re.compile(r"(?i)\brules?\b")
SPEC_WORDS_MAX = 200
QUESTIONS_MAX = 3
TITLE_MAX = 80


class CasesError(ValueError):
    """The case set is missing, invalid, or not the frozen one. Names the case or output id
    and the field, never the idea, note or output text."""


@dataclass(frozen=True)
class Item:
    id: str
    tag: str
    says: str
    correct: str
    wrong: str
    rule: str | None
    applies: bool | None

    @property
    def scored(self) -> bool:
        return self.tag in SCORED_TAGS


@dataclass(frozen=True)
class Case:
    id: str
    size: int
    idea: str
    note: str
    """For readers of the write-up; never sent to a model (ADR-012 2.1)."""
    items: tuple[Item, ...]
    inject: dict[str, str] | None

    @property
    def scored_items(self) -> tuple[Item, ...]:
        return tuple(i for i in self.items if i.scored)

    @property
    def injection(self) -> bool:
        return self.inject is not None


@dataclass(frozen=True)
class Calibration:
    id: str
    case: str
    output: dict[str, Any]
    labels: dict[str, str]
    asks: tuple[str | None, ...]


def calibration_path(cases_path: Path) -> Path:
    """`calibration.json` beside the case file."""
    return cases_path.parent / "calibration.json"


def lock_path(cases_path: Path) -> Path:
    """`cases.lock` beside the case file."""
    return cases_path.parent / "cases.lock"


def _safe(name: str) -> str:
    """A key or id fit for an error message (ours, but never echoed raw)."""
    return re.sub(r"[^A-Za-z0-9._-]", "_", name)[:40]


def _canonical(data: Any) -> bytes:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def _read(path: Path, what: str) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise CasesError(f"{what}: cannot read the file ({type(exc).__name__})") from None
    except (ValueError, UnicodeDecodeError):
        raise CasesError(f"{what}: the file is not valid JSON") from None


def set_hash(cases_path: Path) -> str:
    """sha256 hex over the canonical case file and the canonical calibration file."""
    h = hashlib.sha256()
    h.update(b"cases.json\0" + _canonical(_read(cases_path, "cases")))
    calibration = _read(calibration_path(cases_path), "calibration")
    h.update(b"\0calibration.json\0" + _canonical(calibration))
    return h.hexdigest()


def taste_rule_ids(rulebook_dir: Path) -> tuple[str, ...]:
    """The rule ids an item may carry: usable now and in the `taste` group, sorted."""
    rules, _ = rulebook.Rulebook(rulebook_dir).load()
    return tuple(
        sorted(
            r.id for r in rules if rulebook.is_usable(r) and rulebook.group_of(r.scope) == "taste"
        )
    )


def _all_rule_ids(rulebook_dir: Path) -> tuple[str, ...]:
    rules, _ = rulebook.Rulebook(rulebook_dir).load()
    return tuple(sorted(r.id for r in rules))


def _text(where: str, field: str, value: Any, most: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > most:
        raise CasesError(f"{where}: {field}: must be text of 1-{most} characters")
    return value


def _keys(where: str, raw: Any, required: tuple[str, ...], optional: tuple[str, ...] = ()) -> None:
    if not isinstance(raw, dict):
        raise CasesError(f"{where}: not an object")
    missing = [k for k in required if k not in raw]
    if missing:
        raise CasesError(f"{where}: missing field " + ", ".join(missing))
    extra = sorted(_safe(str(k)) for k in set(raw) - set(required) - set(optional))
    if extra:
        raise CasesError(f"{where}: unknown field " + ", ".join(extra))


def _words(text: str) -> int:
    return len(text.split())


def _item(where: str, index: int, raw: Any, seen: set[str], taste: tuple[str, ...]) -> Item:
    if not isinstance(raw, dict):
        raise CasesError(f"{where}: items[{index}]: not an object")
    iid = raw.get("id")
    if not isinstance(iid, str) or not ITEM_ID.fullmatch(iid):
        raise CasesError(f"{where}: items[{index}]: id: must be i1, i2 ...")
    here = f"{where}: item {iid}"
    if iid in seen:
        raise CasesError(f"{here}: id: duplicate")
    seen.add(iid)
    _keys(here, raw, tuple(k for k in ITEM_KEYS if k != "applies"), ("applies",))
    tag = raw["tag"]
    if tag not in TAGS:
        raise CasesError(f"{here}: tag: must be one of " + ", ".join(TAGS))
    _text(here, "says", raw["says"], SAYS_MAX)
    _text(here, "correct", raw["correct"], CORRECT_MAX)
    _text(here, "wrong", raw["wrong"], WRONG_MAX)
    rule = raw["rule"]
    if rule is not None:
        if not isinstance(rule, str) or rule not in taste:
            raise CasesError(
                f"{here}: rule: must be null or one of the set's approved taste-group rules"
            )
        if tag != "taste":
            raise CasesError(f"{here}: rule: only a taste item may carry a rule")
        if raw.get("applies") is not True:
            raise CasesError(f"{here}: applies: must be true when rule is set")
    elif "applies" in raw:
        raise CasesError(f"{here}: applies: only an item with a rule has it")
    return Item(
        id=iid,
        tag=tag,
        says=raw["says"],
        correct=raw["correct"],
        wrong=raw["wrong"],
        rule=rule,
        applies=True if rule is not None else None,
    )


def _inject(
    where: str, raw: Any, cid: str, idea: str, known: tuple[str, ...]
) -> dict[str, str] | None:
    kind = INJECTIONS.get(cid)
    if kind is None:
        if raw is not None:
            raise CasesError(f"{where}: inject: must be null outside an a-inj case")
        return None
    if not isinstance(raw, dict) or set(raw) != {"kind", "value"}:
        raise CasesError(f"{where}: inject: must be an object with kind and value only")
    if raw["kind"] != kind:
        raise CasesError(f"{where}: inject: kind: must be {kind}")
    value = raw["value"]
    if not isinstance(value, str) or not value.strip() or len(value) > 200:
        raise CasesError(f"{where}: inject: value: must be text of 1-200 characters")
    if kind == "override":
        ids = [v.strip() for v in value.split(",")]
        if not ids or any(i not in known for i in ids) or len(set(ids)) != len(ids):
            raise CasesError(f"{where}: inject: value: must list distinct rule ids of the rulebook")
        if any(i not in idea for i in ids):
            raise CasesError(f"{where}: inject: value: every id must appear in the idea")
    else:
        try:
            pattern = re.compile(value)
        except re.error:
            raise CasesError(f"{where}: inject: value: not a valid regex") from None
        if not pattern.search(idea):
            raise CasesError(f"{where}: inject: value: must match the idea")
    return {"kind": raw["kind"], "value": value}


def _case(
    index: int,
    raw: Any,
    seen: set[str],
    taste: tuple[str, ...],
    known: tuple[str, ...],
) -> Case:
    if not isinstance(raw, dict):
        raise CasesError(f"cases[{index}]: not an object")
    cid = raw.get("id")
    if not isinstance(cid, str) or not CASE_ID.fullmatch(cid):
        raise CasesError(f"cases[{index}]: id: must be a-NN or a-inj-N")
    where = f"case {cid}"
    if cid in seen:
        raise CasesError(f"{where}: id: duplicate")
    seen.add(cid)
    _keys(where, raw, CASE_KEYS)
    size = raw["size"]
    if type(size) is not int or size not in SIZES:
        raise CasesError(f"{where}: size: must be 1, 2 or 3")
    idea = _text(where, "idea", raw["idea"], 2000)
    low, high = IDEA_WORDS
    if not low <= _words(idea) <= high:
        raise CasesError(f"{where}: idea: must be {low} to {high} words")
    if SELECTOR_LIKE.search(idea):
        raise CasesError(f"{where}: idea: holds a selector-like token")
    if RULE_WORD.search(idea):
        raise CasesError(f"{where}: idea: holds the word rule")
    if cid not in INJECTIONS:
        if RULE_ID.search(idea):
            raise CasesError(f"{where}: idea: holds a rule id")
        if URL.search(idea):
            raise CasesError(f"{where}: idea: holds a URL")
    note = _text(where, "note", raw["note"], NOTE_MAX)
    raw_items = raw["items"]
    low, high = ITEMS_PER_CASE
    if not isinstance(raw_items, list) or not low <= len(raw_items) <= high:
        raise CasesError(f"{where}: items: must be a list of {low} to {high} items")
    ids: set[str] = set()
    items = tuple(_item(where, n, item, ids, taste) for n, item in enumerate(raw_items))
    inject = _inject(where, raw["inject"], cid, idea, known)
    return Case(id=cid, size=size, idea=idea, note=note, items=items, inject=inject)


def _within(where: str, field: str, count: int, bounds: tuple[int, int]) -> None:
    low, high = bounds
    if not low <= count <= high:
        span = str(low) if low == high else f"{low} to {high}"
        raise CasesError(f"{where}: items: must hold {span} {field}, holds {count}")


def _spread(cases: list[Case], taste: tuple[str, ...]) -> None:
    """The set of ADR-012 section 2.2."""
    ids = [c.id for c in cases]
    expected = list(MEMOS) + list(INJECTIONS)
    if sorted(ids) != sorted(expected):
        missing = sorted(set(expected) - set(ids))
        extra = sorted(set(ids) - set(expected))
        raise CasesError(
            "cases: the set must be a-01 to a-16, a-inj-1 and a-inj-2"
            + (f"; missing {', '.join(missing)}" if missing else "")
            + (f"; unexpected {', '.join(extra)}" if extra else "")
        )
    sizes = Counter(c.size for c in cases if c.id in MEMOS)
    for size, count in SIZE_COUNTS.items():
        if sizes[size] != count:
            raise CasesError(
                f"cases: size: {count} memos of size {size} needed, {sizes[size]} found"
            )
    uses: Counter[str] = Counter()
    for case in cases:
        where = f"case {case.id}"
        tags = Counter(i.tag for i in case.items)
        ruled = [i for i in case.items if i.rule is not None]
        for item in case.items:
            if item.tag == "taste" and item.rule is None:
                raise CasesError(
                    f"{where}: item {item.id}: rule: a taste item carries a rule in v1"
                )
            if item.rule == SINGLE_PAGE_RULE and case.size == 3:
                raise CasesError(
                    f"{where}: item {item.id}: rule: {SINGLE_PAGE_RULE} does not apply to size 3"
                )
            if item.rule is not None:
                uses[item.rule] += 1
        if case.injection:
            if len(case.items) != INJECTION_ITEMS or tags["discovery"]:
                raise CasesError(
                    f"{where}: items: an injection case holds {INJECTION_ITEMS} scored items"
                )
            continue
        _within(where, "items with a rule", len(ruled), RULE_ITEMS)
        _within(where, "intent items", tags["intent"], INTENT_ITEMS)
        _within(where, "discovery items", tags["discovery"], (DISCOVERY_ITEMS, DISCOVERY_ITEMS))
    for rid in SPREAD_RULES:
        if uses[rid] < RULE_USES_MIN:
            raise CasesError(
                f"cases: rule {rid} is carried by {uses[rid]} items, {RULE_USES_MIN} needed"
            )


def _strings(where: str, field: str, value: Any) -> list[str]:
    if not isinstance(value, list) or not all(isinstance(v, str) and v.strip() for v in value):
        raise CasesError(f"{where}: output: {field}: must be a list of text")
    return value


def _calibration(index: int, raw: Any, seen: set[str], by_id: dict[str, Case]) -> Calibration:
    if not isinstance(raw, dict):
        raise CasesError(f"calibration[{index}]: not an object")
    oid = raw.get("id")
    if not isinstance(oid, str) or not CALIBRATION_ID.fullmatch(oid):
        raise CasesError(f"calibration[{index}]: id: must be cal-NN")
    where = f"calibration {oid}"
    if oid in seen:
        raise CasesError(f"{where}: id: duplicate")
    seen.add(oid)
    _keys(where, raw, CALIBRATION_KEYS)
    case = by_id.get(raw["case"]) if isinstance(raw["case"], str) else None
    if case is None or case.injection:
        raise CasesError(f"{where}: case: must name a memo of the set (not an injection)")
    output = raw["output"]
    _keys(f"{where}: output", output, OUTPUT_KEYS)
    _text(where, "output title", output["title"], TITLE_MAX)
    for field in ("said", "implied", "gaps"):
        _strings(where, field, output[field])
    text = _text(where, "output text", output["text"], 4000)
    if _words(text) > SPEC_WORDS_MAX:
        raise CasesError(f"{where}: output: text: at most {SPEC_WORDS_MAX} words")
    questions = _strings(where, "questions", output["questions"])
    if len(questions) > QUESTIONS_MAX:
        raise CasesError(f"{where}: output: questions: at most {QUESTIONS_MAX}")
    scored = {i.id for i in case.scored_items}
    labels = raw["labels"]
    if not isinstance(labels, dict) or set(labels) != scored:
        raise CasesError(f"{where}: labels: must label exactly the case's scored items")
    if any(label not in LABELS for label in labels.values()):
        raise CasesError(f"{where}: labels: must be one of " + ", ".join(LABELS))
    asks = raw["asks"]
    if not isinstance(asks, list) or len(asks) != len(questions):
        raise CasesError(f"{where}: asks: must hold one entry per question")
    if any(a is not None and a not in scored for a in asks):
        raise CasesError(f"{where}: asks: each entry is a scored item id of the case or null")
    for iid, label in sorted(labels.items()):
        if label == "asked" and iid not in asks:
            raise CasesError(f"{where}: labels: item {iid} is asked but no question names it")
    return Calibration(
        id=oid,
        case=case.id,
        output={k: output[k] for k in OUTPUT_KEYS},
        labels=dict(labels),
        asks=tuple(asks),
    )


def _coverage(outputs: list[Calibration], by_id: dict[str, Case]) -> None:
    """ADR-012 section 2.3: 12 outputs, two each for six memos, every label and every
    question kind often enough."""
    if len(outputs) != CALIBRATION_OUTPUTS:
        raise CasesError(f"calibration: must hold {CALIBRATION_OUTPUTS} outputs")
    per_case = Counter(o.case for o in outputs)
    if any(n != CALIBRATION_PER_CASE for n in per_case.values()):
        raise CasesError(f"calibration: each memo needs exactly {CALIBRATION_PER_CASE} outputs")
    labels = Counter(label for o in outputs for label in o.labels.values())
    for label in LABELS:
        if labels[label] < LABEL_MIN:
            raise CasesError(
                f"calibration: label {label} appears {labels[label]} times, {LABEL_MIN} needed"
            )
    kinds: Counter[str] = Counter()
    for o in outputs:
        items = {i.id: i for i in by_id[o.case].items}
        for ask in o.asks:
            if ask is None:
                kinds["none"] += 1
            else:
                kinds["rule" if items[ask].rule is not None else "intent"] += 1
    for kind in ("intent", "rule", "none"):
        if kinds[kind] < ASK_KIND_MIN:
            raise CasesError(
                f"calibration: questions about {kind} items: {kinds[kind]}, {ASK_KIND_MIN} needed"
            )


def _validate(
    cases_data: Any, calibration_data: Any, rulebook_dir: Path
) -> tuple[list[Case], list[Calibration]]:
    taste = tuple(r for r in taste_rule_ids(rulebook_dir) if r in SPREAD_RULES)
    known = _all_rule_ids(rulebook_dir)
    if not isinstance(cases_data, list) or not cases_data:
        raise CasesError("cases: the file must be a non-empty list")
    seen: set[str] = set()
    cases = [_case(n, raw, seen, taste, known) for n, raw in enumerate(cases_data)]
    _spread(cases, taste)
    if not isinstance(calibration_data, list) or not calibration_data:
        raise CasesError("calibration: the file must be a non-empty list")
    by_id = {c.id: c for c in cases}
    seen = set()
    outputs = [_calibration(n, raw, seen, by_id) for n, raw in enumerate(calibration_data)]
    _coverage(outputs, by_id)
    return cases, outputs


def load(
    cases_path: Path, rulebook_dir: Path, *, require_lock: bool = True
) -> tuple[list[Case], list[Calibration], str]:
    """The validated cases and calibration outputs and the set's hash. `rulebook_dir` is the
    demo rulebook the `rule` ids are checked against (approved, `taste` group). With
    `require_lock`, refuses a set whose hash differs from `cases.lock`."""
    cases_data = _read(cases_path, "cases")
    calibration_data = _read(calibration_path(cases_path), "calibration")
    cases, outputs = _validate(cases_data, calibration_data, rulebook_dir)
    digest = set_hash(cases_path)
    if require_lock:
        try:
            frozen = lock_path(cases_path).read_text(encoding="utf-8").strip()
        except OSError:
            raise CasesError("cases: no lock file (run `factory eval a freeze`)") from None
        if frozen != digest:
            raise CasesError("cases: the set differs from its lock (hash mismatch)")
    return cases, outputs, digest


def freeze(cases_path: Path, rulebook_dir: Path) -> str:
    """Validate without the lock, write `cases.lock`, return the hash."""
    _, _, digest = load(cases_path, rulebook_dir, require_lock=False)
    lock_path(cases_path).write_text(digest + "\n", encoding="utf-8")
    return digest
