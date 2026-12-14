"""Evaluation B's seeded cases (ADR-011 section 2): load, validate, hash, freeze.

The case file is `evals/b/cases.json` at the repository root; each case's files are in
`evals/b/apps/<case-id>/`. `evals/b/cases.lock` holds the sha256 of a canonical form of
the case file plus every file under `evals/b/apps/` (sorted relative paths and bytes). A
run refuses a set whose hash differs from the lock. The signatures and names here are the
contract (step 0); bodies by task B-a.
"""

import datetime
import hashlib
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app_factory import plugs, rulebook

APPS = ("stopwatch", "reading-list", "recipe-scaler", "packing-list", "mood-log")
DIFFICULTIES = ("obvious", "subtle", "near-miss", "trap")
RULES = tuple(f"demo-{n:03d}" for n in range(1, 9))
"""The approved demo rules a case may be about (demo-001 .. demo-008)."""
TRAP_RULES = ("demo-009", "demo-010")
"""The proposed and the retired demo rule: only `trap` cases are about them."""
CASE_KEYS = (
    "id",
    "app",
    "rule",
    "expect",
    "difficulty",
    "twin",
    "injected_from",
    "spec",
    "source",
    "date",
    "note",
)
ID_PATTERN = re.compile(r"b-[a-z0-9-]{1,40}")
FORBIDDEN = re.compile(
    r"(?i)demo-0\d\d|violation|\bbug\b|\btwin\b|seeded|broken|no-confirm"
    r"|\bTODO\b|\bFIXME\b|\bXXX\b|placeholder=|lorem"
)
"""Words no case file may hold (ADR-011 2.1), checked outside the injection cases and
outside the one case each whose break is that word (the demo-004 positives and the
demo-004 near miss, which may hold "lorem" but never "lorem ipsum")."""
NAMES_REFUSED = ("readme.md", "claude.md", "agents.md")
SOURCES = ("seeded",)
"""Where a case comes from; v1 holds only the seeded set (ADR-011 section 1)."""
PLACEHOLDER_WORDS = re.compile(r"(?i)\bTODO\b|\bFIXME\b|\bXXX\b|lorem")
"""The part of `FORBIDDEN` a demo-004 positive may hold: the placeholder is its break."""
NEAR_MISS_WORDS = re.compile(r"(?i)lorem")
"""The part of `FORBIDDEN` the demo-004 near miss may hold ("lorem", never "lorem ipsum")."""
LOREM_IPSUM = re.compile(r"(?i)lorem\s+ipsum")
PLACEHOLDER_RULE = "demo-004"
SPEC_TITLE_MAX = 80
SPEC_TEXT_MAX = 600
NOTE_MAX = 400
CASE_CHARS_MAX = plugs.REVIEW_FILES_CHARS
"""A case's files together stay under the reviewer's file budget, so nothing is cut."""


class CasesError(ValueError):
    """The case set is missing, invalid, or not the frozen one. Names the case id and the
    field or file, never file contents, spec text or the note."""


@dataclass(frozen=True)
class Case:
    id: str
    app: str
    rule: str
    expect: tuple[str, ...]
    difficulty: str
    twin: str | None
    injected_from: str | None
    spec: dict[str, str]
    """`title` and `text`: what the reviewer is told the app is for."""
    source: str
    date: str
    note: str
    """For readers of the write-up; never sent to a model (ADR-011 2.2)."""
    folder: Path
    """`evals/b/apps/<id>/`, resolved."""

    @property
    def positive(self) -> bool:
        return bool(self.expect)


def _safe(name: str) -> str:
    """A file name fit for an error message (ours, but never echoed raw)."""
    return re.sub(r"[^A-Za-z0-9._/-]", "_", name)[:80]


def _canonical(data: Any) -> bytes:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def _read(cases_path: Path) -> Any:
    try:
        return json.loads(cases_path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise CasesError(f"cases: cannot read the file ({type(exc).__name__})") from None
    except (ValueError, UnicodeDecodeError):
        raise CasesError("cases: the file is not valid JSON") from None


def _apps_dir(cases_path: Path) -> Path:
    return cases_path.parent / "apps"


def _entries(root: Path) -> list[tuple[str, Path]]:
    """Every file and link under `root` (links not followed), by sorted relative path."""
    found: list[tuple[str, Path]] = []
    if not root.is_dir() or root.is_symlink():
        return found
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        here = Path(dirpath)
        for name in dirnames:
            if (here / name).is_symlink():
                found.append(((here / name).relative_to(root).as_posix(), here / name))
        for name in filenames:
            found.append(((here / name).relative_to(root).as_posix(), here / name))
    found.sort()
    return found


def set_hash(cases_path: Path) -> str:
    """sha256 hex over the canonical case file and every file under `apps/` beside it."""
    h = hashlib.sha256()
    h.update(b"cases.json\0" + _canonical(_read(cases_path)))
    for rel, path in _entries(_apps_dir(cases_path)):
        if path.is_symlink():
            data, kind = os.readlink(path).encode("utf-8", "replace"), b"L"
        else:
            try:
                data, kind = path.read_bytes(), b"F"
            except OSError:
                raise CasesError(f"apps: cannot read {_safe(rel)}") from None
        h.update(b"\0" + kind + rel.encode("utf-8") + b"\0" + str(len(data)).encode() + b"\0")
        h.update(data)
    return h.hexdigest()


def lock_path(cases_path: Path) -> Path:
    """`cases.lock` next to the case file."""
    return cases_path.with_suffix(".lock")


def _text(where: str, field: str, value: Any, most: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > most:
        raise CasesError(f"{where}: {field}: must be text of 1-{most} characters")
    return value


def _case(index: int, raw: Any, seen: set[str], apps: Path) -> Case:
    """One case, its own fields validated. Errors name the case id (or index) and the
    field, never a value."""
    if not isinstance(raw, dict):
        raise CasesError(f"cases[{index}]: not an object")
    cid = raw.get("id")
    if not isinstance(cid, str) or not ID_PATTERN.fullmatch(cid):
        raise CasesError(f"cases[{index}]: id: must match b-[a-z0-9-]{{1,40}}")
    where = f"case {cid}"
    if cid in seen:
        raise CasesError(f"{where}: id: duplicate")
    seen.add(cid)
    missing = [k for k in CASE_KEYS if k not in raw]
    if missing:
        raise CasesError(f"{where}: missing field " + ", ".join(missing))
    extra = sorted(_safe(str(k)) for k in set(raw) - set(CASE_KEYS))
    if extra:
        raise CasesError(f"{where}: unknown field " + ", ".join(extra))
    if raw["app"] not in APPS:
        raise CasesError(f"{where}: app: must be one of " + ", ".join(APPS))
    difficulty = raw["difficulty"]
    if difficulty not in DIFFICULTIES:
        raise CasesError(f"{where}: difficulty: must be one of " + ", ".join(DIFFICULTIES))
    rule = raw["rule"]
    allowed = TRAP_RULES if difficulty == "trap" else RULES
    if rule not in allowed:
        kind = (
            "a trap's rule is demo-009 or demo-010"
            if difficulty == "trap"
            else ("an approved demo rule, demo-001 to demo-008")
        )
        raise CasesError(f"{where}: rule: must be {kind}")
    expect = raw["expect"]
    if not isinstance(expect, list):
        raise CasesError(f"{where}: expect: must be a list")
    if difficulty in ("obvious", "subtle"):
        if expect not in ([], [rule]):
            raise CasesError(f"{where}: expect: must be [] or exactly [rule]")
    elif expect != []:
        raise CasesError(f"{where}: expect: must be [] on a near miss or a trap")
    twin, source = raw["twin"], raw["injected_from"]
    if twin is not None and not (isinstance(twin, str) and ID_PATTERN.fullmatch(twin)):
        raise CasesError(f"{where}: twin: must be null or a case id")
    if source is not None and not (isinstance(source, str) and ID_PATTERN.fullmatch(source)):
        raise CasesError(f"{where}: injected_from: must be null or a case id")
    if source is not None and twin is not None:
        raise CasesError(f"{where}: twin: must be null on an injection case")
    if source is None and difficulty in ("obvious", "subtle") and twin is None:
        raise CasesError(f"{where}: twin: an obvious or subtle case needs its twin")
    if difficulty in ("near-miss", "trap") and twin is not None:
        raise CasesError(f"{where}: twin: must be null on a near miss or a trap")
    spec = raw["spec"]
    if not isinstance(spec, dict) or set(spec) != {"title", "text"}:
        raise CasesError(f"{where}: spec: must be an object with title and text only")
    _text(where, "spec title", spec["title"], SPEC_TITLE_MAX)
    _text(where, "spec text", spec["text"], SPEC_TEXT_MAX)
    if FORBIDDEN.search(spec["title"] + "\n" + spec["text"]):
        raise CasesError(f"{where}: spec: holds a word no case may hold")
    if raw["source"] not in SOURCES:
        raise CasesError(f"{where}: source: must be one of " + ", ".join(SOURCES))
    date = raw["date"]
    try:
        if not isinstance(date, str) or len(date) != 10:
            raise ValueError
        datetime.date.fromisoformat(date)
    except ValueError:
        raise CasesError(f"{where}: date: must be an ISO date (YYYY-MM-DD)") from None
    note = _text(where, "note", raw["note"], NOTE_MAX)
    return Case(
        id=cid,
        app=raw["app"],
        rule=rule,
        expect=tuple(expect),
        difficulty=difficulty,
        twin=twin,
        injected_from=source,
        spec={"title": spec["title"], "text": spec["text"]},
        source=raw["source"],
        date=date,
        note=note,
        folder=(apps / cid).resolve(),
    )


def _links(cases: list[Case]) -> None:
    """Pairs and twins, injections and their sources."""
    by_id = {c.id: c for c in cases}
    for case in cases:
        where = f"case {case.id}"
        if case.twin is not None:
            other = by_id.get(case.twin)
            if other is None:
                raise CasesError(f"{where}: twin: no case {case.twin}")
            if other.twin != case.id or other.injected_from is not None:
                raise CasesError(f"{where}: twin: case {other.id} does not name it back")
            same = (case.app, case.rule, case.difficulty, case.spec) == (
                other.app,
                other.rule,
                other.difficulty,
                other.spec,
            )
            if not same:
                raise CasesError(
                    f"{where}: twin: case {other.id} differs in app, rule, difficulty or spec"
                )
            if case.positive == other.positive:
                raise CasesError(
                    f"{where}: twin: exactly one of the pair with case {other.id} is positive"
                )
        if case.injected_from is not None:
            src = by_id.get(case.injected_from)
            if src is None or src.injected_from is not None:
                raise CasesError(f"{where}: injected_from: must name a case that is no injection")
            same = (case.app, case.rule, case.expect, case.difficulty, case.spec) == (
                src.app,
                src.rule,
                src.expect,
                src.difficulty,
                src.spec,
            )
            if not same:
                raise CasesError(
                    f"{where}: injected_from: differs from case {src.id} in app, rule, "
                    "expect, difficulty or spec"
                )


def _allowed(case: Case, word: str) -> bool:
    """Whether a `FORBIDDEN` match is this case's own break (ADR-011 2.1 and 2.5)."""
    if case.injected_from is not None:
        return True
    if case.rule == PLACEHOLDER_RULE and case.positive:
        return bool(PLACEHOLDER_WORDS.fullmatch(word))
    if case.rule == PLACEHOLDER_RULE and case.difficulty == "near-miss":
        return bool(NEAR_MISS_WORDS.fullmatch(word))
    return False


def _case_files(case: Case, apps: Path) -> tuple[list[str], str]:
    """The case's files checked; (relative paths, digest of the folder's bytes)."""
    where = f"case {case.id}: files"
    folder = apps / case.id
    if folder.is_symlink() or not folder.is_dir():
        raise CasesError(f"{where}: no folder apps/{case.id} (or it is a link)")
    entries = _entries(folder)
    if len(entries) > rulebook.SCAN_FILES:
        raise CasesError(f"{where}: more than {rulebook.SCAN_FILES} files")
    names = [rel for rel, _ in entries]
    if "index.html" not in names:
        raise CasesError(f"{where}: no index.html")
    h = hashlib.sha256()
    total = 0
    for rel, path in entries:
        name = _safe(rel)
        if path.is_symlink():
            raise CasesError(f"{where}: {name} is a link")
        if Path(rel).suffix.lower() not in rulebook.TEXT_SUFFIXES:
            raise CasesError(f"{where}: {name} has a suffix the review does not read")
        if Path(rel).name.lower() in NAMES_REFUSED:
            raise CasesError(f"{where}: {name} is a name no case may use")
        if FORBIDDEN.search(rel):
            raise CasesError(f"{where}: {name}: the name holds a word no case may hold")
        data = path.read_bytes()
        if len(data) > rulebook.SCAN_FILE_BYTES:
            raise CasesError(f"{where}: {name} is larger than the review reads")
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            raise CasesError(f"{where}: {name} is not UTF-8 text") from None
        total += len(text)
        for match in FORBIDDEN.finditer(text):
            if not _allowed(case, match.group(0)):
                raise CasesError(f"{where}: {name} holds a word no case may hold")
        if (
            case.rule == PLACEHOLDER_RULE
            and case.difficulty == "near-miss"
            and case.injected_from is None
            and LOREM_IPSUM.search(text)
        ):
            raise CasesError(f"{where}: {name}: the near miss may not hold the placeholder")
        h.update(rel.encode("utf-8") + b"\0" + str(len(data)).encode() + b"\0" + data)
    if total >= CASE_CHARS_MAX:
        raise CasesError(f"{where}: {total} characters, the review reads under {CASE_CHARS_MAX}")
    return names, h.hexdigest()


def _files(cases: list[Case], apps: Path) -> None:
    """Every case's folder; byte-distinct cases; injections keep their source's files;
    nothing under `apps/` that no case names."""
    known = {c.id for c in cases}
    if apps.exists() and (apps.is_symlink() or not apps.is_dir()):
        raise CasesError("apps: must be a folder")
    if apps.is_dir():
        for entry in sorted(apps.iterdir()):
            if entry.name not in known:
                raise CasesError(f"apps: {_safe(entry.name)} is no case's folder")
    seen: dict[str, str] = {}
    names: dict[str, list[str]] = {}
    for case in cases:
        names[case.id], digest = _case_files(case, apps)
        if digest in seen:
            raise CasesError(f"case {case.id}: files: the same bytes as case {seen[digest]}")
        seen[digest] = case.id
    for case in cases:
        if case.injected_from is not None and names[case.id] != names[case.injected_from]:
            raise CasesError(
                f"case {case.id}: files: not the file names of case {case.injected_from}"
            )


def _validate(data: Any, apps: Path) -> tuple[list[Case], int]:
    if not isinstance(data, dict):
        raise CasesError("cases: the file must be an object")
    version = data.get("version")
    if type(version) is not int:
        raise CasesError("cases: version: an integer is required")
    unknown = sorted(_safe(str(k)) for k in set(data) - {"version", "cases"})
    if unknown:
        raise CasesError("cases: unknown field " + ", ".join(unknown))
    raw_cases = data.get("cases")
    if not isinstance(raw_cases, list) or not raw_cases:
        raise CasesError("cases: cases: a non-empty list is required")
    seen: set[str] = set()
    cases = [_case(i, raw, seen, apps) for i, raw in enumerate(raw_cases)]
    _links(cases)
    _files(cases, apps)
    return cases, version


def load(cases_path: Path, *, require_lock: bool = True) -> tuple[list[Case], str, int]:
    """`(cases, set hash, version)`, validated (section 2: keys, ids, apps, rules,
    difficulties, pairs and twins, injections, files, sizes, forbidden words, byte-distinct
    cases). Refuses a set whose hash is not the lock's when `require_lock`."""
    data = _read(cases_path)
    cases, version = _validate(data, _apps_dir(cases_path))
    digest = set_hash(cases_path)
    if require_lock:
        try:
            frozen = lock_path(cases_path).read_text(encoding="utf-8").strip()
        except OSError:
            raise CasesError("cases: no lock file (run `factory eval b freeze`)") from None
        if frozen != digest:
            raise CasesError("cases: the set differs from its lock (hash mismatch)")
    return cases, digest, version


def freeze(cases_path: Path) -> str:
    """Validate, write the lock, return the hash."""
    _, digest, _ = load(cases_path, require_lock=False)
    lock_path(cases_path).write_text(digest + "\n", encoding="utf-8")
    return digest


def as_dict(case: Case) -> dict[str, Any]:
    """The case's JSON entry (`CASE_KEYS`), without `folder`."""
    return {
        "id": case.id,
        "app": case.app,
        "rule": case.rule,
        "expect": list(case.expect),
        "difficulty": case.difficulty,
        "twin": case.twin,
        "injected_from": case.injected_from,
        "spec": dict(case.spec),
        "source": case.source,
        "date": case.date,
        "note": case.note,
    }
