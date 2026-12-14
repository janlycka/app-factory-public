"""F1 (ADR-015 section 2a, question 88): a cosine floor under precedents.

An entry whose embedding is below the model's floor is dropped from both rankings before
fusion; an entry with no vector is kept; without a vector or a floor nothing changes.
Offline: hand-made vectors.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest

from app_factory import library
from app_factory.library import Entry, Library

MODEL = "openai/text-embedding-3-small"


def entry(eid: str, title: str) -> Entry:
    return Entry.model_validate(
        {"id": eid, "app_id": None, "kind": "new", "source": "own", "title": title,
         "request": "", "spec": ""}
    )  # fmt: skip


@pytest.fixture
def lib(tmp_path: Path) -> Iterator[Library]:
    out = Library(tmp_path / "library.sqlite")
    out.add(entry("a", "tea timer"))  # cosine 1.0 to the query
    out.add(entry("b", "tea shop map"))  # cosine 0.0: shares the word, far in meaning
    out.add(entry("c", "tea notes"))  # no vector: cannot be judged
    out.set_vector("a", MODEL, [1.0, 0.0])
    out.set_vector("b", MODEL, [0.0, 1.0])
    yield out
    out.close()


def ids(hits: list[library.Hit]) -> list[str]:
    return [h.id for h in hits]


def test_an_entry_below_the_floor_is_dropped_from_both_rankings(lib: Library) -> None:
    hits = lib.search("tea", k=3, vector=[1.0, 0.0], model=MODEL, min_score=0.45)
    assert "b" not in ids(hits)
    assert set(ids(hits)) == {"a", "c"}
    a = next(h for h in hits if h.id == "a")
    assert a.embedding_rank == 1 and a.keyword_rank is not None


def test_an_entry_without_a_vector_is_kept(lib: Library) -> None:
    hits = lib.search("notes", k=3, vector=[0.0, -1.0], model=MODEL, min_score=0.45)
    assert ids(hits) == ["c"]


def test_without_a_floor_or_a_vector_nothing_changes(lib: Library) -> None:
    plain = ids(lib.search("tea", k=3, vector=[1.0, 0.0], model=MODEL))
    assert set(plain) == {"a", "b", "c"}
    assert ids(lib.search("tea", k=3, vector=[1.0, 0.0], model=MODEL, min_score=None)) == plain
    keyword = ids(lib.search("tea", k=3, mode="keyword"))
    assert ids(lib.search("tea", k=3, mode="keyword", min_score=0.45)) == keyword


def test_the_floor_is_per_model() -> None:
    assert library.min_score_for(MODEL) == 0.45
    assert library.min_score_for("scripted-blake2b-64") is None
    assert library.min_score_for("openai/text-embedding-3-large") is None


def test_plan_and_evaluation_d_pass_the_floor() -> None:
    import inspect

    from app_factory import eval_d, nodes

    assert "min_score=min_score_for(" in inspect.getsource(nodes.find_precedents)
    assert "min_score=library.min_score_for(" in inspect.getsource(eval_d._search)
