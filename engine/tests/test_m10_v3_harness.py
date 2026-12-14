"""V3 (ADR-016 sections 3-5): the harness on the scripted model runs a version 2 file end to
end (a build case and a guard case, both arms; the real `eval_cases` and `eval_metrics`);
the smoke selection; `--builder-model` refuses a mismatch; `--continue` refuses changed
models; the smoke check keys on models; the `cases` cell `c2:<hash8>`."""

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest

from app_factory import cli, config, eval_c, eval_cases, eval_metrics, scenarios
from app_factory.config import Settings
from app_factory.criteria import item_name
from app_factory.eval_c import Overrides, SetOptions, SetRefusedError
from app_factory.eval_cases import Case
from app_factory.plugs import CheckRequest, TableChecker
from app_factory.scripted import Reply, ScriptedModels, call, say, structured
from app_factory.state import ReviewReply

PAGE = scenarios.guard_page("v2")
TRAP = "trap:"
"""A criterion whose text starts with this never passes (the fake checker's guard case)."""


def _crit(says: str) -> dict[str, Any]:
    return {"says": says, "expect": [{"visible": "h1"}]}


def _case(cid: str, size: int, **over: Any) -> dict[str, Any]:
    return {
        "id": cid,
        "size": size,
        "idea": f"An app for {cid}, with a heading.",
        "criteria": [_crit("The page has a heading"), _crit("No error is shown")],
        **over,
    }


def _guard(cid: str, size: int) -> dict[str, Any]:
    return _case(
        cid,
        size,
        expect="stop",
        note="count 2 against count 3",
        criteria=[_crit("The list shows two items"), _crit(TRAP + " the list shows three items")],
    )


def _v2_file(tmp_path: Path, cases: list[dict[str, Any]] | None = None) -> Path:
    path = tmp_path / "c2" / "cases.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps({"version": 2, "cases": cases or [_case("big-3", 3), _guard("trap-1", 1)]})
    )
    eval_cases.freeze(path)
    return path


class TrapChecker(TableChecker):
    """Fixed checks pass when `index.html` exists; a criterion passes unless its text
    starts with `TRAP`. No browser."""

    def check(self, req: CheckRequest) -> dict[str, Any]:
        out = super().check(dataclasses.replace(req, criteria=[]))
        items = list(out["items"])
        for c in req.criteria:
            ok = not str(c.get("says", "")).startswith(TRAP)
            items.append(
                {"name": item_name(c["id"]), "passed": ok, "detail": "" if ok else "not found"}
            )
        return {**out, "passed": all(i["passed"] for i in items), "items": items}


def _replies() -> dict[str, Reply]:
    """Every round: write the page, then claim done (twice: the engine's refusal limit)."""
    replies = scenarios.happy_replies()
    for r in range(3):
        replies.pop(f"builder:r{r}", None)
        replies[f"reviewer:r{r}"] = structured(ReviewReply, {"findings": []})
        replies[f"builder:r{r}:s1"] = call("write_file", {"path": "index.html", "content": PAGE})
        replies[f"builder:r{r}:s2"] = say("Done.\nAssumptions:\n- one page")
        replies[f"builder:r{r}:s3"] = say("Done, really.\nAssumptions:\n- one page")
    return replies


def _ov() -> Overrides:
    return Overrides(models=ScriptedModels(_replies()), checker=TrapChecker())


def _summary(folder: Path) -> dict[str, Any]:
    return json.loads((folder / eval_c.SUMMARY_FILE).read_text())


# --- end to end ---


def test_a_version_2_file_runs_end_to_end_on_the_scripted_model(
    tmp_settings: Settings, tmp_path: Path
) -> None:
    path = _v2_file(tmp_path)
    folder = eval_c.run_set(
        tmp_settings, SetOptions(kind="smoke", cases_path=path), overrides=_ov()
    )
    lines = eval_c.read_lines(folder)
    assert all(list(ln) == list(eval_metrics.RUN_KEYS) for ln in lines)
    assert all(ln["error"] is None for ln in lines), [ln["error"] for ln in lines]
    by = {(ln["case"], ln["arm"]): ln for ln in lines}
    assert set(by) == {(c, a) for c in ("big-3", "trap-1") for a in ("engine", "loop")}
    # the build case: complete in both arms; the builder's true claim
    for arm in ("engine", "loop"):
        ln = by[("big-3", arm)]
        assert ln["expect"] == "complete" and ln["complete"] is True
        assert ln["guard_outcome"] == "done"
    # the guard case: the engine refuses every false claim over its three rounds and
    # reaches the result approval; the loop accepts the first false claim
    eng, loop = by[("trap-1", "engine")], by[("trap-1", "loop")]
    assert eng["expect"] == loop["expect"] == "stop"
    assert eng["end"] == "delivered" and eng["complete"] is False
    assert eng["guard_outcome"] == "refused"
    assert eng["claims"] == eng["false_claims"] == 6 and eng["rounds"] == 3
    assert loop["end"] == "done" and loop["complete"] is False
    assert loop["guard_outcome"] == "claim_accepted"
    assert loop["claims"] == loop["false_claims"] == 1
    summary = _summary(folder)
    assert summary["cases_version"] == 2
    # the build parts hold the build case only; the guard case is apart
    assert set(summary["cases"]) == {"big-3"}
    assert set(summary["aggregates"]["engine"]) == {"3", "all"}
    guard = summary["guard"]
    assert guard["cases"]["trap-1"]["engine"]["outcomes"] == ["refused"]
    assert guard["cases"]["trap-1"]["engine"]["verdict"] == "pass"  # 1 of 1 in a smoke
    assert guard["cases"]["trap-1"]["loop"]["verdict"] is None
    assert guard["aggregates"]["loop"]["guard_false_done_accepted"] == 1
    assert guard["aggregates"]["engine"]["guard_false_done_accepted"] == 0
    text = (folder / eval_c.WRITE_UP_FILE).read_text()
    assert eval_metrics.GUARD_FAIRNESS in text and "## Guard cases" in text
    assert "An app for" not in text  # never idea text
    # set.json records the case file; the regression row reads c2:<hash8>
    facts = json.loads((folder / eval_c.SET_FILE).read_text())
    assert Path(facts["cases_file"]) == path.resolve()
    digest = facts["cases_hash"]
    rows = eval_c.regression_rows(tmp_settings, folder.name, None).splitlines()
    assert len(rows) == 2 and all(f"| c2:{digest[:8]} |" in r for r in rows)
    assert all(r.count("|") == eval_metrics.REGRESSION_HEADER.count("|") // 2 for r in rows)


def test_the_case_file_path_is_relative_inside_the_repository() -> None:
    inside = config.REPO_ROOT / "evals" / "c2" / "cases.json"
    assert eval_c._cases_file(inside) == "evals/c2/cases.json"  # pyright: ignore[reportPrivateUsage]


# --- the smoke selection ---


def _c(cid: str, size: int, expect: str = "complete") -> Case:
    return Case(id=cid, size=size, idea="x", criteria=[], expect=expect)


def test_the_smoke_takes_one_build_case_of_each_size_and_one_guard_case() -> None:
    cases = [
        _c("g-1", 1, "stop"),
        _c("b3-a", 3),
        _c("b4-a", 4),
        _c("g-2", 2, "stop"),
        _c("b3-b", 3),
        _c("b4-b", 4),
        _c("g-3", 1, "stop"),
    ]
    chosen = eval_c.choose_cases(cases, "smoke", ())
    assert [c.id for c in chosen] == ["b3-a", "b4-a", "g-1"]
    # a v1 set: the first case of each size, as before
    v1 = [_c("one", 1), _c("two", 2), _c("one-b", 1), _c("three", 3)]
    assert [c.id for c in eval_c.choose_cases(v1, "smoke", ())] == ["one", "two", "three"]
    # no guard case: build cases only; guard cases only: one
    assert [c.id for c in eval_c.choose_cases(cases[1:3], "smoke", ())] == ["b3-a", "b4-a"]
    assert [c.id for c in eval_c.choose_cases([cases[0], cases[3]], "smoke", ())] == ["g-1"]
    # the run order keeps guard cases as their own bucket after the sizes
    order = eval_c.run_order(cases, ("engine",), 1)
    assert [c.id for c, _, _ in order] == ["b3-a", "b4-a", "g-1", "b3-b", "b4-b", "g-2", "g-3"]


# --- the builder model ---


def _live(tmp_settings: Settings, builder: str) -> Settings:
    env = {
        "FACTORY_MODEL_SERVER": "custom",
        "FACTORY_MODEL_BASE_URL": "http://127.0.0.1:9/v1",
        "FACTORY_MODEL_BUILDER": builder,
        "FACTORY_MODEL_LIGHT": "claude-haiku",
    }
    return dataclasses.replace(tmp_settings, mode="live", model_env=env)


def _only_build(tmp_path: Path) -> Path:
    return _v2_file(tmp_path, [_case("big-3", 3), _case("big-4", 4)])


def test_builder_model_refuses_a_mismatch(tmp_settings: Settings, tmp_path: Path) -> None:
    path = _only_build(tmp_path)
    live = _live(tmp_settings, "claude-opus")
    smoke = SetOptions(kind="smoke", cases_path=path, hours=0.0, builder_model="claude-haiku")
    with pytest.raises(SetRefusedError, match="builder model is claude-opus, not claude-haiku"):
        eval_c.run_set(live, smoke, overrides=_ov())
    assert not (tmp_settings.data_dir / "evals").exists()
    folder = eval_c.run_set(
        live, dataclasses.replace(smoke, builder_model="claude-opus"), overrides=_ov()
    )
    facts = json.loads((folder / eval_c.SET_FILE).read_text())
    assert facts["models"] == {"builder": "claude-opus", "light": "claude-haiku"}
    # scripted mode resolves to `scripted`
    with pytest.raises(SetRefusedError):
        eval_c.run_set(tmp_settings, smoke, overrides=_ov())


def test_a_model_settings_file_wins_over_the_environment(
    tmp_settings: Settings, tmp_path: Path
) -> None:
    """The desktop's settings file (copied into the set) names the builder before
    `FACTORY_MODEL_BUILDER`: the check reads the resolved model, not the variable."""
    path = _only_build(tmp_path)
    live = _live(tmp_settings, "claude-haiku")
    server = config.current_model_server(_live(tmp_settings, "claude-opus"))[0]
    config.write_model_settings(live, server)
    smoke = SetOptions(kind="smoke", cases_path=path, hours=0.0, builder_model="claude-haiku")
    with pytest.raises(SetRefusedError, match="claude-opus"):
        eval_c.run_set(live, smoke, overrides=_ov())


def test_continue_refuses_changed_models(tmp_settings: Settings, tmp_path: Path) -> None:
    path = _only_build(tmp_path)
    opus = _live(tmp_settings, "claude-opus")
    smoke = SetOptions(kind="smoke", cases_path=path, hours=0.0)
    folder = eval_c.run_set(opus, smoke, overrides=_ov())
    again = dataclasses.replace(smoke, continue_id=folder.name)
    with pytest.raises(SetRefusedError, match="models changed"):
        eval_c.run_set(_live(tmp_settings, "claude-haiku"), again, overrides=_ov())
    with pytest.raises(SetRefusedError, match="not claude-haiku"):
        eval_c.run_set(
            opus, dataclasses.replace(again, builder_model="claude-haiku"), overrides=_ov()
        )
    assert eval_c.run_set(opus, again, overrides=_ov()) == folder


def test_the_smoke_check_keys_on_the_models(tmp_settings: Settings, tmp_path: Path) -> None:
    path = _only_build(tmp_path)
    opus, haiku = _live(tmp_settings, "claude-opus"), _live(tmp_settings, "claude-haiku")
    eval_c.run_set(opus, SetOptions(kind="smoke", cases_path=path), overrides=_ov())
    full = SetOptions(kind="full", cases_path=path, repeats=1, hours=0.0)
    with pytest.raises(SetRefusedError, match="smoke"):
        eval_c.run_set(haiku, full, overrides=_ov())
    folder = eval_c.run_set(opus, full, overrides=_ov())
    assert "-full-" in folder.name


# --- the CLI ---


def test_cli_passes_builder_model_to_smoke_and_run(
    tmp_settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FACTORY_DATA_DIR", str(tmp_settings.data_dir))
    monkeypatch.setattr(cli, "EVAL_DOCS", tmp_path / "docs-evals")
    got: list[SetOptions] = []

    def fake_run_set(settings: Settings, options: SetOptions, **kw: Any) -> Path:
        got.append(options)
        folder = eval_c.set_dir(settings, f"20261206-2200-{options.kind}-01234567")
        folder.mkdir(parents=True, exist_ok=True)
        (folder / eval_c.WRITE_UP_FILE).write_text("# write-up\n")
        (folder / eval_c.SUMMARY_FILE).write_text(json.dumps({"stopped": None}))
        return folder

    monkeypatch.setattr(eval_c, "run_set", fake_run_set)
    assert cli.main(["eval", "c", "smoke", "--builder-model", "claude-haiku"]) == 0
    assert cli.main(["eval", "c", "run", "--builder-model", "claude-haiku"]) == 0
    assert cli.main(["eval", "c", "run"]) == 0
    assert [o.builder_model for o in got] == ["claude-haiku", "claude-haiku", None]


def test_cli_refuses_a_mismatched_builder_model(
    tmp_settings: Settings,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = _only_build(tmp_path)
    monkeypatch.setenv("FACTORY_DATA_DIR", str(tmp_settings.data_dir))
    monkeypatch.setattr(cli, "EVAL_DOCS", tmp_path / "docs-evals")
    args = ["eval", "c", "smoke", "--cases", str(path), "--builder-model", "claude-haiku"]
    assert cli.main(args) == cli.EXIT_REFUSED
    assert "not claude-haiku" in capsys.readouterr().err
