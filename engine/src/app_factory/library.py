"""The library of past builds (ADR-015 sections 1, 2, 4).

One entry per delivered run (and the demo entries shipped as package data), in its own
SQLite file `<data>/library.sqlite`, never in the repository (hard rule 10):

- `entries`: the entry as JSON, with `id`, `source` and `app_id` as columns;
- `entries_fts`: an FTS5 index over title, request, spec, said, implied, criteria and
  corrections, `tokenize='porter unicode61'`;
- `vectors (entry_id, model, dims, vector)`: little-endian float32, one row per model;
- `used (run_id, entry_id, rank, keyword_rank, embedding_rank)`: the precedents each run's
  plan used (the app view's `runs[i].precedents`);
- `meta`: `demo_seeded` once the demo entries were added;
- `embed_attempts (entry_id, model, failures)`: failed embedding attempts, so the start
  sweep stops after `EMBED_TRIES`;
- `rule_vectors (text_hash, model, dims, vector)`: the search's rule vectors (M26), one per
  rule text and model.

Search is hybrid: an FTS5 keyword ranking (bm25) and a cosine ranking over the vectors of
the current embedding model, each its top 20, fused with reciprocal rank fusion. Entry text
is data (hard rule 6): no FTS5 syntax ever comes from it, every query word is quoted.

This module makes no model call; the engine embeds (`models.embed`) and hands vectors in.
"""

import json
import logging
import math
import re
import sqlite3
import sys
import threading
from array import array
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, ValidationError

log = logging.getLogger(__name__)

LIBRARY_FILE = "library.sqlite"
DEMO_PACKAGE = "library_demo"
"""The package folder of the demo entries (`library_demo/*.json`), one entry per file."""
SPEC_CHARS = 4000
"""An entry keeps at most this much of the approved spec's text."""
FILES_MAX = 50
"""An entry keeps at most this many file names."""
TOP_N = 20
"""Each side of the hybrid search ranks at most this many entries before fusion."""
RRF_K = 60
MAX_WORDS = 64
"""At most this many distinct query words reach the FTS5 query."""
EMBED_TEXT_CHARS = 8000
"""The text embedded for an entry is cut to this length."""
EMBED_TRIES = 3
"""After this many failed embedding attempts for one model, an entry is no longer tried
(it stays keyword-only), so a failing remote server cannot book a call on every start."""

RULE_HASH_CHUNK = 500
"""At most this many rule text hashes per `IN (...)` read (SQLite's variable limit)."""

SearchMode = Literal["hybrid", "keyword", "embedding"]


class Correction(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    correction: str
    reason: str = ""


class Entry(BaseModel):
    """One library entry (ADR-015 section 1). Every text field is data (hard rule 6)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    """The run id, or `demo-NNN`."""
    app_id: str | None = None
    kind: str = "new"
    source: Literal["own", "demo"]
    title: str
    request: str = ""
    spec: str = ""
    said: list[str] = []
    implied: list[str] = []
    criteria: list[str] = []
    """The criteria's `says` lines."""
    corrections: list[Correction] = []
    rule_id: str | None = None
    """The id of the rule learn proposed from the run, if any; never its text."""
    wireframe: str | None = None
    """The approved layout's `wireframe.describe` text, or None."""
    files: list[str] = []
    commit: str | None = None
    delivered_at: str | None = None


@dataclass(frozen=True)
class Hit:
    """One search result: `rank` from 1 after fusion; each side's rank, or None when the
    entry was not in that side's top 20."""

    id: str
    title: str
    source: str
    rank: int
    keyword_rank: int | None
    embedding_rank: int | None
    score: float

    def to_plan(self) -> dict[str, Any]:
        """What `plan.precedents` keeps: ids, title, source and ranks, no text."""
        return {
            "id": self.id,
            "title": self.title,
            "source": self.source,
            "rank": self.rank,
            "keyword_rank": self.keyword_rank,
            "embedding_rank": self.embedding_rank,
        }


# --- text ---


_WORD = re.compile(r"\w+")


def query_words(text: str) -> list[str]:
    """The query's words: `\\w+`, lower-cased, first occurrence kept, at most
    `MAX_WORDS`."""
    out: list[str] = []
    seen: set[str] = set()
    for word in _WORD.findall(text.lower()):
        if word not in seen:
            seen.add(word)
            out.append(word)
            if len(out) >= MAX_WORDS:
                break
    return out


def match_query(text: str) -> str:
    """The FTS5 query for `text`: each word quoted, joined with ` OR ` (side by side they
    would be an AND). A word is `\\w+`, so it holds no quote and no FTS5 syntax. Empty
    when the text has no word."""
    return " OR ".join(f'"{w}"' for w in query_words(text))


def _lines(items: Sequence[str]) -> str:
    return "\n".join(items)


def _corrections_text(entry: Entry) -> str:
    return "\n".join(f"{c.correction} (because: {c.reason})" for c in entry.corrections)


def entry_text(entry: Entry) -> str:
    """What is embedded for an entry: the fields the keyword index holds, cut to
    `EMBED_TEXT_CHARS`."""
    parts = [
        entry.title,
        entry.request,
        entry.spec,
        _lines(entry.said),
        _lines(entry.implied),
        _lines(entry.criteria),
        _corrections_text(entry),
    ]
    return "\n\n".join(p for p in parts if p)[:EMBED_TEXT_CHARS]


# --- vectors ---


def pack(vector: Sequence[float]) -> bytes:
    """Little-endian float32 bytes (`array('f')`, byteswapped on a big-endian machine)."""
    data = array("f", (float(x) for x in vector))
    if sys.byteorder == "big":
        data.byteswap()
    return data.tobytes()


def unpack(blob: bytes) -> list[float]:
    data = array("f")
    data.frombytes(blob)
    if sys.byteorder == "big":
        data.byteswap()
    return list(data)


MIN_SCORES: dict[str, float] = {"openai/text-embedding-3-small": 0.45}
"""The cosine floor per embedding model (ADR-015 section 2a, question 88). 0.45 comes from
live evaluation D (set 20261206-1118): the expected entries scored 0.468 and up, the
nothing-fits cases 0.33-0.46. A floor only means something for the model it was measured
on, so other models have none."""


def min_score_for(model: str | None) -> float | None:
    """The cosine floor for `model`, or None (no floor)."""
    return MIN_SCORES.get(model) if model else None


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    """Cosine similarity in pure Python; 0.0 when either vector is zero or the lengths
    differ."""
    if len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


# Ported from Crypto-Shuttle src/crypto_shuttle/retrieval.py (rrf_fuse).
def rrf_fuse(rankings: list[list[str]], k: int) -> list[tuple[str, float]]:
    """Reciprocal rank fusion: each id scores the sum of 1 / (k + rank), rank from 1.

    Ties are broken by id, so the same rankings always fuse to the same order.
    """
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, entry_id in enumerate(ranking, start=1):
            scores[entry_id] = scores.get(entry_id, 0.0) + 1.0 / (k + rank)
    return sorted(scores.items(), key=lambda item: (-item[1], item[0]))


# --- demo entries ---


def demo_files() -> dict[str, str]:
    """The demo entry files shipped as package data: name -> text. A missing or empty
    folder gives {}."""
    try:
        folder = resources.files("app_factory") / DEMO_PACKAGE
        if not folder.is_dir():
            return {}
        return {
            f.name: f.read_text(encoding="utf-8")
            for f in sorted(folder.iterdir(), key=lambda f: f.name)
            if f.name.endswith(".json")
        }
    except (OSError, ModuleNotFoundError):
        return {}


# --- the store ---

_SCHEMA = """
CREATE TABLE IF NOT EXISTS entries (
    id TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    app_id TEXT,
    data TEXT NOT NULL
);
CREATE VIRTUAL TABLE IF NOT EXISTS entries_fts USING fts5(
    id UNINDEXED, title, request, spec, said, implied, criteria, corrections,
    tokenize='porter unicode61'
);
CREATE TABLE IF NOT EXISTS vectors (
    entry_id TEXT NOT NULL,
    model TEXT NOT NULL,
    dims INTEGER NOT NULL,
    vector BLOB NOT NULL,
    PRIMARY KEY (entry_id, model)
);
CREATE TABLE IF NOT EXISTS used (
    run_id TEXT NOT NULL,
    entry_id TEXT NOT NULL,
    rank INTEGER NOT NULL,
    keyword_rank INTEGER,
    embedding_rank INTEGER,
    PRIMARY KEY (run_id, entry_id)
);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS embed_attempts (
    entry_id TEXT NOT NULL,
    model TEXT NOT NULL,
    failures INTEGER NOT NULL,
    PRIMARY KEY (entry_id, model)
);
CREATE TABLE IF NOT EXISTS rule_vectors (
    text_hash TEXT NOT NULL,
    model TEXT NOT NULL,
    dims INTEGER NOT NULL,
    vector BLOB NOT NULL,
    PRIMARY KEY (text_hash, model)
)
"""
# `CREATE ... IF NOT EXISTS` throughout, so opening a file written before a table existed
# adds that table and touches nothing else.

_EXCLUDE = " AND e.app_id IS NOT ?"
"""`IS NOT`, so an entry with no app (a demo entry) is never excluded."""


class Library:
    """The library file. Thread-safe: one connection behind a lock."""

    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(path, check_same_thread=False, timeout=10)
        self._conn.row_factory = sqlite3.Row
        with self._tx() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            for statement in _SCHEMA.split(";"):
                if statement.strip():
                    conn.execute(statement)

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextmanager
    def _tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except BaseException:
                self._conn.rollback()
                raise

    def _read(self, sql: str, args: Sequence[Any] = ()) -> list[sqlite3.Row]:
        with self._lock:
            return list(self._conn.execute(sql, tuple(args)))

    # --- entries ---

    def add(self, entry: Entry) -> bool:
        """Add the entry and its index row; idempotent by id. True when it was new."""
        with self._tx() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO entries (id, source, app_id, data) VALUES (?, ?, ?, ?)",
                (entry.id, entry.source, entry.app_id, entry.model_dump_json()),
            )
            if cur.rowcount == 0:
                return False
            conn.execute(
                "INSERT INTO entries_fts (id, title, request, spec, said, implied, criteria,"
                " corrections) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    entry.id,
                    entry.title,
                    entry.request,
                    entry.spec,
                    _lines(entry.said),
                    _lines(entry.implied),
                    _lines(entry.criteria),
                    _corrections_text(entry),
                ),
            )
            return True

    def get(self, entry_id: str) -> Entry | None:
        rows = self._read("SELECT data FROM entries WHERE id = ?", (entry_id,))
        return Entry.model_validate_json(rows[0]["data"]) if rows else None

    def count(self) -> int:
        return int(self._read("SELECT COUNT(*) AS n FROM entries")[0]["n"])

    # --- vectors ---

    def set_vector(self, entry_id: str, model: str, vector: Sequence[float]) -> None:
        with self._tx() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO vectors (entry_id, model, dims, vector)"
                " VALUES (?, ?, ?, ?)",
                (entry_id, model, len(vector), pack(vector)),
            )

    def vector(self, entry_id: str, model: str) -> list[float] | None:
        rows = self._read(
            "SELECT vector FROM vectors WHERE entry_id = ? AND model = ?", (entry_id, model)
        )
        return unpack(rows[0]["vector"]) if rows else None

    def has_vector(self, entry_id: str, model: str) -> bool:
        return self.vector(entry_id, model) is not None

    def without_vector(
        self,
        model: str,
        limit: int | None = None,
        *,
        source: str | None = None,
        max_failures: int | None = None,
    ) -> list[Entry]:
        """Entries with no vector for `model`, by id (at most `limit`); only of `source`
        when given; with `max_failures`, only those with fewer failed attempts for
        `model`."""
        sql = (
            "SELECT data FROM entries e WHERE NOT EXISTS (SELECT 1 FROM vectors v"
            " WHERE v.entry_id = e.id AND v.model = ?)"
        )
        args: list[Any] = [model]
        if source is not None:
            sql += " AND e.source = ?"
            args.append(source)
        if max_failures is not None:
            sql += (
                " AND NOT EXISTS (SELECT 1 FROM embed_attempts a WHERE a.entry_id = e.id"
                " AND a.model = ? AND a.failures >= ?)"
            )
            args += [model, max_failures]
        sql += " ORDER BY e.id"
        if limit is not None:
            sql += " LIMIT ?"
            args.append(limit)
        return [Entry.model_validate_json(r["data"]) for r in self._read(sql, args)]

    # --- rule vectors (M26, ADR-027 section 2): the search's cache, keyed by the rule
    # text's hash and the model, so each rule text is embedded once per model ---

    def rule_vectors(self, hashes: Sequence[str], model: str) -> dict[str, list[float]]:
        """The cached vectors of `hashes` for `model`: hash -> vector. Only those rows are
        read (`IN`, in chunks of `RULE_HASH_CHUNK`), never stale ones."""
        wanted = list(dict.fromkeys(hashes))
        out: dict[str, list[float]] = {}
        for i in range(0, len(wanted), RULE_HASH_CHUNK):
            chunk = wanted[i : i + RULE_HASH_CHUNK]
            marks = ", ".join("?" * len(chunk))
            rows = self._read(
                "SELECT text_hash, vector FROM rule_vectors"
                f" WHERE model = ? AND text_hash IN ({marks})",
                [model, *chunk],
            )
            out.update({str(r["text_hash"]): unpack(r["vector"]) for r in rows})
        return out

    def set_rule_vectors(self, model: str, vectors: Mapping[str, Sequence[float]]) -> None:
        with self._tx() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO rule_vectors (text_hash, model, dims, vector)"
                " VALUES (?, ?, ?, ?)",
                [(h, model, len(v), pack(v)) for h, v in vectors.items()],
            )

    # --- failed embedding attempts ---

    def embed_failures(self, entry_id: str, model: str) -> int:
        rows = self._read(
            "SELECT failures FROM embed_attempts WHERE entry_id = ? AND model = ?",
            (entry_id, model),
        )
        return int(rows[0]["failures"]) if rows else 0

    def embed_failed(self, entry_id: str, model: str) -> int:
        """Count one failed embedding attempt; returns the count."""
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO embed_attempts (entry_id, model, failures) VALUES (?, ?, 1)"
                " ON CONFLICT (entry_id, model) DO UPDATE SET failures = failures + 1",
                (entry_id, model),
            )
        return self.embed_failures(entry_id, model)

    def give_up(self, entry_id: str, model: str) -> None:
        """No more attempts for `model` (its server can never embed it)."""
        with self._tx() as conn:
            conn.execute(
                "INSERT INTO embed_attempts (entry_id, model, failures) VALUES (?, ?, ?)"
                " ON CONFLICT (entry_id, model) DO UPDATE SET failures = MAX(failures,"
                " excluded.failures)",
                (entry_id, model, EMBED_TRIES),
            )

    # --- search ---

    def keyword_ranking(
        self, query: str, n: int = TOP_N, exclude_app: str | None = None
    ) -> list[str]:
        """The ids of the `n` entries FTS5 ranks best (`bm25` ascending, ties by id),
        entries of `exclude_app` left out before the top `n` is taken."""
        match = match_query(query)
        if not match:
            return []
        sql = (
            "SELECT f.id AS id FROM entries_fts f JOIN entries e ON e.id = f.id"
            " WHERE entries_fts MATCH ?"
        )
        args: list[Any] = [match]
        if exclude_app is not None:
            sql += _EXCLUDE
            args.append(exclude_app)
        sql += " ORDER BY bm25(entries_fts), f.id LIMIT ?"
        args.append(n)
        return [str(r["id"]) for r in self._read(sql, args)]

    def embedding_ranking(
        self,
        vector: Sequence[float],
        model: str,
        n: int = TOP_N,
        exclude_app: str | None = None,
    ) -> list[str]:
        """The ids of the `n` entries whose vector for `model` is nearest (cosine, ties by
        id); vectors of other models count as missing. `exclude_app` before the top `n`."""
        return [eid for _, eid in self._embedding_scored(vector, model, exclude_app)[:n]]

    def _embedding_scored(
        self, vector: Sequence[float], model: str, exclude_app: str | None
    ) -> list[tuple[float, str]]:
        """Every entry with a vector for `model`: (cosine, id), nearest first, ties by id."""
        sql = (
            "SELECT v.entry_id AS id, v.vector AS vector FROM vectors v"
            " JOIN entries e ON e.id = v.entry_id WHERE v.model = ?"
        )
        args: list[Any] = [model]
        if exclude_app is not None:
            sql += _EXCLUDE
            args.append(exclude_app)
        scored = [
            (-cosine(vector, unpack(r["vector"])), str(r["id"])) for r in self._read(sql, args)
        ]
        return [(-neg, eid) for neg, eid in sorted(scored)]

    # Adapted from Crypto-Shuttle src/crypto_shuttle/retrieval.py (hybrid_search). Deliberate
    # differences: keyword ranking by SQLite FTS5 with porter stemming instead of bm25s with
    # stopwords; whole entries, no chunking; `exclude_app` instead of a metadata filter.
    def search(
        self,
        query: str,
        k: int = 3,
        mode: SearchMode = "hybrid",
        exclude_app: str | None = None,
        *,
        vector: Sequence[float] | None = None,
        model: str | None = None,
        min_score: float | None = None,
    ) -> list[Hit]:
        """The top `k` entries for `query`: each side's top `TOP_N` (`exclude_app` applied
        first), fused by RRF with k = `RRF_K`, ties by id. Without `vector` (or `model`)
        the embedding side is empty, so the search is keyword only. With `min_score` and a
        vector, an entry whose cosine is below it leaves both sides before the top
        `TOP_N`; an entry with no vector for `model` stays (ADR-015 section 2a)."""
        keyword: list[str] = []
        embedding: list[str] = []
        if mode in ("hybrid", "keyword"):
            keyword = self.keyword_ranking(query, TOP_N, exclude_app)
        if mode in ("hybrid", "embedding") and vector is not None and model is not None:
            if min_score is None:
                embedding = self.embedding_ranking(vector, model, TOP_N, exclude_app)
            else:
                scored = self._embedding_scored(vector, model, exclude_app)
                below = {eid for cos, eid in scored if cos < min_score}
                embedding = [eid for cos, eid in scored if cos >= min_score][:TOP_N]
                if below and keyword:  # the keyword side's top 20 without them
                    wider = self.keyword_ranking(query, TOP_N + len(below), exclude_app)
                    keyword = [eid for eid in wider if eid not in below][:TOP_N]
        fused = rrf_fuse([keyword, embedding], RRF_K)[:k]
        hits: list[Hit] = []
        for rank, (eid, score) in enumerate(fused, start=1):
            entry = self.get(eid)
            if entry is None:
                continue
            hits.append(
                Hit(
                    id=eid,
                    title=entry.title,
                    source=entry.source,
                    rank=rank,
                    keyword_rank=keyword.index(eid) + 1 if eid in keyword else None,
                    embedding_rank=embedding.index(eid) + 1 if eid in embedding else None,
                    score=score,
                )
            )
        return hits

    # --- the precedents a run used ---

    def record_used(self, run_id: str, hits: Sequence[Hit]) -> None:
        """The run's `used` rows, replacing any earlier ones (a rerun of plan)."""
        with self._tx() as conn:
            conn.execute("DELETE FROM used WHERE run_id = ?", (run_id,))
            conn.executemany(
                "INSERT INTO used (run_id, entry_id, rank, keyword_rank, embedding_rank)"
                " VALUES (?, ?, ?, ?, ?)",
                [(run_id, h.id, h.rank, h.keyword_rank, h.embedding_rank) for h in hits],
            )

    def used(self, run_id: str) -> list[dict[str, Any]]:
        """The precedents the run's plan used, by rank: `id`, `title`, `source`."""
        rows = self._read(
            "SELECT u.entry_id AS id, e.data AS data FROM used u"
            " LEFT JOIN entries e ON e.id = u.entry_id WHERE u.run_id = ? ORDER BY u.rank",
            (run_id,),
        )
        out: list[dict[str, Any]] = []
        for r in rows:
            entry = Entry.model_validate_json(r["data"]) if r["data"] else None
            out.append(
                {
                    "id": str(r["id"]),
                    "title": entry.title if entry else "",
                    "source": entry.source if entry else "",
                }
            )
        return out

    # --- demo seeding ---

    def seed_demo(self, files: Mapping[str, str] | None = None) -> int:
        """Add the demo entries once (`files`: name -> JSON text; default `demo_files()`).
        Returns how many were added. Once a seed has added any, never again. A file that is
        not a valid entry is skipped and logged by name; no files: nothing, and a later
        start tries again."""
        if self._read("SELECT 1 FROM meta WHERE key = 'demo_seeded'"):
            return 0
        files = demo_files() if files is None else files
        added = 0
        found = 0
        for name, text in sorted(files.items()):
            try:
                data = json.loads(text)
                entry = Entry.model_validate({**data, "source": "demo"})
            except (ValueError, ValidationError, TypeError):
                log.warning("a demo library entry is not valid: %s", name)
                continue
            found += 1
            added += int(self.add(entry))
        if found:
            with self._tx() as conn:
                conn.execute("INSERT OR IGNORE INTO meta (key, value) VALUES ('demo_seeded', '1')")
        return added
