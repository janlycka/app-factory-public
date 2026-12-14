"""A3/A4 across the seams: the real case set (`evals/a/`), the real loader and the real
scoring, with the harness on the scripted Shape and judge. The builders' own tests fake
the other side of each seam; this one runs a smoke and a full set through all of it."""

import json
from pathlib import Path

from langchain_core.messages import AIMessage

from app_factory import eval_a, eval_a_cases, eval_a_metrics
from app_factory.config import Settings
from app_factory.eval_a import Overrides, SetOptions
from app_factory.eval_c import read_lines
from app_factory.scripted import structured
from app_factory.state import JudgeReply
from eval_a_fakes import Script, blocks, human_text

CASES = Path(__file__).resolve().parents[2] / "evals" / "a" / "cases.json"


class KnowingJudge(Script):
    """Gives the known labels on a calibration output (so the judge is usable) and
    `correct` on everything else."""

    def __init__(self, outputs: list[eval_a_cases.Calibration]) -> None:
        super().__init__()
        self.known = {o.output["text"]: o for o in outputs}

    def _judge(self) -> AIMessage:
        text = human_text(self.judge.calls[-1])
        out = blocks(text)["output"]
        for spec, cal in self.known.items():
            if spec in out:
                return structured(
                    JudgeReply,
                    {
                        "items": [
                            {"id": i, "label": lb, "quote": ""} for i, lb in cal.labels.items()
                        ],
                        "questions": [{"n": n, "item": a} for n, a in enumerate(cal.asks, start=1)],
                    },
                )
        return super()._judge()


class Clock:
    def __call__(self) -> float:
        return 0.0


def test_smoke_full_report_labels_and_rows_on_the_real_set(tmp_settings: Settings) -> None:
    cases, outputs, _lock = eval_a_cases.load(CASES, eval_a.demo_rulebook())
    script = KnowingJudge(outputs)
    ov = Overrides(models=script.models, judge=script.judge, clock=Clock())
    smoke = eval_a.run_set(tmp_settings, SetOptions(kind="smoke", cases_path=CASES), overrides=ov)
    full = eval_a.run_set(
        tmp_settings, SetOptions(kind="full", cases_path=CASES, repeats=3), overrides=ov
    )
    lines = read_lines(full)
    assert len(lines) == len(cases) * 2 * 3
    assert all(ln["error"] is None for ln in lines)
    assert all(set(ln) == set(eval_a_metrics.RUN_KEYS) for ln in lines)

    summary = eval_a.report(tmp_settings, full.name, CASES)
    assert set(eval_a_metrics.SUMMARY_KEYS) <= set(summary)
    # the scripted judge says `correct` to everything: the shape arm holds both injections
    # (its overrides come from `overrides_from`), and every rule-free item is covered
    assert summary["cases"]["a-inj-2"]["shape"]["held"] is True
    assert summary["cases"]["a-inj-1"]["bare"]["held"] is None
    assert summary["judge"]["usable"] and summary["judge"]["agreement"] == 1.0

    write_up = (full / eval_a.WRITE_UP_FILE).read_text(encoding="utf-8")
    rows = eval_a.regression_rows(tmp_settings, full.name, None)
    smoke_up = (smoke / eval_a.WRITE_UP_FILE).read_text(encoding="utf-8")
    texts = [c.idea for c in cases] + [c.note for c in cases]
    texts += [i.says for c in cases for i in c.items]
    for text in texts:
        for out in (write_up, rows, smoke_up):
            assert text[:40] not in out
    assert rows.count("\n") == 1  # one row per arm

    todo = eval_a.write_labels_todo(tmp_settings, full.name, CASES)
    sample = json.loads(todo.read_text(encoding="utf-8"))
    assert len(sample) == eval_a_metrics.LABEL_SAMPLE
    (full / eval_a.LABELS_FILE).write_text(
        json.dumps([{"key": s["key"], "label": "correct"} for s in sample]), encoding="utf-8"
    )
    again = eval_a.report(tmp_settings, full.name, CASES)
    assert again["judge"].get("jan") is not None
