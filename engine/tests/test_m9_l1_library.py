"""L1 (ADR-015 section 2): the library store.

Entries, an FTS5 index (porter unicode61) and vectors in `library.sqlite`; adding is
idempotent; query words are quoted and OR-joined, so a multi-word query finds an entry
holding one word and FTS5 syntax in text never reaches the query; keyword, embedding and
hybrid search with RRF k = 60 and ties by id (ported from Crypto-Shuttle, source named),
`exclude_app` applied before the top 20; only vectors of the current model count; an
entry without a vector is found by keyword only; demo entries are seeded once.
Offline: no model, the scripted embedder's vectors.
"""

import json
import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app_factory import library
from app_factory.library import Entry, Library
from app_factory.scripted import scripted_vector

MODEL = "scripted-blake2b-64"


def entry(eid: str, title: str, spec: str = "", *, app_id: str | None = None, **kw: Any) -> Entry:
    return Entry.model_validate(
        {
            "id": eid,
            "app_id": app_id,
            "kind": "new",
            "source": "demo" if eid.startswith("demo-") else "own",
            "title": title,
            "request": kw.pop("request", ""),
            "spec": spec,
            **kw,
        }
    )


@pytest.fixture
def lib(tmp_path: Path) -> Iterator[Library]:
    out = Library(tmp_path / "library.sqlite")
    yield out
    out.close()


# --- the store ---


def test_the_file_holds_entries_an_fts5_index_and_vectors(tmp_path: Path, lib: Library) -> None:
    assert lib.add(entry("demo-001", "Shopping list", "Add and tick off items."))
    lib.set_vector("demo-001", MODEL, [0.5, -0.25, 1.0])
    conn = sqlite3.connect(tmp_path / "library.sqlite")
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
        assert {"entries", "entries_fts", "vectors", "used"} <= tables
        sql = conn.execute("SELECT sql FROM sqlite_master WHERE name = 'entries_fts'").fetchone()[0]
        assert "fts5" in sql.lower() and "porter unicode61" in sql
        model, dims, blob = conn.execute(
            "SELECT model, dims, vector FROM vectors WHERE entry_id = 'demo-001'"
        ).fetchone()
        assert (model, dims, len(blob)) == (MODEL, 3, 12)  # float32
    finally:
        conn.close()
    assert lib.vector("demo-001", MODEL) == [0.5, -0.25, 1.0]


def test_adding_is_idempotent_by_id(lib: Library) -> None:
    assert lib.add(entry("r-1", "Shopping list", "items")) is True
    assert lib.add(entry("r-1", "Another title", "other")) is False
    assert lib.count() == 1
    got = lib.get("r-1")
    assert got is not None and got.title == "Shopping list"
    assert lib.keyword_ranking("shopping") == ["r-1"]
    assert lib.keyword_ranking("another") == []  # the FTS row was not added twice


def test_an_entry_round_trips_with_every_field(lib: Library) -> None:
    full = entry(
        "r-2",
        "Budget",
        "Track spending.",
        app_id="a-1",
        request="a budget app",
        said=["track spending"],
        implied=["totals per month"],
        criteria=["The page shows a total"],
        corrections=[{"correction": "bigger totals", "reason": "hard to read"}],
        rule_id="learned-001",
        wireframe="row 1: heading",
        files=["index.html"],
        commit="abc",
        delivered_at="2026-12-06T10:00:00+00:00",
    )
    lib.add(full)
    assert lib.get("r-2") == full
    assert lib.get("missing") is None


# --- keyword ranking ---


def test_query_words_are_quoted_and_or_joined() -> None:
    assert library.match_query("Shopping LIST, shopping!") == '"shopping" OR "list"'
    assert library.match_query("   ") == ""
    many = " ".join(f"w{i}" for i in range(100))
    assert library.match_query(many).count(" OR ") == library.MAX_WORDS - 1


def test_a_multi_word_query_finds_an_entry_holding_one_word(lib: Library) -> None:
    lib.add(entry("demo-001", "Shopping list", "Add items to buy."))
    lib.add(entry("demo-002", "Weather page", "Shows the forecast."))
    assert lib.keyword_ranking("a recipe planner with a shopping basket") == ["demo-001"]


def test_porter_stemming_matches_word_forms(lib: Library) -> None:
    lib.add(entry("demo-001", "Runner log", "Log your runs."))
    assert lib.keyword_ranking("running") == ["demo-001"]


@pytest.mark.parametrize(
    "query",
    [
        'title:secret OR "unbalanced',
        "NEAR(a b) AND NOT c*",
        "^start -minus {col} (paren",
        '"" OR ""',
    ],
)
def test_fts5_syntax_in_text_never_reaches_the_query(lib: Library, query: str) -> None:
    lib.add(entry("demo-001", "Secret near start", "a b c col paren minus unbalanced"))
    found = lib.keyword_ranking(query)  # no sqlite3.OperationalError
    assert found in ([], ["demo-001"])


def test_keyword_order_is_bm25_then_id(lib: Library) -> None:
    lib.add(entry("demo-003", "Notes", "todo"))
    lib.add(entry("demo-001", "Todo todo todo", "todo list todo"))
    lib.add(entry("demo-002", "Notes", "todo"))
    assert lib.keyword_ranking("todo") == ["demo-001", "demo-002", "demo-003"]


def test_keyword_ranking_keeps_the_top_20(lib: Library) -> None:
    for i in range(25):
        lib.add(entry(f"demo-{i:03d}", "Todo", "todo"))
    assert len(lib.keyword_ranking("todo")) == library.TOP_N == 20


def test_exclude_app_applies_before_the_top_20(lib: Library) -> None:
    for i in range(25):  # the same app's entries rank first
        lib.add(entry(f"r-{i:03d}", "Todo todo todo", "todo todo", app_id="a-same"))
    lib.add(entry("demo-900", "Todo", "a list"))
    lib.add(entry("r-other", "Todo", "a list", app_id="a-other"))
    found = lib.keyword_ranking("todo", exclude_app="a-same")
    assert found == ["demo-900", "r-other"]
    vec = scripted_vector("todo")
    for e in ("r-000", "demo-900", "r-other"):
        lib.set_vector(e, MODEL, vec)
    assert lib.embedding_ranking(vec, MODEL, exclude_app="a-same") == ["demo-900", "r-other"]
    hits = lib.search("todo", k=3, exclude_app="a-same", vector=vec, model=MODEL)
    assert [h.id for h in hits] == ["demo-900", "r-other"]


# --- embedding ranking ---


def test_embedding_ranking_is_cosine_then_id(lib: Library) -> None:
    lib.add(entry("demo-001", "a"))
    lib.add(entry("demo-002", "b"))
    lib.add(entry("demo-003", "c"))
    lib.set_vector("demo-001", MODEL, [1.0, 0.0])
    lib.set_vector("demo-002", MODEL, [0.0, 1.0])
    lib.set_vector("demo-003", MODEL, [2.0, 0.0])  # same direction as demo-001: a tie
    assert lib.embedding_ranking([1.0, 0.1], MODEL) == ["demo-001", "demo-003", "demo-002"]


def test_only_vectors_of_the_current_model_count(lib: Library) -> None:
    lib.add(entry("demo-001", "Shopping list"))
    lib.add(entry("demo-002", "Weather page"))
    lib.set_vector("demo-001", "other-model", [1.0, 0.0])
    lib.set_vector("demo-002", MODEL, [1.0, 0.0])
    assert lib.embedding_ranking([1.0, 0.0], MODEL) == ["demo-002"]
    assert lib.has_vector("demo-001", "other-model")
    assert not lib.has_vector("demo-001", MODEL)
    assert [e.id for e in lib.without_vector(MODEL)] == ["demo-001"]


def test_an_entry_without_a_vector_is_found_by_keyword_only(lib: Library) -> None:
    lib.add(entry("demo-001", "Shopping list", "items to buy"))
    lib.add(entry("demo-002", "Weather page", "forecast"))
    lib.set_vector("demo-002", MODEL, scripted_vector("weather page forecast"))
    hits = lib.search("shopping", k=3, vector=scripted_vector("shopping"), model=MODEL)
    by_id = {h.id: h for h in hits}
    assert by_id["demo-001"].keyword_rank == 1
    assert by_id["demo-001"].embedding_rank is None
    assert (
        lib.search("shopping", mode="embedding", vector=scripted_vector("x"), model=MODEL)[0].id
        == "demo-002"
    )


# --- fusion ---


def test_rrf_is_ported_with_k_60_and_ties_by_id() -> None:
    assert library.RRF_K == 60
    fused = library.rrf_fuse([["b", "a"], ["a", "b"]], 60)
    assert [i for i, _ in fused] == ["a", "b"]  # equal scores: by id
    assert fused[0][1] == pytest.approx(1 / 61 + 1 / 62)
    fused = library.rrf_fuse([["x", "y"], ["y"]], 60)
    assert [i for i, _ in fused] == ["y", "x"]
    source = Path(library.__file__).read_text(encoding="utf-8")
    assert "Crypto-Shuttle" in source and "src/crypto_shuttle/retrieval.py" in source


def test_hybrid_search_fuses_both_rankings(lib: Library) -> None:
    lib.add(entry("demo-001", "Shopping list", "groceries to buy"))
    lib.add(entry("demo-002", "Weather page", "forecast"))
    lib.add(entry("demo-003", "Shopping cart", "buy things"))
    for e in ("demo-001", "demo-002", "demo-003"):
        got = lib.get(e)
        assert got is not None
        lib.set_vector(e, MODEL, scripted_vector(library.entry_text(got)))
    vec = scripted_vector("shopping groceries")
    hits = lib.search("shopping groceries", k=3, vector=vec, model=MODEL)
    assert [h.rank for h in hits] == list(range(1, len(hits) + 1))
    assert hits[0].id == "demo-001"
    assert hits[0].keyword_rank == 1 and hits[0].embedding_rank == 1
    assert hits[0].score == pytest.approx(2 / 61)
    keyword = lib.search("shopping groceries", k=3, mode="keyword")
    assert all(h.embedding_rank is None for h in keyword)
    assert len(lib.search("shopping", k=1, vector=vec, model=MODEL)) == 1


def test_an_empty_query_or_library_finds_nothing(lib: Library) -> None:
    assert lib.search("anything") == []
    lib.add(entry("demo-001", "Shopping list"))
    assert lib.search("!!!") == []


# --- used rows ---


def test_used_rows_are_written_per_run_and_replaced(lib: Library) -> None:
    lib.add(entry("demo-001", "Shopping list", "items"))
    lib.add(entry("demo-002", "Shopping cart", "items"))
    hits = lib.search("shopping items", k=3, mode="keyword")
    lib.record_used("r-run", hits)
    lib.record_used("r-run", hits[:1])  # a rerun of plan replaces the rows
    assert lib.used("r-run") == [{"id": hits[0].id, "title": hits[0].title, "source": "demo"}]
    assert lib.used("r-none") == []


# --- demo seeding ---


def _demo(eid: str, title: str) -> str:
    return json.dumps(
        {
            "id": eid,
            "app_id": None,
            "kind": "new",
            "source": "demo",
            "title": title,
            "request": "an idea",
            "spec": "a spec",
            "said": ["one"],
            "implied": [],
            "criteria": ["The page shows a list"],
            "corrections": [{"correction": "c", "reason": "r"}],
            "rule_id": None,
            "wireframe": None,
            "files": ["index.html"],
            "commit": None,
            "delivered_at": "2026-12-06",
        }
    )


def test_demo_entries_are_seeded_once(lib: Library) -> None:
    files = {"demo-001.json": _demo("demo-001", "Shopping list")}
    assert lib.seed_demo(files) == 1
    assert lib.count() == 1
    more = {**files, "demo-002.json": _demo("demo-002", "Weather")}
    assert lib.seed_demo(more) == 0  # once seeded, never again
    assert lib.count() == 1
    got = lib.get("demo-001")
    assert got is not None and got.source == "demo"


def test_seeding_tolerates_no_files_and_skips_a_bad_one(lib: Library) -> None:
    assert lib.seed_demo({}) == 0
    assert lib.seed_demo({"bad.json": "{not json", "x.json": _demo("demo-002", "W")}) == 1
    assert lib.count() == 1


def test_demo_files_tolerate_a_missing_package_folder(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(library, "DEMO_PACKAGE", "no_such_folder_here")
    assert library.demo_files() == {}


def test_the_library_file_is_in_the_data_folder(tmp_path: Path) -> None:
    from app_factory.config import Settings

    settings = Settings.for_data_dir(tmp_path / "data")
    assert settings.library_path == tmp_path / "data" / "library.sqlite"


# --- failed embedding attempts (review finding 1) ---


def test_failed_attempts_are_counted_per_model_and_hide_an_entry(lib: Library) -> None:
    lib.add(entry("r-1", "One"))
    lib.add(entry("demo-001", "Demo"))
    assert lib.embed_failures("r-1", "m") == 0
    for n in (1, 2, 3):
        assert lib.embed_failed("r-1", "m") == n
    assert [e.id for e in lib.without_vector("m", source="own")] == ["r-1"]
    assert lib.without_vector("m", source="own", max_failures=library.EMBED_TRIES) == []
    assert [e.id for e in lib.without_vector("other", source="own", max_failures=3)] == ["r-1"]
    assert [e.id for e in lib.without_vector("m", source="demo")] == ["demo-001"]
    lib.give_up("demo-001", "m")
    assert lib.embed_failures("demo-001", "m") == library.EMBED_TRIES


def test_the_attempts_table_is_added_to_an_existing_file(tmp_path: Path) -> None:
    path = tmp_path / "library.sqlite"
    first = Library(path)
    first.add(entry("r-1", "One"))
    first.close()
    conn = sqlite3.connect(path)
    conn.execute("DROP TABLE embed_attempts")  # a file written before the table existed
    conn.commit()
    conn.close()
    again = Library(path)
    try:
        assert again.get("r-1") is not None
        assert again.embed_failed("r-1", "m") == 1
    finally:
        again.close()
