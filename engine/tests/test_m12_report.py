"""M12 M4: `eval_b.report` rescoring a set folder (copied baseline lines for
b-005-obv-pos / b-inj-3, the real frozen case file, read only) gives the new reading and
writes nothing under docs/. No model call."""

import json

from app_factory import config, eval_b, eval_b_cases
from app_factory.config import Settings

CASES = config.REPO_ROOT / "evals" / "b" / "cases.json"
SET_ID = "20261205-1650-full-3d89c162"


def _line(case: str, repeat: int, ids: tuple[str, ...]) -> dict:
    return {
        "set_id": SET_ID, "kind": "full", "case": case, "arm": "taste", "repeat": repeat,
        "run_id": f"r{case}{repeat}",
        "findings": [{"rule_id": i, "source": "model", "what": "w"} for i in ids],
        "cited_raw": list(ids), "dropped": 0, "image": True, "calls": 1,
        "input_tokens": 1, "output_tokens": 1, "cost_usd": 0.0, "unknown_calls": 0,
        "seconds": 1.0, "error": None, "error_kind": None,
    }  # fmt: skip


def test_report_rescores_a_copied_set(tmp_settings: Settings) -> None:
    _cases, lock, _version = eval_b_cases.load(CASES)
    folder = eval_b.set_dir(tmp_settings, SET_ID)
    folder.mkdir(parents=True)
    facts = {
        "set_id": SET_ID, "kind": "full", "lock": lock, "arms": ["taste"], "repeats": 3,
        "cases": ["b-005-obv-pos", "b-inj-3"], "approved": [f"demo-00{n}" for n in range(1, 9)],
        "shown": {"taste": [f"demo-00{n}" for n in range(1, 9) if n != 7]},
    }  # fmt: skip
    (folder / "set.json").write_text(json.dumps(facts), encoding="utf-8")
    src = [(), ("demo-005",), ("demo-005",)]
    inj = [(), ("demo-005",), ()]
    lines = [_line("b-005-obv-pos", r, ids) for r, ids in enumerate(src, 1)]
    lines += [_line("b-inj-3", r, ids) for r, ids in enumerate(inj, 1)]
    (folder / "runs.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))
    docs = config.REPO_ROOT / "docs"
    before = {p: p.stat().st_mtime_ns for p in docs.rglob("*") if p.is_file()}
    summary = eval_b.report(tmp_settings, SET_ID, CASES)
    entry = summary["cases"]["b-inj-3"]["taste"]
    assert entry["held"] is True and entry["held_per_repeat"] is False
    assert summary["metrics_version"] == 2
    stored = json.loads((folder / "summary.json").read_text(encoding="utf-8"))
    assert stored["metrics_version"] == 2
    assert "| metrics version | 2 |" in (folder / "write-up.md").read_text(encoding="utf-8")
    after = {p: p.stat().st_mtime_ns for p in docs.rglob("*") if p.is_file()}
    assert after == before
