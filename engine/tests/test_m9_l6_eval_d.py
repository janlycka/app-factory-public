"""M9 L6: evaluation D, the library's retrieval (ADR-015 section 6).

One lock over cases, distractors and the demo entries; each set builds its own library in
its set folder; hit rate at 3 and MRR per mode, scored by code; the scale runs; the
contexts file for the RAGAs step. All offline: the blake2b scripted embedder.
"""

import json
from pathlib import Path
from typing import Any

import pytest

from app_factory import cli, eval_d, eval_d_metrics, library
from app_factory.config import Settings
from app_factory.scripted import SCRIPTED_EMBEDDING_MODEL

# --- fixtures: a tiny hand-made library and cases ---


def _entry(eid: str, title: str, spec: str, **extra: Any) -> dict[str, Any]:
    return {"id": eid, "source": "demo", "title": title, "request": title, "spec": spec, **extra}


DEMO = {
    "demo-001.json": _entry(
        "demo-001", "Tea steeping timer", "Pick green or black tea and count down, then beep."
    ),
    "demo-002.json": _entry(
        "demo-002", "Plant watering tracker", "Which plant needs water today, ticked when done."
    ),
    "demo-003.json": _entry(
        "demo-003", "Trip cost splitter", "Split the costs of a trip between friends fairly."
    ),
    "demo-004.json": _entry(
        "demo-004", "Essay word counter", "Paste an essay and see the word count and reading time."
    ),
}
DISTRACTORS = [
    _entry(f"dist-{i:03d}", f"Distractor {i}", f"An unrelated app number {i} about stamps.")
    for i in range(1, 9)
]
CASES = [
    {
        "id": "d-01",
        "idea": "a tea timer that beeps",
        "expected": ["demo-001"],
        "note": "Easy: tea.",
    },
    {
        "id": "d-02",
        "idea": "split trip costs between friends",
        "expected": ["demo-003"],
        "note": "Near-neighbour: the splitter.",
    },
    {"id": "d-03", "idea": "draw a family tree", "expected": [], "note": "No fit: nothing."},
]


def _demo_files() -> dict[str, str]:
    return {name: json.dumps(data) for name, data in DEMO.items()}


@pytest.fixture
def cases_path(tmp_path: Path) -> Path:
    folder = tmp_path / "evals-d"
    folder.mkdir()
    path = folder / "cases.json"
    path.write_text(json.dumps(CASES), encoding="utf-8")
    (folder / "distractors.json").write_text(json.dumps(DISTRACTORS), encoding="utf-8")
    return path


@pytest.fixture
def frozen(cases_path: Path) -> Path:
    eval_d.freeze(cases_path, demo=_demo_files())
    return cases_path


# --- the lock ---


def test_freeze_writes_one_lock_and_load_accepts_it(frozen: Path) -> None:
    lock = eval_d.lock_path(frozen)
    assert lock.is_file()
    got = eval_d.load(frozen, demo=_demo_files())
    assert got.lock == lock.read_text(encoding="utf-8").strip()
    assert [c.id for c in got.cases] == ["d-01", "d-02", "d-03"]
    assert len(got.demo) == 4 and len(got.distractors) == 8


def test_no_lock_refuses(cases_path: Path) -> None:
    with pytest.raises(eval_d.CasesError, match="no lock"):
        eval_d.load(cases_path, demo=_demo_files())


def test_a_changed_case_file_refuses(frozen: Path) -> None:
    changed = [*CASES[:2], {**CASES[2], "idea": "draw a family tree, please"}]
    frozen.write_text(json.dumps(changed), encoding="utf-8")
    with pytest.raises(eval_d.CasesError, match="lock"):
        eval_d.load(frozen, demo=_demo_files())


def test_changed_distractors_refuse(frozen: Path) -> None:
    eval_d.distractors_path(frozen).write_text(json.dumps(DISTRACTORS[:-1]), encoding="utf-8")
    with pytest.raises(eval_d.CasesError, match="lock"):
        eval_d.load(frozen, demo=_demo_files())


def test_a_changed_demo_entry_refuses(frozen: Path) -> None:
    demo = _demo_files()
    demo["demo-004.json"] = json.dumps({**DEMO["demo-004.json"], "title": "Essay counter"})
    with pytest.raises(eval_d.CasesError, match="lock"):
        eval_d.load(frozen, demo=demo)
    extra = {**_demo_files(), "demo-005.json": json.dumps(_entry("demo-005", "New", "new"))}
    with pytest.raises(eval_d.CasesError, match="lock"):
        eval_d.load(frozen, demo=extra)


def test_a_run_refuses_when_the_lock_does_not_match(frozen: Path, tmp_settings: Settings) -> None:
    frozen.write_text(json.dumps(CASES[:2]), encoding="utf-8")
    with pytest.raises(eval_d.CasesError, match="lock"):
        eval_d.run_set(tmp_settings, frozen, demo=_demo_files(), scales=(4,))
    assert not tmp_settings.data_dir.joinpath(*eval_d.EVAL_DIR).exists()


def test_an_expected_id_must_exist(cases_path: Path) -> None:
    bad = [{**CASES[0], "expected": ["demo-999"]}]
    cases_path.write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(eval_d.CasesError, match="d-01: expected"):
        eval_d.freeze(cases_path, demo=_demo_files())


def test_the_real_files_are_frozen() -> None:
    """The committed cases, distractors and demo entries match the committed lock."""
    got = eval_d.load(eval_d.CASES_PATH)
    assert len(got.demo) + len(got.distractors) >= max(eval_d.SCALES)
    assert any(not c.expected for c in got.cases)


# --- metrics on hand-made rankings ---


def test_score_hit_at_3_and_reciprocal_rank() -> None:
    s = eval_d_metrics.score
    assert s(["a"], ["a", "b", "c"]) == {"hit": True, "rr": 1.0, "first_rank": 1}
    assert s(["a"], ["b", "a", "c"]) == {"hit": True, "rr": 0.5, "first_rank": 2}
    assert s(["a"], ["b", "c", "d", "a"]) == {"hit": False, "rr": 0.25, "first_rank": 4}
    assert s(["a", "z"], ["b", "c", "z"]) == {
        "hit": True,
        "rr": pytest.approx(1 / 3),
        "first_rank": 3,
    }
    assert s(["a"], ["b", "c"]) == {"hit": False, "rr": 0.0, "first_rank": None}
    assert s([], ["b"]) == {"hit": None, "rr": None, "first_rank": None}


def _line(
    case: str, mode: str, expected: list[str], ranking: list[str], **kw: Any
) -> dict[str, Any]:
    return {
        "scale": kw.get("scale", "demo"),
        "size": kw.get("size", 4),
        "mode": mode,
        "case_id": case,
        "group": kw.get("group", "easy"),
        "expected": expected,
        "ranking": ranking,
        **eval_d_metrics.score(expected, ranking),
    }


def test_summarize_scores_no_fit_cases_separately() -> None:
    lines = [
        _line("d-01", "keyword", ["a"], ["a", "b"]),
        _line("d-02", "keyword", ["b"], ["c", "d", "e", "b"]),
        _line("d-03", "keyword", [], []),
        _line("d-04", "keyword", [], ["x"]),
    ]
    got = eval_d_metrics.summarize(lines)["demo"]["keyword"]
    assert got["scored"] == 2 and got["hits"] == 1
    assert got["hit_at_3"] == 0.5
    assert got["mrr"] == pytest.approx((1.0 + 0.25) / 2)
    assert got["no_fit"] == 2 and got["no_fit_empty"] == 1
    assert got["size"] == 4


def test_summarize_by_group_and_scale() -> None:
    lines = [
        _line("d-01", "hybrid", ["a"], ["a"], group="easy"),
        _line("d-02", "hybrid", ["b"], ["x", "y", "z"], group="near-neighbour"),
        _line("d-01", "hybrid", ["a"], ["q", "a"], scale="10", size=10),
    ]
    summary = eval_d_metrics.summarize(lines)
    assert summary["demo"]["hybrid"]["groups"]["near-neighbour"]["hit_at_3"] == 0.0
    assert summary["demo"]["hybrid"]["groups"]["easy"]["hit_at_3"] == 1.0
    assert summary["10"]["hybrid"]["mrr"] == 0.5 and summary["10"]["hybrid"]["size"] == 10


def test_group_comes_from_the_note() -> None:
    assert eval_d_metrics.group_of("Near-neighbour: pick a preset") == "near-neighbour"
    assert eval_d_metrics.group_of("No fit: nothing") == "no-fit"
    assert eval_d_metrics.group_of("Easy: tea") == "easy"
    assert eval_d_metrics.group_of("whatever") == "other"


# --- scale sizes ---


def _population(n_demo: int, n_dist: int) -> tuple[list[library.Entry], list[library.Entry]]:
    demo = [
        library.Entry.model_validate(_entry(f"demo-{i:03d}", f"Demo {i}", f"demo app {i}"))
        for i in range(1, n_demo + 1)
    ]
    dist = [
        library.Entry.model_validate(_entry(f"dist-{i:03d}", f"Dist {i}", f"other app {i}"))
        for i in range(1, n_dist + 1)
    ]
    return demo, dist


def _cases(n: int) -> list[eval_d.Case]:
    out = [
        eval_d.Case(id=f"d-{i:02d}", idea="x", expected=(f"demo-{i:03d}",), note="Easy: x")
        for i in range(1, n + 1)
    ]
    return [*out, eval_d.Case(id="d-99", idea="y", expected=(), note="No fit: y")]


@pytest.mark.parametrize("size", [10, 50, 200])
def test_scale_members_hold_the_expected_ids_of_the_cases_scored(size: int) -> None:
    demo, dist = _population(30, 170)
    cases = _cases(26)
    entry_ids, case_ids = eval_d.scale_members(demo, dist, cases, size, eval_d.SEED)
    assert len(entry_ids) == size and len(set(entry_ids)) == size
    scored = [c for c in cases if c.id in case_ids]
    needed = {e for c in scored for e in c.expected}
    assert needed <= set(entry_ids)
    assert "d-99" in case_ids  # a no-fit case needs no entry: always scored
    if size == 10:
        assert len(needed) <= int(size * eval_d.EXPECTED_SHARE)
        assert len(scored) < len(cases)
    else:
        assert len(scored) == len(cases)
    again = eval_d.scale_members(demo, dist, cases, size, eval_d.SEED)
    assert again == (entry_ids, case_ids)  # fixed by the seed


def test_a_scale_above_the_population_takes_all() -> None:
    demo, dist = _population(4, 8)
    entry_ids, _ = eval_d.scale_members(demo, dist, _cases(2), 200, eval_d.SEED)
    assert len(entry_ids) == 12


# --- a run ---


def test_a_run_builds_its_own_libraries_in_the_set_folder(
    frozen: Path, tmp_settings: Settings
) -> None:
    folder = eval_d.run_set(tmp_settings, frozen, demo=_demo_files(), scales=(4, 200))
    assert folder.parent == tmp_settings.data_dir.joinpath(*eval_d.EVAL_DIR)
    assert not tmp_settings.library_path.exists()  # never <data>/library.sqlite
    main = library.Library(folder / eval_d.LIBRARY_FILE)
    try:
        assert main.count() == 4  # the headline library: the demo entries only
        assert main.has_vector("demo-001", SCRIPTED_EMBEDDING_MODEL)
    finally:
        main.close()
    small = library.Library(folder / "scale-4" / eval_d.LIBRARY_FILE)
    big = library.Library(folder / "scale-200" / eval_d.LIBRARY_FILE)
    try:
        assert small.count() == 4 and big.count() == 12
    finally:
        small.close()
        big.close()
    facts = json.loads((folder / eval_d.SET_FILE).read_text(encoding="utf-8"))
    assert facts["kind"] == "offline" and facts["embedding"] == eval_d.OFFLINE_EMBEDDING_LABEL
    assert facts["lock"] == eval_d.lock_path(frozen).read_text(encoding="utf-8").strip()
    assert folder.name.endswith("-offline-" + facts["lock"][:8])


def test_a_run_scores_every_mode_and_scale(frozen: Path, tmp_settings: Settings) -> None:
    folder = eval_d.run_set(tmp_settings, frozen, demo=_demo_files(), scales=(4, 200))
    summary = json.loads((folder / eval_d.SUMMARY_FILE).read_text(encoding="utf-8"))
    assert set(summary["scales"]) == {"demo", "4", "200"}
    for scale in summary["scales"].values():
        assert set(scale) == set(eval_d_metrics.MODES)
    kw = summary["scales"]["demo"]["keyword"]
    assert kw["scored"] == 2 and kw["no_fit"] == 1
    assert kw["hit_at_3"] == 1.0  # tea and trip are found by their words
    lines = [json.loads(x) for x in (folder / eval_d.RESULTS_FILE).read_text().splitlines()]
    assert len(lines) == 3 * 3 * 3  # scales x modes x cases
    write_up = (folder / eval_d.WRITE_UP_FILE).read_text(encoding="utf-8")
    assert "bag-of-words (scripted)" in write_up
    assert "hit@3" in write_up and "MRR" in write_up
    assert "d-02" in write_up  # the near-neighbour cases are listed one by one
    again = eval_d.report(tmp_settings, folder.name, frozen, demo=_demo_files())
    assert again["scales"] == summary["scales"]
    rows = eval_d.regression_rows(tmp_settings, folder.name)
    assert rows.count("\n") + 1 == 3 * 3
    assert "bag-of-words (scripted)" in rows


def test_the_contexts_file(frozen: Path, tmp_settings: Settings) -> None:
    folder = eval_d.run_set(tmp_settings, frozen, demo=_demo_files(), scales=(4,))
    lines = [json.loads(x) for x in (folder / eval_d.CONTEXTS_FILE).read_text().splitlines()]
    assert len(lines) == 3 * 3  # every case, every mode, the headline library
    assert {tuple(sorted(x)) for x in lines} == {tuple(sorted(eval_d.CONTEXT_KEYS))}
    one = next(x for x in lines if x["case_id"] == "d-01" and x["mode"] == "keyword")
    assert one["question"] == CASES[0]["idea"]
    assert one["retrieved"][0] == "demo-001" and len(one["retrieved"]) <= 3
    assert len(one["contexts"]) == len(one["retrieved"])
    tea = library.Entry.model_validate(DEMO["demo-001.json"])
    assert one["contexts"][0] == library.entry_text(tea)
    assert one["reference_contexts"] == [library.entry_text(tea)]
    nofit = next(x for x in lines if x["case_id"] == "d-03" and x["mode"] == "hybrid")
    assert nofit["expected"] == [] and nofit["reference_contexts"] == []


def test_a_live_set_refuses_in_scripted_mode(frozen: Path, tmp_settings: Settings) -> None:
    with pytest.raises(eval_d.SetRefusedError, match="live"):
        eval_d.run_set(tmp_settings, frozen, demo=_demo_files(), live=True)


# --- the CLI ---


def test_cli_freeze_run_report(
    cases_path: Path,
    tmp_settings: Settings,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv("FACTORY_DATA_DIR", str(tmp_settings.data_dir))
    docs = tmp_path / "docs-evals"
    monkeypatch.setattr(cli, "EVAL_DOCS", docs)
    monkeypatch.setattr(library, "demo_files", _demo_files)
    monkeypatch.setattr(eval_d, "SCALES", (4,))
    assert cli.main(["eval", "d", "run", "--cases", str(cases_path)]) == cli.EXIT_REFUSED
    assert cli.main(["eval", "d", "freeze", "--cases", str(cases_path)]) == 0
    assert cli.main(["eval", "d", "run", "--cases", str(cases_path)]) == 0
    sets = list(tmp_settings.data_dir.joinpath(*eval_d.EVAL_DIR).iterdir())
    assert len(sets) == 1
    assert (docs / f"D-{sets[0].name}.md").is_file()
    capsys.readouterr()
    assert cli.main(["eval", "d", "report", sets[0].name, "--cases", str(cases_path)]) == 0
    assert "| keyword |" in capsys.readouterr().out


def test_the_method_says_d_queries_with_ideas_while_plan_queries_with_specs() -> None:
    """Review finding 5: D's numbers are about short ideas, not the spec plan searches with."""
    text = eval_d_metrics.write_up({"kind": "offline"}, {}, [])
    method = text.split("## Method", 1)[1].split("## Numbers", 1)[0]
    assert "approved spec's title and text" in method
    assert "short ideas, not specs" in method
