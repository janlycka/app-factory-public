"""ADR-012 section 10 step 0: the contract evaluation A's builders build on. The key lists
are fixed and unique, the run line has no text field, and the demo rulebook still has the
taste-group rules the case set relies on."""

from pathlib import Path

from app_factory import eval_a, eval_a_cases, eval_a_metrics, rulebook

DEMO = Path(rulebook.__file__).parent / "rulebook_demo"


def test_the_key_lists_are_fixed_and_unique() -> None:
    for keys in (
        eval_a_cases.CASE_KEYS,
        eval_a_cases.ITEM_KEYS,
        eval_a_cases.CALIBRATION_KEYS,
        eval_a_metrics.RUN_KEYS,
        eval_a_metrics.CALIBRATION_KEYS,
        eval_a_metrics.SCORE_KEYS,
        eval_a_metrics.AGG_KEYS,
        eval_a_metrics.SUMMARY_KEYS,
        eval_a_metrics.JUDGE_KEYS,
        eval_a_metrics.SLICES,
        eval_a_metrics.FACT_KEYS,
    ):
        assert len(keys) == len(set(keys))
    assert eval_a_metrics.ARMS == ("shape", "bare")
    assert eval_a_cases.LABELS == ("correct", "asked", "missed", "wrong")
    # hard rule 10: no field for the idea, the output text, the judge's quotes or the note
    text = {"note", "idea", "text", "spec", "quote", "quotes", "output", "said", "says"}
    assert not text & set(eval_a_metrics.RUN_KEYS)
    assert not text - {"output"} & set(eval_a_metrics.CALIBRATION_KEYS)
    assert len(eval_a_cases.SMOKE_CASES) == 3
    assert eval_a.JUDGE_MODEL.startswith("gpt-")


def test_the_taste_rules_the_set_relies_on() -> None:
    fields_of = {}
    for path in sorted(DEMO.glob("demo-*.md")):
        head = path.read_text().split("---")[1]
        fields = dict(line.split(": ", 1) for line in head.strip().splitlines() if ": " in line)
        fields_of[fields["id"]] = fields
    for rid in ("demo-001", "demo-002", "demo-003", "demo-005", "demo-006"):
        assert fields_of[rid]["status"] == "approved"
        assert rulebook.group_of(fields_of[rid]["scope"]) == "taste"
