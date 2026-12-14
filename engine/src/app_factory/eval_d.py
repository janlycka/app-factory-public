"""Evaluation D's harness (ADR-015 section 6): the library's retrieval, scored by code.

- **Frozen files.** `evals/d/cases.json` (a list of `{id, idea, expected: [entry ids],
  note}`), `evals/d/distractors.json` (a list of library entries) and the packaged demo
  entries (`library_demo/*.json`) are frozen by one lock, `evals/d/cases.lock`: the sha256
  over the canonical JSON of all three (each demo file under its name). A run or a report
  refuses (`CasesError`) when the lock is missing or does not match.
- **Own libraries.** A set never reads `<data>/library.sqlite` (Jan's own entries are
  private and change). It builds, in `<data>/evals/d/<set-id>/`:
  `library.sqlite` (the headline library: the demo entries only, as shipped) and
  `scale-<n>/library.sqlite` per scale size in `SCALES` (demo entries plus distractors).
  A scale library smaller than the population is a fixed, seeded subset that always holds
  every expected entry of the cases scored at that size (`scale_members`).
- **Embeddings.** Offline (the default) every entry and every idea goes through
  `scripted.scripted_vector` (blake2b bag-of-words, 64 dimensions); the write-up labels it
  `OFFLINE_EMBEDDING_LABEL`. A **live** set (`live=True`, needs `FACTORY_MODE=live`)
  embeds through `models.embed` (`LiveEmbedder`) on the configured server with
  `FACTORY_EMBEDDING_MODEL`, under a spend stop off a local server. Live is never run by a
  test.
- **Files of a set.** `set.json` (facts, scale members), `results.jsonl` (one line per
  library, mode and case: `RESULT_KEYS`), `contexts.jsonl`, `summary.json`, `write-up.md`.
- **Contexts file** (`contexts.jsonl`, for the RAGAs step in `evals/ragas/`): one JSON
  object per line, for every case and every mode on the headline library, keys exactly
  `CONTEXT_KEYS`:
  `set_id`; `case_id`; `group` (from the note: easy, paraphrase, near-neighbour,
  follow-up, no-fit, other); `mode` (keyword, embedding, hybrid); `embedding` (the label);
  `question` (the case's idea); `expected` (entry ids, `[]` for a no-fit case);
  `retrieved` (the top 3 entry ids, best first, possibly fewer); `contexts` (the text of
  each retrieved entry, `library.entry_text`, same order); `reference_contexts` (the text
  of each expected entry, `[]` for a no-fit case).

Numbers and the write-up come from `eval_d_metrics`.
"""

import hashlib
import json
import random
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from app_factory import caps as caps_mod
from app_factory import config, eval_c, eval_d_metrics, library, models, scripted
from app_factory.config import Settings
from app_factory.errors import CapReachedError
from app_factory.library import Entry, Library
from app_factory.types import ModelCallRecord

CASES_PATH = config.REPO_ROOT / "evals" / "d" / "cases.json"
EVAL_DIR = ("evals", "d")
"""`<data>/evals/d/<set-id>/`."""
SET_FILE = "set.json"
RESULTS_FILE = "results.jsonl"
CONTEXTS_FILE = "contexts.jsonl"
SUMMARY_FILE = "summary.json"
WRITE_UP_FILE = "write-up.md"
LIBRARY_FILE = "library.sqlite"
SCALES = (10, 50, 200)
"""The scale runs' library sizes (about; the largest takes the whole population)."""
SEED = 20261206
EXPECTED_SHARE = 0.6
"""A scale library holds at most this share of expected entries; past it, a seeded subset
of the cases is scored (so a small library is not made of right answers only)."""
OFFLINE_EMBEDDING_LABEL = "bag-of-words (scripted)"
EMBED_BATCH = 32
EMBED_ROLE = "eval-d"
ID_PATTERN = re.compile(r"[a-z0-9-]{1,40}")
IDEA_MAX = 2000
CASE_FIELDS = frozenset({"id", "idea", "expected", "note"})
RESULT_KEYS = (
    "scale",
    "size",
    "mode",
    "case_id",
    "group",
    "expected",
    "ranking",
    "hit",
    "rr",
    "first_rank",
)
CONTEXT_KEYS = (
    "set_id",
    "case_id",
    "group",
    "mode",
    "embedding",
    "question",
    "expected",
    "retrieved",
    "contexts",
    "reference_contexts",
)


class CasesError(ValueError):
    """The frozen files are missing, invalid, or not the locked ones. Names the case id or
    file and the field, never case text."""


class SetRefusedError(RuntimeError):
    """A set that must not start (live mode, the spend stop, an unknown set)."""


@dataclass(frozen=True)
class Case:
    id: str
    idea: str
    expected: tuple[str, ...]
    note: str = ""

    @property
    def group(self) -> str:
        return eval_d_metrics.group_of(self.note)


@dataclass(frozen=True)
class Frozen:
    cases: list[Case]
    demo: list[Entry]
    distractors: list[Entry]
    lock: str


Embed = Callable[[list[str]], list[list[float]]]


# --- the frozen files ---


def distractors_path(cases_path: Path) -> Path:
    return cases_path.parent / "distractors.json"


def lock_path(cases_path: Path) -> Path:
    """`cases.lock` beside the case file."""
    return cases_path.parent / "cases.lock"


def _canonical(data: Any) -> bytes:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode(
        "utf-8"
    )


def _parse(text: str, what: str) -> Any:
    try:
        return json.loads(text)
    except ValueError:
        raise CasesError(f"{what}: not valid JSON") from None


def _read(path: Path, what: str) -> Any:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise CasesError(f"{what}: cannot read the file ({type(exc).__name__})") from None
    return _parse(text, what)


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", name)[:60]


def _entry(raw: Any, where: str, source: str | None = None) -> Entry:
    if not isinstance(raw, dict):
        raise CasesError(f"{where}: not an object")
    data = {**raw, "source": source} if source else raw
    try:
        return Entry.model_validate(data)
    except ValidationError as exc:
        fields = sorted({".".join(str(p) for p in e["loc"]) for e in exc.errors()})
        raise CasesError(f"{where}: invalid entry ({', '.join(fields)})") from None


def _case(index: int, raw: Any, seen: set[str], known: set[str]) -> Case:
    if not isinstance(raw, dict):
        raise CasesError(f"cases[{index}]: not an object")
    cid = raw.get("id")
    if not isinstance(cid, str) or not ID_PATTERN.fullmatch(cid):
        raise CasesError(f"cases[{index}]: id: must match [a-z0-9-]{{1,40}}")
    if cid in seen:
        raise CasesError(f"case {cid}: id: duplicate")
    seen.add(cid)
    fields = set(raw)
    if fields - CASE_FIELDS or {"id", "idea", "expected"} - fields:
        raise CasesError(f"case {cid}: fields must be id, idea, expected and note")
    idea = raw["idea"]
    if not isinstance(idea, str) or not 1 <= len(idea) <= IDEA_MAX:
        raise CasesError(f"case {cid}: idea: text of 1-{IDEA_MAX} characters")
    expected = raw["expected"]
    if not isinstance(expected, list) or not all(isinstance(e, str) for e in expected):
        raise CasesError(f"case {cid}: expected: a list of entry ids")
    if len(set(expected)) != len(expected) or not set(expected) <= known:
        raise CasesError(f"case {cid}: expected: unknown or repeated entry id")
    note = raw.get("note", "")
    if not isinstance(note, str):
        raise CasesError(f"case {cid}: note: text")
    return Case(id=cid, idea=idea, expected=tuple(expected), note=note)


def lock_hash(cases: Any, distractors: Any, demo: Mapping[str, Any]) -> str:
    """sha256 over the canonical cases, distractors and each demo file (by name)."""
    h = hashlib.sha256()
    h.update(b"cases.json\0" + _canonical(cases))
    h.update(b"\0distractors.json\0" + _canonical(distractors))
    for name in sorted(demo):
        h.update(b"\0library_demo/" + name.encode("utf-8") + b"\0" + _canonical(demo[name]))
    return h.hexdigest()


def load(
    cases_path: Path, *, demo: Mapping[str, str] | None = None, require_lock: bool = True
) -> Frozen:
    """Cases, demo entries, distractors and the lock hash. `demo` (name -> JSON text)
    defaults to the packaged `library_demo/*.json`. Refuses (`CasesError`) invalid files,
    an expected id that is in neither the demo entries nor the distractors, a distractor
    whose id is taken, and, with `require_lock`, a missing lock or a hash that differs."""
    files = library.demo_files() if demo is None else demo
    if not files:
        raise CasesError("library_demo: no demo entries")
    demo_raw = {name: _parse(text, f"library_demo/{_safe(name)}") for name, text in files.items()}
    demo_entries = [
        _entry(demo_raw[name], f"library_demo/{_safe(name)}", "demo") for name in sorted(demo_raw)
    ]
    dist_raw = _read(distractors_path(cases_path), "distractors")
    if not isinstance(dist_raw, list):
        raise CasesError("distractors: the file must be a list")
    distractors = [_entry(raw, f"distractors[{i}]") for i, raw in enumerate(dist_raw)]
    ids = [e.id for e in demo_entries] + [e.id for e in distractors]
    if len(set(ids)) != len(ids):
        raise CasesError("library: an entry id is used twice")
    cases_raw = _read(cases_path, "cases")
    if not isinstance(cases_raw, list) or not cases_raw:
        raise CasesError("cases: a non-empty list is required")
    seen: set[str] = set()
    cases = [_case(i, raw, seen, set(ids)) for i, raw in enumerate(cases_raw)]
    digest = lock_hash(cases_raw, dist_raw, demo_raw)
    if require_lock:
        try:
            frozen = lock_path(cases_path).read_text(encoding="utf-8").strip()
        except OSError:
            raise CasesError("cases: no lock file (run `factory eval d freeze`)") from None
        if frozen != digest:
            raise CasesError(
                "cases: cases, distractors or demo entries differ from the lock (hash mismatch)"
            )
    return Frozen(cases=cases, demo=demo_entries, distractors=distractors, lock=digest)


def freeze(cases_path: Path, *, demo: Mapping[str, str] | None = None) -> str:
    """Validate (as `load` without the lock), write `cases.lock`, return the hash."""
    digest = load(cases_path, demo=demo, require_lock=False).lock
    lock_path(cases_path).write_text(digest + "\n", encoding="utf-8")
    return digest


# --- scale libraries ---


def scale_members(
    demo: Sequence[Entry],
    distractors: Sequence[Entry],
    cases: Sequence[Case],
    size: int,
    seed: int,
) -> tuple[list[str], list[str]]:
    """(entry ids sorted, case ids in file order) of the library of about `size` entries.

    The whole population when `size` reaches it. Otherwise: when the expected entries of
    every case fit in `EXPECTED_SHARE` of `size`, every case is scored; else cases are
    taken in a seeded order while their expected entries still fit. No-fit cases are
    always scored. The library is those expected entries plus a seeded sample of the
    rest (demo entries and distractors alike)."""
    population = sorted({e.id for e in [*demo, *distractors]})
    if size >= len(population):
        return population, [c.id for c in cases]
    rng = random.Random(seed * 1000 + size)
    cap = int(size * EXPECTED_SHARE)
    scorable = [c for c in cases if c.expected]
    needed_all = {e for c in scorable for e in c.expected}
    if len(needed_all) <= cap:
        chosen = {c.id for c in scorable}
        needed = needed_all
    else:
        order = sorted(scorable, key=lambda c: c.id)
        rng.shuffle(order)
        chosen, needed = set(), set()
        for c in order:
            union = needed | set(c.expected)
            if len(union) <= cap:
                chosen.add(c.id)
                needed = union
    rest = [eid for eid in population if eid not in needed]
    fill = rng.sample(rest, size - len(needed))
    case_ids = [c.id for c in cases if c.id in chosen or not c.expected]
    return sorted(needed | set(fill)), case_ids


# --- embeddings ---


def _offline_embed(texts: list[str]) -> list[list[float]]:
    return [scripted.scripted_vector(t) for t in texts]


class _SpendSink:
    """A `types.CallSink` for a live set's embedding calls: no record, a spend stop (an
    unknown cost counts at the worst case, hard rule 7)."""

    def __init__(self, stop: float | None) -> None:
        self.stop = stop
        self.calls: list[ModelCallRecord] = []

    @property
    def spent(self) -> float:
        return sum(
            caps_mod.UNKNOWN_CALL_WORST_USD if c.cost_usd is None else c.cost_usd
            for c in self.calls
        )

    def budget(self) -> str | None:
        if self.stop is not None and self.spent >= self.stop:
            return "cap:cost"
        return None

    def book(self, call: ModelCallRecord) -> None:
        self.calls.append(call)


def _live_embedder(
    settings: Settings, spend_stop: float | None
) -> tuple[Embed, str, dict[str, Any], _SpendSink]:  # live only
    """(embed, model id, server facts, sink) through `models.embed` on the configured
    server. Never run by a test."""
    eval_c.check_server(settings, spend_stop)
    server = config.current_model_server(settings)[0]
    embedder = models.LiveEmbedder(
        settings.env_file, settings.embedding_model, model_local=settings.model_local
    )
    sink = _SpendSink(spend_stop)

    def embed(texts: list[str]) -> list[list[float]]:
        return embedder(texts, server=server.to_dict(), role=EMBED_ROLE, sink=sink)

    facts = {"server": server.server, "local": server.local}
    return embed, settings.embedding_model, facts, sink


def _embed_all(embed: Embed, texts: list[str]) -> list[list[float]]:
    out: list[list[float]] = []
    for i in range(0, len(texts), EMBED_BATCH):
        out.extend(embed(texts[i : i + EMBED_BATCH]))
    return out


# --- a set ---


def set_dir(settings: Settings, set_id: str) -> Path:
    """`<data>/evals/d/<set-id>`."""
    return settings.data_dir.joinpath(*EVAL_DIR, set_id)


def _new_set_id(settings: Settings, kind: str, lock: str) -> str:
    """`<YYYYMMDD-HHMM>-<offline|live>-<lock[:8]>` (UTC); `-2`, `-3` ... on a clash."""
    base = f"{datetime.now(UTC):%Y%m%d-%H%M}-{kind}-{lock[:8]}"
    set_id, n = base, 1
    while set_dir(settings, set_id).exists():
        n += 1
        set_id = f"{base}-{n}"
    return set_id


def _write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _write_lines(path: Path, lines: Sequence[dict[str, Any]]) -> None:
    text = "".join(json.dumps(x, ensure_ascii=False) + "\n" for x in lines)
    path.write_text(text, encoding="utf-8")


def _build(path: Path, entries: Sequence[Entry], vectors: Mapping[str, list[float]], model: str
           ) -> Library:  # fmt: skip
    lib = Library(path)
    for entry in entries:
        lib.add(entry)
        lib.set_vector(entry.id, model, vectors[entry.id])
    return lib


def _search(lib: Library, case: Case, mode: str, qvec: list[float], model: str) -> list[str]:
    hits = lib.search(
        case.idea,
        k=eval_d_metrics.RANK_DEPTH,
        mode=mode,  # type: ignore[arg-type]
        vector=None if mode == "keyword" else qvec,
        model=None if mode == "keyword" else model,
        min_score=library.min_score_for(model),
    )
    return [h.id for h in hits]


def run_set(
    settings: Settings,
    cases_path: Path,
    *,
    demo: Mapping[str, str] | None = None,
    live: bool = False,
    spend_stop: float | None = None,
    scales: Sequence[int] | None = None,
) -> Path:
    """Run a set: build its libraries, search every case in every mode, write the results,
    the contexts, the summary and the write-up. Returns the set folder."""
    frozen = load(cases_path, demo=demo)
    sizes = tuple(SCALES if scales is None else scales)
    sink: _SpendSink | None = None
    if live:
        if settings.mode != "live":
            raise SetRefusedError("a live set needs FACTORY_MODE=live")
        embed, model, server, sink = _live_embedder(settings, spend_stop)
        label = f"{model} ({server['server']})"
    else:
        embed, model = _offline_embed, scripted.SCRIPTED_EMBEDDING_MODEL
        server = {"server": "scripted", "local": True}
        label = OFFLINE_EMBEDDING_LABEL
    kind = "live" if live else "offline"
    set_id = _new_set_id(settings, kind, frozen.lock)
    folder = set_dir(settings, set_id)
    folder.mkdir(parents=True)
    commit, clean = eval_c.engine_commit()
    population = [*frozen.demo, *frozen.distractors]
    members: dict[str, dict[str, Any]] = {}
    for size in sizes:
        entry_ids, case_ids = scale_members(
            frozen.demo, frozen.distractors, frozen.cases, size, SEED
        )
        scorable = [c.id for c in frozen.cases if c.expected]
        members[str(size)] = {
            "entries": entry_ids,
            "cases": case_ids,
            "cases_left_out": len([c for c in scorable if c not in case_ids]),
        }
    facts: dict[str, Any] = {
        "set_id": set_id,
        "kind": kind,
        "lock": frozen.lock,
        "engine_commit": commit,
        "engine_clean": clean,
        "embedding": label,
        "embedding_model": model,
        "server": server.get("server"),
        "local": server.get("local"),
        "seed": SEED,
        "expected_share": EXPECTED_SHARE,
        "started_at": datetime.now(UTC).isoformat(timespec="seconds").replace("+00:00", "Z"),
        "cases": len(frozen.cases),
        "demo_entries": len(frozen.demo),
        "distractor_entries": len(frozen.distractors),
        "scales": members,
    }
    _write_json(folder / SET_FILE, facts)
    try:
        texts = [library.entry_text(e) for e in population]
        vectors = dict(zip([e.id for e in population], _embed_all(embed, texts), strict=True))
        qvecs = dict(
            zip(
                [c.id for c in frozen.cases],
                _embed_all(embed, [c.idea for c in frozen.cases]),
                strict=True,
            )
        )
    except CapReachedError:  # live only
        raise SetRefusedError("the spend stop was reached while embedding") from None
    by_id = {e.id: e for e in population}
    libraries: list[tuple[str, Path, list[Entry], list[Case]]] = [
        (eval_d_metrics.HEADLINE, folder / LIBRARY_FILE, frozen.demo, frozen.cases)
    ]
    for name, m in members.items():
        cases = [c for c in frozen.cases if c.id in m["cases"]]
        entries = [by_id[eid] for eid in m["entries"]]
        libraries.append((name, folder / f"scale-{name}" / LIBRARY_FILE, entries, cases))
    results: list[dict[str, Any]] = []
    contexts: list[dict[str, Any]] = []
    for name, path, entries, cases in libraries:
        lib = _build(path, entries, vectors, model)
        try:
            for mode in eval_d_metrics.MODES:
                for case in cases:
                    ranking = _search(lib, case, mode, qvecs[case.id], model)
                    results.append(
                        {
                            "scale": name,
                            "size": len(entries),
                            "mode": mode,
                            "case_id": case.id,
                            "group": case.group,
                            "expected": list(case.expected),
                            "ranking": ranking,
                            **eval_d_metrics.score(case.expected, ranking),
                        }
                    )
                    if name == eval_d_metrics.HEADLINE:
                        top = ranking[: eval_d_metrics.K]
                        contexts.append(
                            {
                                "set_id": set_id,
                                "case_id": case.id,
                                "group": case.group,
                                "mode": mode,
                                "embedding": label,
                                "question": case.idea,
                                "expected": list(case.expected),
                                "retrieved": top,
                                "contexts": [library.entry_text(by_id[e]) for e in top],
                                "reference_contexts": [
                                    library.entry_text(by_id[e]) for e in case.expected
                                ],
                            }
                        )
        finally:
            lib.close()
    _write_lines(folder / RESULTS_FILE, results)
    _write_lines(folder / CONTEXTS_FILE, contexts)
    if sink is not None:  # live only
        facts["spent_usd"] = round(sink.spent, 6)
        facts["calls"] = len(sink.calls)
        _write_json(folder / SET_FILE, facts)
    _summarize(folder, facts, results)
    return folder


def _summarize(folder: Path, facts: dict[str, Any], lines: list[dict[str, Any]]
               ) -> dict[str, Any]:  # fmt: skip
    summary = {
        "set_id": facts["set_id"],
        "lock": facts["lock"],
        "scales": eval_d_metrics.summarize(lines),
    }
    _write_json(folder / SUMMARY_FILE, summary)
    (folder / WRITE_UP_FILE).write_text(
        eval_d_metrics.write_up(facts, summary, lines), encoding="utf-8"
    )
    return summary


def _facts(settings: Settings, set_id: str) -> tuple[Path, dict[str, Any]]:
    folder = set_dir(settings, set_id)
    if not ID_PATTERN.fullmatch(set_id) or not (folder / SET_FILE).is_file():
        raise SetRefusedError("no such set")
    return folder, json.loads((folder / SET_FILE).read_text(encoding="utf-8"))


def _lines(folder: Path) -> list[dict[str, Any]]:
    path = folder / RESULTS_FILE
    if not path.is_file():
        raise SetRefusedError("no results for the set")
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]


def report(
    settings: Settings, set_id: str, cases_path: Path, *, demo: Mapping[str, str] | None = None
) -> dict[str, Any]:
    """Rewrite a set's `summary.json` and `write-up.md` from its results; the frozen files
    must still match the set's lock."""
    folder, facts = _facts(settings, set_id)
    if load(cases_path, demo=demo).lock != facts.get("lock"):
        raise SetRefusedError("the frozen files changed since the set ran (lock)")
    return _summarize(folder, facts, _lines(folder))


def regression_rows(settings: Settings, set_id: str) -> str:
    """The set's rows for a D table in `docs/evals/regression.md`, one per library and
    mode."""
    folder, facts = _facts(settings, set_id)
    path = folder / SUMMARY_FILE
    if not path.is_file():
        raise SetRefusedError("no summary for the set")
    summary = json.loads(path.read_text(encoding="utf-8"))
    return eval_d_metrics.regression_rows(facts, summary)
