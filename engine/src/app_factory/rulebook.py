"""The rulebook (ADR-003): one Markdown file per rule, YAML front matter, the status in the
file is the authority.

Hard rule 8's guards live here and are called through this module (`rulebook.is_usable`,
never imported by name), so a switch-off plugin can patch them:

- `is_usable(rule)`: a rule is used only when its status is `approved`.
- `keep_cited(findings, rules)`: a finding is kept only if it cites a usable rule the
  reviewer was shown; it is rebuilt from the rule.
- `proposed_from(draft, ...)`: a learned rule is built from a whitelist of the model's
  draft; its id, status and source are set by code.

Writes are atomic (`.<id>.tmp`, then `os.replace`) under one exclusive `fcntl.flock` on
`<rulebook_dir>/.lock`. Every status the engine writes is appended to the record's
`rule_status` table. Front matter is read with `yaml.safe_load` and written with
`yaml.safe_dump` only.
"""

import datetime as dt
import fcntl
import os
import re
import threading
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from app_factory import plugs
from app_factory.criteria import TARGETS
from app_factory.errors import (
    CapReachedError,
    EngineError,
    InvalidRuleError,
    RuleNotFoundError,
    RuleStateError,
    WorkspaceEscapeError,
)
from app_factory.record import Record

TASTE_SCOPES = ("layout", "wording", "flows", "defaults", "visual-style", "components")
HOUSE_SCOPES = ("stack", "known-bugs")
SCOPES = (*TASTE_SCOPES, *HOUSE_SCOPES)
Scope = Literal[
    "layout", "wording", "flows", "defaults", "visual-style", "components", "stack", "known-bugs"
]
CheckableFrom = Literal["diff", "screenshot", "both", "neither"]
Status = Literal["proposed", "approved", "retired"]
REVIEWABLE = ("diff", "both")
"""`checkable_from` values the reviewer is shown (ADR-003 section 13 item 10)."""

ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
RESERVED_NAMES = frozenset({"CLAUDE.md", "AGENTS.md", "README.md"})
"""Never rule files (hard rule 6)."""
CHECK_MAX = 200
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
LOCK_NAME = ".lock"
DEMO_PACKAGE = "rulebook_demo"
WHAT_MAX = 300
WHAT_PATH_MAX = 80
TEXT_SUFFIXES = frozenset({".html", ".htm", ".css", ".js", ".ts", ".json", ".md", ".txt"})
SCAN_FILES = 200
SCAN_FILE_BYTES = 256 * 1024
SCAN_RULE_BYTES = 2 * 1024 * 1024
_UNSAFE_PATH = re.compile(r"[^A-Za-z0-9._/-]")
_LEARNED = re.compile(r"learned-(\d+)")
PROPOSE_REASON = "proposed from a correction"
_HAND = re.compile(r"hand-(\d+)")
HAND_REASON = "written by hand"
"""The `propose` row's reason for a rule a person wrote (M37 B3)."""
DECISIONS: dict[str, tuple[str, str]] = {
    "approve": ("proposed", "approved"),
    "edit": ("proposed", "approved"),
    "reject": ("proposed", "retired"),
    "retire": ("approved", "retired"),
}
"""decision -> (the status it is allowed from, the status it sets)."""
EDITABLE = frozenset(
    {
        "principle",
        "applies_when",
        "scope",
        "checkable_from",
        "check",
        "counter_example",
        "priority_note",
        "example",
    }
)


def group_of(scope: str | None) -> Literal["taste", "house"] | None:
    if scope in TASTE_SCOPES:
        return "taste"
    if scope in HOUSE_SCOPES:
        return "house"
    return None


def _single_line(value: str | None) -> str | None:
    if value is not None and _CONTROL.search(value):
        raise ValueError("one line, no control characters")
    return value


class RuleSource(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    from_: str = Field(alias="from")
    date: dt.date
    kind: Literal["recorded", "inferred"]
    run_id: str | None = None

    @field_validator("from_")
    @classmethod
    def _from(cls, value: str) -> str:
        if value in ("demo", "hand") or (value.startswith("run ") and len(value) > 4):
            return _single_line(value) or value
        raise ValueError("demo, hand or run <id>")


class Rule(BaseModel):
    """One rule file's front matter (ADR-003 section 2)."""

    model_config = ConfigDict(extra="forbid")

    id: str
    principle: str
    reason: str
    example: dict[str, str] | str | None = None
    counter_example: str | None = None
    applies_when: str | None = None
    targets: list[str] | None = None
    scope: Scope | None = None
    checkable_from: CheckableFrom = "diff"
    check: str | None = None
    priority_note: str | None = None
    status: Status
    source: RuleSource

    @field_validator("id")
    @classmethod
    def _id(cls, value: str) -> str:
        if not ID_PATTERN.fullmatch(value):
            raise ValueError("lower-case letters, digits and dashes")
        return value

    @field_validator("principle", "reason")
    @classmethod
    def _not_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be empty")
        return value

    @field_validator("id", "principle", "applies_when", "check", "priority_note", "counter_example")
    @classmethod
    def _one_line(cls, value: str | None) -> str | None:
        return _single_line(value)

    @field_validator("targets")
    @classmethod
    def _targets(cls, value: list[str] | None) -> list[str] | None:
        """ADR-030: absent or null means every target; else a non-empty list of known
        targets."""
        if value is None:
            return None
        if not value or any(t not in TARGETS for t in value):
            raise ValueError("a non-empty list of build targets")
        return value

    @field_validator("check")
    @classmethod
    def _check_compiles(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if len(value) > CHECK_MAX:
            raise ValueError("too long")
        try:
            re.compile(value)
        except re.error:
            raise ValueError("not a valid pattern") from None
        return value

    @model_validator(mode="after")
    def _scope_unless_proposed(self) -> "Rule":
        if self.scope is None and self.status != "proposed":
            raise ValueError("scope: required")
        return self

    @property
    def group(self) -> Literal["taste", "house"] | None:
        return group_of(self.scope)


@dataclass(frozen=True)
class Problem:
    """A rule file that is not used: the file's name and the fields at fault, never a value."""

    file: str
    fields: tuple[str, ...]

    def __str__(self) -> str:
        return f"{self.file}: {', '.join(self.fields)}"


def fields_of(exc: ValidationError) -> list[str]:
    """Field names from a validation error, never the input. A model validator's message
    names its field before a colon (`scope: required`)."""
    fields: list[str] = []
    for err in exc.errors():
        loc = [str(p) for p in err["loc"]]
        if loc:
            fields.append(loc[0])
        else:
            msg = str(err.get("msg", "")).removeprefix("Value error, ")
            fields.append(msg.split(":", 1)[0].strip() if ":" in msg else "rule")
    return sorted(set(fields))


def rule_json(rule: Rule) -> dict[str, Any]:
    """The rule as JSON for the API, events and state: every field, `source.from`, the date
    as `YYYY-MM-DD`, plus `group`."""
    return {**rule.model_dump(mode="json", by_alias=True), "group": rule.group}


# --- the file format ---


def parse(text: str) -> tuple[Any, str]:
    """Front matter (parsed with `yaml.safe_load`) and body. ValueError without front
    matter; `yaml.YAMLError` for bad YAML."""
    if not text.startswith("---\n"):
        raise ValueError("no front matter")
    end = text.find("\n---\n", 3)
    if end == -1:
        if text.endswith("\n---"):
            end = len(text) - 4
        else:
            raise ValueError("front matter not closed")
    front = text[4 : end + 1]
    body = text[end + 5 :]
    return yaml.safe_load(front), body


def render(rule: Rule, body: str = "") -> str:
    """The file text: front matter written with `yaml.safe_dump`, then the body."""
    data = rule.model_dump(mode="python", by_alias=True)
    if data.get("targets") is None:
        data.pop("targets", None)  # ADR-030: a rule for every target is written as before
    front = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=1000)
    return f"---\n{front}---\n{body}"


def _load_file(path: Path) -> tuple[Rule | None, str, Problem | None]:
    name = path.name
    try:
        data, body = parse(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError, yaml.YAMLError):
        return None, "", Problem(name, ("front matter",))
    if not isinstance(data, dict):
        return None, "", Problem(name, ("front matter",))
    try:
        rule = Rule.model_validate(data)
    except ValidationError as exc:
        return None, "", Problem(name, tuple(fields_of(exc)))
    if rule.id != path.stem:
        return None, "", Problem(name, ("id",))
    return rule, body, None


def _rule_files(folder: Path) -> list[Path]:
    """`*.md` files whose stem matches the id pattern, by name; reserved names never.
    Symlinks are listed too (a dangling one included), so `load` can count them."""
    if not folder.is_dir():
        return []
    return sorted(
        p
        for p in folder.glob("*.md")
        if p.name not in RESERVED_NAMES
        and ID_PATTERN.fullmatch(p.stem)
        and (p.is_symlink() or p.is_file())
    )


def _contained(folder: Path, path: Path) -> bool:
    """A rule file is read or written only when it is not a symlink and its resolved
    parent is the resolved rulebook folder."""
    if path.is_symlink():
        return False
    try:
        return path.resolve().parent == folder.resolve()
    except OSError:
        return False


def _contained_new(folder: Path, path: Path) -> bool:
    """A file about to be created lies directly in the resolved rulebook folder."""
    try:
        return path.parent.resolve() == folder.resolve() and path.name == Path(path.name).name
    except OSError:
        return False


def _write_new(path: Path, text: str) -> None:
    """Write `text` to a new temporary file, never through a link planted at its name."""
    if path.is_symlink() or path.exists():
        path.unlink()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)


def _write_atomic(folder: Path, rule: Rule, body: str = "") -> None:
    tmp = folder / f".{rule.id}.tmp"
    _write_new(tmp, render(rule, body))
    os.replace(tmp, folder / f"{rule.id}.md")


@contextmanager
def _locked(folder: Path) -> Iterator[None]:
    """One exclusive `flock` on `<folder>/.lock`, shared by every process."""
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / LOCK_NAME, "a") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


# --- the guards (hard rule 8; call them through this module) ---


def is_usable(rule: Rule | Mapping[str, Any]) -> bool:
    """A rule is used only when its status is `approved` (hard rule 8)."""
    status = rule.status if isinstance(rule, Rule) else rule.get("status")
    return status == "approved"


def snapshot(rule: Rule) -> dict[str, Any]:
    """What a run keeps of a rule at plan time (ADR-003 section 4; section 13 item 1)."""
    return {
        "id": rule.id,
        "principle": rule.principle,
        "reason": rule.reason,
        "applies_when": rule.applies_when,
        "targets": rule.targets,
        "scope": rule.scope,
        "group": rule.group,
        "checkable_from": rule.checkable_from,
        "check": rule.check,
        "status": rule.status,
    }


def for_target(rule: Rule, target: str) -> bool:
    """ADR-030: a rule applies to a run's target when it names none or names that one."""
    return rule.targets is None or target in rule.targets


def reviewable(rules: list[dict[str, Any]], screenshot: bool = False) -> list[dict[str, Any]]:
    """The rules a reviewer is shown and may cite: usable, checkable from the diff, and
    from the screenshot too when the reviewer sees one (ADR-005 section 4)."""
    shown = (*REVIEWABLE, "screenshot") if screenshot else REVIEWABLE
    return [r for r in rules if is_usable(r) and r.get("checkable_from") in shown]


def _finding(rule: Mapping[str, Any], what: str, source: str) -> dict[str, Any]:
    return {
        "rule_id": rule["id"],
        "what": what[:WHAT_MAX],
        "reason": rule["reason"],
        "scope": rule.get("scope"),
        "group": rule.get("group"),
        "source": source,
    }


def keep_cited(
    findings: list[dict[str, Any]], rules: list[dict[str, Any]], screenshot: bool = False
) -> tuple[list[dict[str, Any]], int]:
    """Hard rule 8: keep a model finding only if it cites a rule the reviewer was shown
    (usable, checkable from the diff, or the screenshot when it saw one); rebuild it from
    that rule (`reason`, `scope`, `group`; `what` cut to 300 characters; `source:
    model`). Returns the kept findings and the count dropped."""
    shown = {str(r["id"]): r for r in reviewable(rules, screenshot=screenshot)}
    kept: list[dict[str, Any]] = []
    dropped = 0
    for f in findings:
        rule = shown.get(str(f.get("rule_id")))
        if rule is None or not is_usable(rule):
            dropped += 1
            continue
        kept.append(_finding(rule, str(f.get("what", "")), "model"))
    return kept, dropped


def _safe_relative(rel: str) -> str:
    return _UNSAFE_PATH.sub("_", rel)[:WHAT_PATH_MAX]


def text_files(workspace: Path, target: str = "web-small") -> list[tuple[str, Path]]:
    """The workspace's text files the review reads (see `_text_files`). For a phone app
    (`flutter-android`, ADR-019 section 11) only the app's own: `pubspec.yaml` at the top
    and the `.dart` files under `lib/` (not `build/`, `android/` or the tests)."""
    if target != "flutter-android":
        return _text_files(workspace)
    return _phone_files(workspace)


def _phone_files(workspace: Path) -> list[tuple[str, Path]]:
    """`pubspec.yaml` and `lib/**/*.dart`, with `_text_files`'s rules: symlinked folders
    not followed, each path through `contained_path`, at most `SCAN_FILES` files of at most
    `SCAN_FILE_BYTES` each. Only `lib/` is walked, so a large `build/` cannot crowd it out."""
    root = workspace.resolve()
    found: list[tuple[str, Path]] = [("pubspec.yaml", root / "pubspec.yaml")]
    lib = root / "lib"
    if lib.is_dir() and not lib.is_symlink():
        for dirpath, _dirnames, filenames in os.walk(lib, followlinks=False):
            for name in filenames:
                if name.endswith(".dart"):
                    found.append(((Path(dirpath) / name).relative_to(root).as_posix(), Path()))
    result: list[tuple[str, Path]] = []
    for rel, _ in sorted(found):
        if len(result) >= SCAN_FILES:
            break
        try:
            path = plugs.contained_path(root, rel)
            regular = not (root / rel).is_symlink() and path.is_file()
            if regular and path.stat().st_size <= SCAN_FILE_BYTES:
                result.append((rel, path))
        except (WorkspaceEscapeError, OSError):
            continue
    return result


def _text_files(workspace: Path) -> list[tuple[str, Path]]:
    """The workspace's text files by relative path: known suffixes, `.git` skipped, symlinked
    folders not followed, each path resolved through `contained_path` (hard rule 2), at most
    `SCAN_FILES` files of at most `SCAN_FILE_BYTES` each."""
    root = workspace.resolve()
    found: list[tuple[str, Path]] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = [d for d in dirnames if d != ".git"]
        for name in filenames:
            if Path(name).suffix.lower() not in TEXT_SUFFIXES:
                continue
            rel = (Path(dirpath) / name).relative_to(root).as_posix()
            try:
                path = plugs.contained_path(root, rel)
            except WorkspaceEscapeError:
                continue
            found.append((rel, path))
    found.sort()
    result: list[tuple[str, Path]] = []
    for rel, path in found:
        if len(result) >= SCAN_FILES:
            break
        try:
            if path.is_file() and path.stat().st_size <= SCAN_FILE_BYTES:
                result.append((rel, path))
        except OSError:
            continue
    return result


def code_findings(
    workspace: Path,
    rules: list[dict[str, Any]],
    budget: Callable[[], str | None] | None = None,
) -> list[dict[str, Any]]:
    """Findings from code, no model: for each usable rule with a `check` and `checkable_from`
    `diff` or `both`, one finding when the pattern matches a workspace text file (the first
    in sorted order). At most `SCAN_RULE_BYTES` read per rule; `budget()` runs between rules
    and a reason raises `CapReachedError`."""
    files = _text_files(workspace)
    texts: dict[str, str] = {}
    found: list[dict[str, Any]] = []
    for rule in reviewable(rules):
        if not rule.get("check"):
            continue
        if budget is not None:
            reason = budget()
            if reason is not None:
                raise CapReachedError(reason)
        pattern = re.compile(str(rule["check"]))
        scanned = 0
        for rel, path in files:
            if rel not in texts:
                try:
                    texts[rel] = path.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    texts[rel] = ""
            text = texts[rel]
            scanned += len(text)
            if scanned > SCAN_RULE_BYTES:
                break
            if pattern.search(text):
                what = f"matches the rule's check in {_safe_relative(rel)}"
                found.append(_finding(rule, what, "code"))
                break
    return found


def merge(*groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Findings in order, one per (`rule_id`, `what`): the model's first, then code's."""
    seen: set[tuple[str, str]] = set()
    out: list[dict[str, Any]] = []
    for group in groups:
        for f in group:
            key = (str(f["rule_id"]), str(f["what"]))
            if key not in seen:
                seen.add(key)
                out.append(f)
    return out


def _clean_line(value: Any) -> str | None:
    """A model's text as one line: control characters (newlines too) become spaces."""
    if value is None:
        return None
    return _CONTROL.sub(" ", str(value)).strip() or None


def proposed_from(
    draft: Mapping[str, Any],
    *,
    rule_id: str,
    run_id: str,
    correction: str,
    reason: str,
    today: dt.date | str,
) -> Rule:
    """Hard rule 8: the stored rule from a learner's draft, built from a whitelist only.
    From the draft: `principle`, `applies_when`, `scope` (null unless one of the eight),
    `checkable_from` (default `diff`). By code: `id`, `status = proposed`, `source`,
    `example` (the run and the correction) and `reason` (the user's words, verbatim). Any
    other key of the draft (a `status`, an `id`) is thrown away. Raises `ValidationError`
    when the result is not a valid rule (an empty principle)."""
    scope = draft.get("scope")
    checkable = draft.get("checkable_from")
    return Rule.model_validate(
        {
            "id": rule_id,
            "principle": _clean_line(draft.get("principle")) or "",
            "reason": reason,
            "example": {"run_id": run_id, "correction": correction},
            "applies_when": _clean_line(draft.get("applies_when")),
            "scope": scope if scope in SCOPES else None,
            "checkable_from": checkable
            if checkable in ("diff", "screenshot", "both", "neither")
            else "diff",
            "status": "proposed",
            "source": {
                "from": f"run {run_id}",
                "date": today,
                "kind": "recorded",
                "run_id": run_id,
            },
        }
    )


def hand_written(fields: Mapping[str, Any], *, rule_id: str, today: dt.date | str) -> Rule:
    """M37 B3, hard rule 8: the stored rule from the New rule form, built from a whitelist
    only. From the form: `principle`, `reason`, `applies_when`, `example` (text), `scope`
    (required here), `checkable_from` (default `diff`), and `group`, which must be the
    scope's group when given (it is never stored: the scope decides it). By code: `id`,
    `status = proposed` and `source` (`hand`, today, `recorded`). Any other key (a
    `status`, an `id`, a `source`) is thrown away. `InvalidRuleError` names the fields at
    fault, never a value."""
    scope = fields.get("scope")
    bad: set[str] = set()
    if scope is None:
        bad.add("scope")
    group = fields.get("group")
    if group is not None and (group not in ("taste", "house") or group != group_of(scope)):
        bad.add("group")
    example = fields.get("example")
    if example is not None and not isinstance(example, str):
        bad.add("example")
    try:
        rule = Rule.model_validate(
            {
                "id": rule_id,
                "principle": fields.get("principle"),
                "reason": fields.get("reason"),
                "example": (example.strip() or None) if isinstance(example, str) else None,
                "applies_when": fields.get("applies_when") or None,
                "scope": scope,
                "checkable_from": fields.get("checkable_from") or "diff",
                "status": "proposed",
                "source": {"from": "hand", "date": today, "kind": "recorded", "run_id": None},
            }
        )
    except ValidationError as exc:
        raise InvalidRuleError(sorted(bad | set(fields_of(exc)))) from None
    if bad:
        raise InvalidRuleError(sorted(bad))
    return rule


def _words(rule: Rule) -> set[str]:
    text = f"{rule.principle} {rule.applies_when or ''}".lower()
    return set(re.findall(r"[a-z]{3,}", text))


def nearest(rule: Rule, rules: list[Rule], k: int = 3) -> list[Rule]:
    """The other rules (any status) most like `rule`: Jaccard overlap of lower-case words of
    three letters or more in principle and applies_when; ties by id; no overlap, no entry."""
    mine = _words(rule)
    scored: list[tuple[float, str, Rule]] = []
    for other in rules:
        if other.id == rule.id:
            continue
        theirs = _words(other)
        union = mine | theirs
        score = len(mine & theirs) / len(union) if union else 0.0
        if score > 0:
            scored.append((-score, other.id, other))
    scored.sort(key=lambda t: (t[0], t[1]))
    return [r for _, _, r in scored[:k]]


# --- the demo rulebook ---


def demo_files() -> dict[str, str]:
    """The demo rule files shipped as package data: name -> text."""
    folder = resources.files("app_factory") / DEMO_PACKAGE
    return {
        f.name: f.read_text(encoding="utf-8")
        for f in sorted(folder.iterdir(), key=lambda f: f.name)
        if f.name.endswith(".md")
    }


def seed_demo(folder: Path, record: Record | None) -> int:
    """Copy the demo rules into `folder` once, and log a `seed` row per rule. Returns the
    number of files copied.

    Seeds only when the folder has no `*.md` file and the record has no `seed` row: once
    seeded, never again, even if every file is deleted. Files are written to temporary
    names first, then renamed one by one; the rows come last. A seed cut short (some
    renames done, no row yet) is completed on the next open: with no `seed` row and every
    `*.md` present a demo file name, only the missing demo files are copied. Never
    overwrites. Without a record, only an empty folder is seeded.

    Review F4: a rulebook seeded before some demo rules shipped (the phone rules
    `demo-011` to `demo-013`, M16) gets each of those once, through `_add_new_demo`."""
    with _locked(folder):
        present = {p.name for p in folder.glob("*.md")}
        demo = demo_files()
        _add_targets(folder, demo, present)
        if record is None:
            if present:
                return 0
        elif record.rules_seeded():
            return _add_new_demo(folder, record, demo, present)
        elif not present <= set(demo):
            return 0
        missing = [name for name in demo if name not in present]
        temps = []
        for name in missing:
            tmp = folder / f".{Path(name).stem}.tmp"
            _write_new(tmp, demo[name])
            temps.append((tmp, folder / name))
        for tmp, target in temps:
            os.replace(tmp, target)
        if record is not None:
            for name, text in demo.items():
                data, _ = parse(text)
                record.add_rule_status(
                    Path(name).stem, str(data["status"]), "seed", "engine", "demo rulebook"
                )
        return len(missing)


def _add_targets(folder: Path, demo: dict[str, str], present: set[str]) -> None:
    """ADR-030 section 3: a demo file shipped with a `targets:` line replaces a copy that
    is exactly the shipped text without that line (seeded before M30). An edited copy, a
    link or anything else is left alone. Called with the folder locked; idempotent."""
    for name, text in demo.items():
        lines = text.splitlines(keepends=True)
        old = "".join(line for line in lines if not line.startswith("targets:"))
        path = folder / name
        if old == text or name not in present or not _contained(folder, path):
            continue
        try:
            if path.read_text(encoding="utf-8") != old:
                continue
        except (OSError, UnicodeDecodeError):
            continue
        tmp = folder / f".{Path(name).stem}.tmp"
        _write_new(tmp, text)
        os.replace(tmp, path)


def _local_ids(folder: Path, present: set[str]) -> set[str]:
    """The ids of the rule files in `folder`: each file's stem and the `id` its front
    matter names (a file that does not parse counts by its stem only)."""
    ids = {Path(name).stem for name in present}
    for name in present:
        try:
            data, _ = parse((folder / name).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, ValueError, yaml.YAMLError):
            continue
        if isinstance(data, dict) and isinstance(data.get("id"), str):
            ids.add(data["id"])
    return ids


def _add_new_demo(folder: Path, record: Record, demo: dict[str, str], present: set[str]) -> int:
    """Review F4: in a rulebook seeded before, the demo rules shipped since (each has no
    status history yet) are copied once, with their `seed` row; a demo id that has a
    local file (by name or by its `id`) or any history is left alone, so local edits and
    deliberate removals stay. Called with the folder locked; returns the files copied."""
    local = _local_ids(folder, present)
    added = 0
    for name, text in demo.items():
        rid = Path(name).stem
        if name in present or rid in local or record.rule_history(rid):
            continue
        tmp = folder / f".{rid}.tmp"
        _write_new(tmp, text)
        os.replace(tmp, folder / name)
        data, _ = parse(text)
        record.add_rule_status(
            rid, str(data["status"]), "seed", "engine", "demo rulebook: added to a seeded one"
        )
        added += 1
    return added


class Rulebook:
    """The rule files in one folder. Reads go to the folder every time (other processes
    write it too)."""

    def __init__(self, folder: Path, record: Record | None = None) -> None:
        self.folder = folder
        self.record = record
        self._cache: tuple[Any, list[Rule], list[Problem]] | None = None
        self._cache_lock = threading.Lock()

    @classmethod
    def open(cls, folder: Path, record: Record | None) -> "Rulebook":
        """The rulebook at `folder`, seeded with the demo rules when it has no rule file."""
        seed_demo(folder, record)
        return cls(folder, record)

    def load(self) -> tuple[list[Rule], list[Problem]]:
        """Every valid rule, by id, and a problem for each rule file that is not used."""
        rules: list[Rule] = []
        problems: list[Problem] = []
        for path in _rule_files(self.folder):
            if not _contained(self.folder, path):
                problems.append(Problem(path.name, ("file",)))  # the link's name, not its target
                continue
            rule, _body, problem = _load_file(path)
            if rule is not None:
                rules.append(rule)
            elif problem is not None:
                problems.append(problem)
        return rules, problems

    def _marker(self) -> tuple[tuple[str, int, int, int], ...]:
        """Each rule file's name, inode, size and mtime (`lstat`, so a link is not
        followed): any write, rename or removal moves it."""
        out: list[tuple[str, int, int, int]] = []
        for path in _rule_files(self.folder):
            try:
                st = path.lstat()
            except OSError:
                continue
            out.append((path.name, st.st_ino, st.st_size, st.st_mtime_ns))
        return tuple(out)

    def load_cached(self) -> tuple[list[Rule], list[Problem]]:
        """`load`, reused until a rule file changes (search, M26): a warm call only lists
        the folder and reads each file's `lstat`."""
        marker = self._marker()
        with self._cache_lock:
            if self._cache is not None and self._cache[0] == marker:
                return list(self._cache[1]), list(self._cache[2])
        rules, problems = self.load()
        with self._cache_lock:
            self._cache = (marker, rules, problems)
        return list(rules), list(problems)

    # --- reading one rule ---

    def _path(self, rule_id: str) -> Path:
        if not ID_PATTERN.fullmatch(rule_id or ""):
            raise RuleNotFoundError("rule not found")
        path = self.folder / f"{rule_id}.md"
        if path.name in RESERVED_NAMES:
            raise RuleNotFoundError("rule not found")
        if path.is_symlink() or (path.exists() and not _contained(self.folder, path)):
            # Not a usable rule file (a link, or outside the folder): never read or written.
            raise RuleNotFoundError("rule not found")
        if not path.is_file():
            raise RuleNotFoundError("rule not found")
        return path

    def _read(self, rule_id: str) -> tuple[Rule, str]:
        rule, body, _problem = _load_file(self._path(rule_id))
        if rule is None:
            raise RuleNotFoundError("rule not found")
        return rule, body

    def get(self, rule_id: str) -> Rule:
        """The rule with this id; `RuleNotFoundError` when there is no valid file for it."""
        return self._read(rule_id)[0]

    def for_run(self, run_id: str) -> Rule | None:
        """The rule learned from this run (any status), if one was written: found by its
        `source.run_id`, or by the run's `propose` row in the record. When the row names a
        rule whose file is missing, broken or a link, `EngineError`: learn must stop rather
        than pay the learner again for a second rule (hard rule 5)."""
        rules, _ = self.load()
        found = next((r for r in rules if r.source.run_id == run_id), None)
        if found is not None or self.record is None:
            return found
        rule_id = self.record.rule_proposed_by(run_id)
        if rule_id is None:
            return None
        try:
            return self.get(rule_id)
        except RuleNotFoundError:
            raise EngineError("the rule this run proposed does not load") from None

    # --- writing (under the lock) ---

    def _next_learned_id(self) -> str:
        """One more than the highest `learned-NNN` among the folder's file stems, parsed or
        not, retired included: an id is never reused."""
        highest = 0
        for path in self.folder.glob("*.md"):
            match = _LEARNED.fullmatch(path.stem)
            if match:
                highest = max(highest, int(match.group(1)))
        return f"learned-{highest + 1:03d}"

    def _next_hand_id(self) -> str:
        """One more than the highest `hand-NNN` among the folder's file stems (M37 B3), as
        `_next_learned_id`: an id is never reused."""
        highest = 0
        for path in self.folder.glob("*.md"):
            match = _HAND.fullmatch(path.stem)
            if match:
                highest = max(highest, int(match.group(1)))
        return f"hand-{highest + 1:03d}"

    def write_hand(
        self, fields: Mapping[str, Any], *, by: str, today: dt.date | None = None
    ) -> Rule:
        """M37 B3: write a rule a person typed in the New rule form, `proposed` with
        `source: hand` (`hand_written` is the only guard on its status and id), under the
        next `hand-NNN` id, to `<folder>/<id>.md`; a file that exists is refused. Its
        `propose` row is logged by [by]. Only a person's decision (`decide`) approves it."""
        with _locked(self.folder):
            rule = hand_written(
                fields, rule_id=self._next_hand_id(), today=today or dt.datetime.now(dt.UTC).date()
            )
            target = self.folder / f"{rule.id}.md"
            if target.exists() or target.is_symlink() or not _contained_new(self.folder, target):
                raise EngineError("a rule file with this id exists")
            _write_atomic(self.folder, rule)
            if self.record is not None:
                self.record.add_rule_status(rule.id, rule.status, "propose", by, HAND_REASON)
            return rule

    def ensure_logged(self, rule: Rule) -> None:
        """The learned rule's `propose` row, added if a kill lost it."""
        with _locked(self.folder):
            self._log_propose(rule)

    def _log_propose(self, rule: Rule) -> None:
        if self.record is None:
            return
        if any(h["decision"] == "propose" for h in self.record.rule_history(rule.id)):
            return
        self.record.add_rule_status(
            rule.id, rule.status, "propose", "learn", PROPOSE_REASON, rule.source.run_id
        )

    def propose(
        self,
        draft: Mapping[str, Any],
        *,
        run_id: str,
        correction: str,
        reason: str,
        today: dt.date | None = None,
    ) -> Rule:
        """Write the rule learned from `run_id`'s correction (the learn stage). Idempotent:
        if the run already has a rule, return it (adding its row if missing). Otherwise the
        next `learned-NNN` id, the rule from `rulebook.proposed_from` (the only guard on
        its status and id), written to `<rule.id>.md`; a file that exists is refused."""
        with _locked(self.folder):
            existing = self.for_run(run_id)
            if existing is not None:
                self._log_propose(existing)
                return existing
            try:
                rule = proposed_from(
                    draft,
                    rule_id=self._next_learned_id(),
                    run_id=run_id,
                    correction=correction,
                    reason=reason,
                    today=today or dt.datetime.now(dt.UTC).date(),
                )
            except ValidationError as exc:
                raise InvalidRuleError(fields_of(exc)) from None
            target = self.folder / f"{rule.id}.md"
            if target.exists() or target.is_symlink():
                raise EngineError("a rule file with this id exists")
            _write_atomic(self.folder, rule)
            self._log_propose(rule)
            return rule

    def decide(
        self,
        rule_id: str,
        decision: str,
        *,
        by: str,
        reason: str | None = None,
        fields: Mapping[str, Any] | None = None,
    ) -> Rule:
        """A human's decision (ADR-003 section 6): approve / edit (from `proposed`, to
        `approved`), reject (from `proposed`, to `retired`), retire (from `approved`).
        `RuleNotFoundError`, `RuleStateError`, `InvalidRuleError` (fields named only; an
        unknown edit key is `fields`). Under the lock, appends one `rule_status` row and
        then replaces the file, in that order: a kill between leaves the row of an intended
        change, and the file (the authority) keeps its old status."""
        if decision not in DECISIONS:
            raise InvalidRuleError(["decision"])
        with _locked(self.folder):
            rule, body = self._read(rule_id)
            from_status, to_status = DECISIONS[decision]
            if rule.status != from_status:
                raise RuleStateError("rule state")
            text = (reason or "").strip()
            if decision != "approve" and not text:
                raise InvalidRuleError(["reason"])
            data = rule.model_dump(mode="python", by_alias=True)
            if decision == "edit":
                given = dict(fields or {})
                if any(k not in EDITABLE for k in given):
                    # Names come from the engine's own list, never the client's keys: a
                    # rule field that is not editable is named, anything else is `fields`.
                    named = {n for n in Rule.model_fields if n in given and n not in EDITABLE}
                    if any(k not in Rule.model_fields for k in given):
                        named.add("fields")
                    raise InvalidRuleError(sorted(named))
                data.update(given)
            data["status"] = to_status
            try:
                new = Rule.model_validate(data)
            except ValidationError as exc:
                raise InvalidRuleError(fields_of(exc)) from None
            # The row first, then the file: a kill between leaves a row describing a change
            # that was meant, never a status change with no row. The file stays the
            # authority on the status.
            if self.record is not None:
                self.record.add_rule_status(
                    new.id, new.status, decision, by, (reason or "").strip() or "approved"
                )
            _write_atomic(self.folder, new, body)
            return new
