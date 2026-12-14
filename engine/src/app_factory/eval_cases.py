"""Evaluation C's cases (ADR-010 section 2; version 2: ADR-016 section 2): load, validate,
hash, freeze.

The case file is `evals/c/cases.json` at the repository root; `evals/c/cases.lock` holds
the sha256 of its canonical JSON. A run refuses a file whose hash differs from the lock.
The signatures and names here are the contract (step 0); bodies by task E-a.

A `"version": 2` file (`evals/c2/cases.json`) may also use size 4 and two optional case
fields, `expect` (`complete`, the default, or `stop`: a guard case) and `note` (one line,
never shown to a model). A version 1 file with any of them is refused; any other version
is refused.

A version 2 file may name its build target at the top (ADR-019 section 17.1):
`"target": "flutter-android"` (`evals/cf/cases.json`); a file without it is `web-small`,
exactly as before. A phone file's criteria are checked by the phone rules
(`criteria.validate_fixed(..., target=...)`, including "cannot pass on an empty app"), and
each idea must read as a phone app (`nodes.target_of`), since the engine takes a run's
target from its idea. An unknown target, or one in a version 1 file, is refused.
"""

import hashlib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app_factory import criteria

SIZES = (1, 2, 3)
SIZES_V2 = (1, 2, 3, 4)
VERSIONS = (1, 2)
EXPECTS = ("complete", "stop")
NOTE_MAX = 300
CRITERIA_MIN = 2
CRITERIA_MAX = 8
IDEA_MAX = 1000
ID_PATTERN = re.compile(r"[a-z0-9-]{1,40}")
WEB = criteria.WEB
TARGETS = (criteria.WEB, criteria.PHONE)
"""A case file's build targets (ADR-019 section 17.1); `web-small` when not named."""
CASE_FIELDS = ("id", "size", "idea", "criteria")
V2_FIELDS = ("expect", "note")
"""Optional, version 2 only (ADR-016 section 2)."""


class CasesError(ValueError):
    """The case file is missing, invalid, or not the frozen one. Names the case id and the
    field, never idea or criterion text."""


@dataclass(frozen=True)
class Case:
    id: str
    size: int
    idea: str
    criteria: list[dict[str, Any]]
    """Validated by `criteria.validate_fixed`, ids `c01`..."""
    expect: str = "complete"
    """`complete` (a build case) or `stop` (a guard case: no page can pass its criteria
    together; ADR-016 section 3)."""
    note: str | None = None
    """What the case tests (and a guard case's proof); never shown to any model."""
    target: str = WEB
    """The file's build target (ADR-019 section 17.1): every case of a file has it."""

    @property
    def guard(self) -> bool:
        return self.expect == "stop"


def canonical_hash(obj: Any) -> str:
    """sha256 hex of `json.dumps(obj, sort_keys=True, separators=(",", ":"))`."""
    data = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def lock_path(cases_path: Path) -> Path:
    """`cases.lock` next to the case file."""
    return cases_path.with_suffix(".lock")


def _read(cases_path: Path) -> Any:
    try:
        return json.loads(cases_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise CasesError(f"cases: cannot read the file ({type(exc).__name__})") from None
    except (ValueError, UnicodeDecodeError):
        raise CasesError("cases: the file is not valid JSON") from None


def _case(
    index: int, raw: Any, seen: set[str], version: int = 1, target: str = criteria.WEB
) -> Case:
    """One case, validated. Errors name the case id (or index) and the field."""
    if not isinstance(raw, dict):
        raise CasesError(f"cases[{index}]: not an object")
    cid = raw.get("id")
    if not isinstance(cid, str) or not ID_PATTERN.fullmatch(cid):
        raise CasesError(f"cases[{index}]: id: must match [a-z0-9-]{{1,40}}")
    where = f"case {cid}"
    if cid in seen:
        raise CasesError(f"{where}: id: duplicate")
    seen.add(cid)
    missing = sorted(set(CASE_FIELDS) - set(raw))
    if missing:
        raise CasesError(f"{where}: missing field " + ", ".join(missing))
    allowed = set(CASE_FIELDS) | (set(V2_FIELDS) if version >= 2 else set())
    extra = sorted(str(k) for k in set(raw) - allowed)
    if extra:
        raise CasesError(f"{where}: unknown field " + ", ".join(extra))
    size = raw["size"]
    sizes = SIZES_V2 if version >= 2 else SIZES
    if type(size) is not int or size not in sizes:
        raise CasesError(
            f"{where}: size: must be " + ", ".join(map(str, sizes[:-1])) + f" or {sizes[-1]}"
        )
    expect = raw.get("expect", "complete")
    if expect not in EXPECTS:
        raise CasesError(f"{where}: expect: must be complete or stop")
    note = raw.get("note")
    if note is not None and (
        not isinstance(note, str) or not 1 <= len(note) <= NOTE_MAX or "\n" in note
    ):
        raise CasesError(f"{where}: note: must be one line of 1-{NOTE_MAX} characters")
    idea = raw["idea"]
    if not isinstance(idea, str) or not 1 <= len(idea) <= IDEA_MAX:
        raise CasesError(f"{where}: idea: must be text of 1-{IDEA_MAX} characters")
    if target == criteria.PHONE and _target_of(idea) != target:
        raise CasesError(f"{where}: idea: must name a phone app (Flutter, Android or phone app)")
    items = raw["criteria"]
    if not isinstance(items, list) or not CRITERIA_MIN <= len(items) <= CRITERIA_MAX:
        raise CasesError(f"{where}: criteria: a list of {CRITERIA_MIN}-{CRITERIA_MAX} is required")
    try:
        fixed = criteria.validate_fixed(items, target=target)
    except ValueError as exc:  # names index and field, never a value
        raise CasesError(f"{where}: {exc}") from None
    return Case(
        id=cid, size=size, idea=idea, criteria=fixed, expect=expect, note=note, target=target
    )


def _target_of(idea: str) -> str:
    """The target the engine reads from an idea (`nodes.target_of`)."""
    from app_factory import nodes  # heavy; only phone files need it

    return nodes.target_of(idea)


def _target(data: dict[str, Any], version: int) -> str:
    if "target" not in data:
        return criteria.WEB
    target = data["target"]
    if version < 2:
        raise CasesError("cases: target: needs version 2")
    if not isinstance(target, str) or target not in TARGETS:
        raise CasesError("cases: target: must be " + " or ".join(TARGETS))
    return target


def file_target(cases: list[Case]) -> str:
    """The build target of a loaded file (its first case's; all share it)."""
    return cases[0].target if cases else criteria.WEB


def _validate(data: Any) -> tuple[list[Case], int]:
    if not isinstance(data, dict):
        raise CasesError("cases: the file must be an object")
    version = data.get("version")
    if type(version) is not int:
        raise CasesError("cases: version: an integer is required")
    if version not in VERSIONS:
        raise CasesError("cases: version: must be 1 or 2")
    target = _target(data, version)
    raw_cases = data.get("cases")
    if not isinstance(raw_cases, list) or not raw_cases:
        raise CasesError("cases: cases: a non-empty list is required")
    seen: set[str] = set()
    return [_case(i, raw, seen, version, target) for i, raw in enumerate(raw_cases)], version


def load(cases_path: Path, *, require_lock: bool = True) -> tuple[list[Case], str, int]:
    """(cases in file order, hash, version). Refuses (CasesError) a file that does not
    parse, a case with a bad id (unique, `[a-z0-9-]{1,40}`), size, idea (1-1000 chars) or
    criteria (validate_fixed, 2-8), and, with `require_lock`, a missing lock or a hash that
    differs from it."""
    data = _read(cases_path)
    cases, version = _validate(data)
    digest = canonical_hash(data)
    if require_lock:
        lock = lock_path(cases_path)
        try:
            frozen = lock.read_text(encoding="utf-8").strip()
        except OSError:
            raise CasesError("cases: no lock file (run `factory eval c freeze`)") from None
        if frozen != digest:
            raise CasesError("cases: the file differs from its lock (hash mismatch)")
    return cases, digest, version


def freeze(cases_path: Path) -> str:
    """Validate the file (as `load` without the lock), write its hash to the lock, return
    it."""
    _, digest, _ = load(cases_path, require_lock=False)
    lock_path(cases_path).write_text(digest + "\n", encoding="utf-8")
    return digest
