"""M26 Task 2 (ADR-027 section 2): search over apps and rules.

Q1: `GET /search/apps?q=` gives app ids best first: the library's hybrid search over
delivered apps' entries, fused with a keyword match over every app's title, request and
spec; without embeddings it is keywords only and says so (`mode`).
Q2: `GET /search/rules?q=&status=` does the same over the rulebook, rule vectors cached per
rule text and model in the library file; `status` filters.
Q3: an empty query gives everything in today's order; at most one embedding call per query,
booked through `models.embed`; no embedding call without embeddings; the query is data
(FTS5 syntax never errors), cut to 200 characters.

Offline: the scripted model, a controlled embedder through `models.embed`, no key.
"""

import dataclasses
import re
import sqlite3
from collections.abc import Iterator, Sequence
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app_factory import api, graph, library, models
from app_factory.config import Settings
from app_factory.cost import SCRIPTED_PREFIX
from app_factory.runner import Engine
from apps_helpers import deliver_new, harness, join
from fakes_api import AUTH, TOKEN

AXES = (("banana", "fruit"), ("car", "vehicle"))
"""Words that pull a text onto axis 0 or 1; a text with none lies on axis 2."""


def axis_vector(text: str) -> list[float]:
    found = re.findall(r"\w+", text.lower())
    vec = [float(sum(found.count(w) for w in words)) for words in AXES]
    return [*vec, 0.0 if any(vec) else 1.0]


@dataclasses.dataclass
class Controlled:
    """An embedder whose vectors follow `AXES`, every call through `models.embed` (budget
    check, deadline, booking) and recorded as (role, texts)."""

    model: str = f"{SCRIPTED_PREFIX}axis-3"
    calls: list[tuple[str, tuple[str, ...]]] = dataclasses.field(default_factory=list)

    @property
    def embeddings(self) -> "Controlled":
        return self

    def create(self, *, model: str, input: Sequence[str], **kwargs: Any) -> Any:
        del model, kwargs
        data = [SimpleNamespace(index=i, embedding=axis_vector(t)) for i, t in enumerate(input)]
        return SimpleNamespace(data=data, usage=None)

    def __call__(
        self, texts: Sequence[str], *, server: Any, role: str, sink: Any
    ) -> list[list[float]]:
        del server
        self.calls.append((role, tuple(texts)))
        return models.embed(
            texts, client=self, model=self.model, base_url=None, role=role, sink=sink
        )

    def search_calls(self) -> list[tuple[str, ...]]:
        return [texts for role, texts in self.calls if role == "search"]


@pytest.fixture(autouse=True)
def _no_demo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(library, "demo_files", lambda: {})


RULES = {
    "r-banana": ("approved", "layout", "Show the banana count first.", "Shoppers look for it."),
    "r-car": ("approved", "wording", "Name each vehicle by its plate.", "Plates are unique."),
    "r-fruit": ("proposed", None, "Group fruit by season.", "Seasons are how people shop."),
}


def write_rule(
    folder: Path, rule_id: str, status: str, scope: str | None, principle: str, reason: str
) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{rule_id}.md").write_text(
        "---\n"
        f"id: {rule_id}\n"
        f"principle: {principle}\n"
        f"reason: {reason}\n"
        "example: null\n"
        "counter_example: null\n"
        "applies_when: null\n"
        f"scope: {scope or 'null'}\n"
        "checkable_from: diff\n"
        "check: null\n"
        "priority_note: null\n"
        f"status: {status}\n"
        "source: {from: demo, date: 2026-12-04, kind: recorded}\n"
        "---\n"
    )


@dataclasses.dataclass
class World:
    engine: Engine
    emb: Controlled | None
    apps: dict[str, str]
    """Idea word -> app id."""

    def client(self) -> TestClient:
        return TestClient(
            api.create_app(self.engine, self.engine.record, TOKEN, graph.graph_description())
        )

    def get(self, path: str, **params: str) -> dict[str, Any]:
        resp = self.client().get(path, params=params, headers=AUTH)
        assert resp.status_code == 200, resp.text
        return resp.json()


def _world(settings: Settings, emb: Controlled | None, monkeypatch: pytest.MonkeyPatch) -> World:
    for rule_id, (status, scope, principle, reason) in RULES.items():
        write_rule(settings.rulebook_dir, rule_id, status, scope, principle, reason)
    if emb is not None:
        real_init = Engine.__init__

        def init(self: Engine, s: Settings, **kw: Any) -> None:
            kw.setdefault("embedder", emb)
            real_init(self, s, **kw)

        monkeypatch.setattr(Engine, "__init__", init)
    h = harness(settings)
    eng = h.engine
    apps: dict[str, str] = {}
    for word in ("banana", "car"):
        apps[word], _ = deliver_new(eng, f"a {word} stand for the market")
    run_id = eng.start("a fruit diary for the kitchen")  # stops at the spec: not delivered
    app_id = eng.record.app_of(run_id)
    assert app_id is not None
    apps["fruit"] = app_id
    join(eng)
    return World(eng, emb, apps)


@pytest.fixture
def hybrid(tmp_settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[World]:
    w = _world(dataclasses.replace(tmp_settings, precedents=True), Controlled(), monkeypatch)
    yield w
    w.engine.close()


@pytest.fixture
def keyword(tmp_settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[World]:
    w = _world(dataclasses.replace(tmp_settings, precedents=False), None, monkeypatch)
    yield w
    w.engine.close()


def _search_calls_booked(settings: Settings) -> int:
    conn = sqlite3.connect(settings.record_path)
    try:
        return int(
            conn.execute("SELECT COUNT(*) FROM model_calls WHERE role = 'search'").fetchone()[0]
        )
    finally:
        conn.close()


# --- Q1: apps ---


def test_q1_keyword_hits_every_app_case_insensitive_word_prefix(keyword: World) -> None:
    got = keyword.get("/search/apps", q="FRU")
    assert got == {"mode": "keyword", "ids": [keyword.apps["fruit"]]}
    got = keyword.get("/search/apps", q="market")
    assert sorted(got["ids"]) == sorted([keyword.apps["banana"], keyword.apps["car"]])
    assert keyword.get("/search/apps", q="zebra")["ids"] == []


def test_q1_apps_not_in_the_library_are_still_found(hybrid: World) -> None:
    lib = hybrid.engine.library
    assert lib is not None
    in_library = {e.app_id for e in (lib.get(r) for r in _entry_ids(lib)) if e is not None}
    assert hybrid.apps["fruit"] not in in_library
    assert hybrid.apps["fruit"] in hybrid.get("/search/apps", q="diary")["ids"]


def _entry_ids(lib: library.Library) -> list[str]:
    return [str(r["id"]) for r in lib._read("SELECT id FROM entries")]


def test_q1_hybrid_orders_by_both_sides_and_finds_by_meaning(hybrid: World) -> None:
    got = hybrid.get("/search/apps", q="banana fruit")
    assert got["mode"] == "hybrid"
    # banana: keyword and meaning; fruit diary: keyword only; car: neither
    assert got["ids"] == [hybrid.apps["banana"], hybrid.apps["fruit"]]
    got = hybrid.get("/search/apps", q="vehicle")  # no app says "vehicle"
    assert got == {"mode": "hybrid", "ids": [hybrid.apps["car"]]}


def test_q1_q3_one_embedding_call_per_query_booked(hybrid: World) -> None:
    assert hybrid.emb is not None
    before = len(hybrid.emb.search_calls())
    hybrid.get("/search/apps", q="banana")
    assert hybrid.emb.search_calls()[before:] == [("banana",)]
    assert _search_calls_booked(hybrid.engine.settings) == 1


def test_q1_q3_keyword_only_without_embeddings_and_no_call(keyword: World) -> None:
    assert keyword.get("/search/apps", q="banana")["mode"] == "keyword"
    assert keyword.get("/search/rules", q="banana")["mode"] == "keyword"
    assert _search_calls_booked(keyword.engine.settings) == 0


def _live_env(tmp_path: Path) -> dict[str, str]:
    return {
        "FACTORY_DATA_DIR": str(tmp_path / "data"),
        "FACTORY_ENV_FILE": str(tmp_path / "empty.env"),
        "FACTORY_MODE": "live",
        "FACTORY_MODEL_SERVER": "custom",
        "FACTORY_MODEL_BASE_URL": "http://192.168.1.50:4000/v1",
        "FACTORY_MODEL_BUILDER": "big",
        "FACTORY_MODEL_LIGHT": "small",
    }


def test_q1_q2_custom_server_without_embedding_model_is_keyword_with_no_request(
    tmp_path: Path,
) -> None:
    sent: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        sent.append(request)
        return httpx.Response(500)

    settings = dataclasses.replace(Settings.from_env(_live_env(tmp_path)), precedents=True)
    for rule_id, (status, scope, principle, reason) in RULES.items():
        write_rule(settings.rulebook_dir, rule_id, status, scope, principle, reason)
    eng = Engine(settings, http_transport=httpx.MockTransport(handle))
    try:
        join(eng)
        client = TestClient(api.create_app(eng, eng.record, TOKEN, graph.graph_description()))
        for path in ("/search/apps", "/search/rules"):
            for q in ("banana", ""):
                resp = client.get(path, params={"q": q}, headers=AUTH)
                assert resp.status_code == 200
                assert resp.json()["mode"] == "keyword"
        assert client.get("/search/rules", params={"q": "banana"}, headers=AUTH).json()["ids"] == [
            "r-banana"
        ]
        assert sent == []
        assert _search_calls_booked(settings) == 0
    finally:
        eng.close()


def test_q3_empty_query_is_every_app_in_todays_order_with_no_call(hybrid: World) -> None:
    assert hybrid.emb is not None
    order = [str(a["app_id"]) for a in hybrid.engine.apps()]
    for q in ("", "   \t"):
        got = hybrid.get("/search/apps", q=q)
        assert got["ids"] == order
        assert got["mode"] == "hybrid"
    assert hybrid.emb.search_calls() == []


# --- Q2: rules ---


def test_q2_rules_keyword_and_status_filter(keyword: World) -> None:
    assert keyword.get("/search/rules", q="plate") == {"mode": "keyword", "ids": ["r-car"]}
    assert keyword.get("/search/rules", q="season")["ids"] == ["r-fruit"]
    assert keyword.get("/search/rules", q="season", status="approved")["ids"] == []
    assert keyword.get("/search/rules", q="", status="proposed")["ids"] == ["r-fruit"]
    assert keyword.get("/search/rules", q="r-banana")["ids"][0] == "r-banana"


def test_q2_rules_hybrid_ordering(hybrid: World) -> None:
    got = hybrid.get("/search/rules", q="fruit")
    assert got["mode"] == "hybrid"
    # r-fruit: keyword and meaning; r-banana: meaning only (banana); r-car: neither
    assert got["ids"] == ["r-fruit", "r-banana"]
    assert hybrid.get("/search/rules", q="fruit", status="approved")["ids"] == ["r-banana"]


def test_q2_rule_vectors_are_cached_per_text_and_model(hybrid: World) -> None:
    assert hybrid.emb is not None
    hybrid.get("/search/rules", q="fruit")
    first = hybrid.emb.search_calls()
    assert len(first) == 1 and first[0][0] == "fruit" and len(first[0]) == 1 + len(RULES)
    hybrid.get("/search/rules", q="vehicle")
    assert hybrid.emb.search_calls()[1:] == [("vehicle",)]
    # an edited rule is embedded again, alone with the query
    write_rule(
        hybrid.engine.settings.rulebook_dir,
        "r-car",
        "approved",
        "wording",
        "Name each car by its plate.",
        "Plates are unique.",
    )
    hybrid.get("/search/rules", q="car")
    last = hybrid.emb.search_calls()[-1]
    assert last[0] == "car" and len(last) == 2 and "Name each car" in last[1]
    assert _search_calls_booked(hybrid.engine.settings) == 3


def test_q3_empty_rule_query_is_todays_order(hybrid: World) -> None:
    assert hybrid.emb is not None
    order = [str(r["id"]) for r in hybrid.engine.rules(None)]
    assert hybrid.get("/search/rules", q=" ")["ids"] == order
    assert hybrid.emb.search_calls() == []


def test_q2_a_bad_status_is_refused(keyword: World) -> None:
    resp = keyword.client().get("/search/rules", params={"q": "x", "status": "nope"}, headers=AUTH)
    assert resp.status_code == 422


# --- Q3: the query is data ---

TRICKY = ['"', "*", "NEAR(banana car)", "-banana", "banana OR", "'", "^car", "a:b", "(", "\x00"]


@pytest.mark.parametrize("path", ["/search/apps", "/search/rules"])
def test_q3_fts_syntax_never_errors(hybrid: World, path: str) -> None:
    client = hybrid.client()
    for q in TRICKY:
        resp = client.get(path, params={"q": q}, headers=AUTH)
        assert resp.status_code == 200, q
        assert isinstance(resp.json()["ids"], list)


def test_q3_the_query_is_cut_to_200_characters(hybrid: World) -> None:
    assert hybrid.emb is not None
    q = "x" * 199 + " banana"
    got = hybrid.get("/search/apps", q=q)
    assert hybrid.emb.search_calls()[-1] == (q[:200].strip(),)
    assert hybrid.apps["banana"] not in got["ids"]


def test_q3_search_needs_the_token(keyword: World) -> None:
    client = keyword.client()
    for path in ("/search/apps", "/search/rules"):
        assert client.get(path, params={"q": "banana"}).status_code == 401
        assert client.get(path, params={"q": "banana"}, headers=AUTH).status_code == 200


# --- review (Codex): search stays cheap when nothing changed ---


def test_perf_app_index_is_reused_until_the_record_changes(
    hybrid: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    eng = hybrid.engine
    reads: list[str] = []
    real_texts, real_state = eng.record.app_search_texts, eng.state

    def texts() -> Any:
        reads.append("texts")
        return real_texts()

    def state(run_id: str) -> Any:
        reads.append("state")
        return real_state(run_id)

    monkeypatch.setattr(eng.record, "app_search_texts", texts)
    monkeypatch.setattr(eng, "state", state)
    eng.search_apps("banana")
    assert reads  # the first query builds the index
    reads.clear()
    assert eng.search_apps("diary")["ids"] == [hybrid.apps["fruit"]]
    assert eng.search_apps("")["ids"] == [str(a["app_id"]) for a in eng.apps()]
    assert reads == []
    run_id = eng.start("a vehicle log")  # the record changes: the index is rebuilt
    new_app = eng.record.app_of(run_id)
    assert new_app is not None
    assert new_app in eng.search_apps("log")["ids"]
    assert "texts" in reads


@dataclasses.dataclass
class Slow(Controlled):
    """Blocks the first call that embeds rule texts until `release` is set."""

    entered: Any = dataclasses.field(default_factory=lambda: __import__("threading").Event())
    release: Any = dataclasses.field(default_factory=lambda: __import__("threading").Event())

    def __call__(
        self, texts: Sequence[str], *, server: Any, role: str, sink: Any
    ) -> list[list[float]]:
        if role == "search" and len(texts) > 1 and not self.entered.is_set():
            self.entered.set()
            assert self.release.wait(10)
        return super().__call__(texts, server=server, role=role, sink=sink)


def test_perf_overlapping_rule_searches_embed_the_rules_once(
    tmp_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    import threading
    import time

    emb = Slow()
    w = _world(dataclasses.replace(tmp_settings, precedents=True), emb, monkeypatch)
    try:
        results: dict[str, Any] = {}
        a = threading.Thread(target=lambda: results.update(a=w.engine.search_rules("fruit")))
        b = threading.Thread(target=lambda: results.update(b=w.engine.search_rules("vehicle")))
        a.start()
        assert emb.entered.wait(10)
        b.start()
        time.sleep(0.3)  # b reaches the embedding step while a is still in its call
        emb.release.set()
        a.join(10)
        b.join(10)
        calls = emb.search_calls()
        rule_texts = [t for call in calls for t in call[1:]]
        assert len(rule_texts) == len(RULES)
        assert sorted(len(c) for c in calls) == [1, 1 + len(RULES)]
        assert results["b"]["ids"] == ["r-car"]
    finally:
        w.engine.close()


def test_perf_a_warm_rule_search_parses_no_rule_file(
    hybrid: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app_factory import rulebook

    hybrid.engine.search_rules("fruit")
    loaded: list[Path] = []
    real = rulebook._load_file

    def load(path: Path) -> Any:
        loaded.append(path)
        return real(path)

    monkeypatch.setattr(rulebook, "_load_file", load)
    assert hybrid.engine.search_rules("vehicle")["ids"] == ["r-car"]
    assert loaded == []
    write_rule(
        hybrid.engine.settings.rulebook_dir,
        "r-car",
        "approved",
        "wording",
        "Name each lorry by its plate number.",
        "Plates are unique.",
    )
    assert hybrid.engine.search_rules("lorry")["ids"][0] == "r-car"
    assert loaded  # a changed file is read again


def test_perf_only_current_rule_vectors_are_read(tmp_path: Path) -> None:
    lib = library.Library(tmp_path / "lib.sqlite")
    try:
        lib.set_rule_vectors("m", {f"stale-{i}": [1.0, 0.0] for i in range(300)})
        lib.set_rule_vectors("m", {"current": [0.0, 1.0]})
        rows: list[int] = []
        real = lib._read

        def read(sql: str, args: Sequence[Any] = ()) -> Any:
            got = real(sql, args)
            rows.append(len(got))
            return got

        lib._read = read  # type: ignore[method-assign]
        assert lib.rule_vectors(["current", "absent"], "m") == {"current": [0.0, 1.0]}
        assert rows == [1]
        rows.clear()
        many = [f"stale-{i}" for i in range(0, 300, 2)] * 8  # several chunks' worth
        assert len(lib.rule_vectors(many, "m")) == 150
        assert sum(rows) == 150
    finally:
        lib.close()
