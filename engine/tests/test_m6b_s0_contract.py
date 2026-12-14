"""ADR-011 section 10 step 0: the contract evaluation B's builders build on. The key lists
are fixed and unique, the run line has no text field beyond `findings`, and the demo
rulebook still has the rule statuses the case set relies on."""

from pathlib import Path

from app_factory import eval_b, eval_b_cases, eval_b_metrics, rulebook

DEMO = Path(rulebook.__file__).parent / "rulebook_demo"


def test_the_key_lists_are_fixed_and_unique() -> None:
    for keys in (
        eval_b_cases.CASE_KEYS,
        eval_b_metrics.RUN_KEYS,
        eval_b_metrics.SCORE_KEYS,
        eval_b_metrics.AGG_KEYS,
        eval_b_metrics.SUMMARY_KEYS,
        eval_b_metrics.SLICES,
    ):
        assert len(keys) == len(set(keys))
    assert eval_b_metrics.ARMS == ("plain", "pasted", "taste")
    assert {"findings", "cited_raw", "dropped", "image"} <= set(eval_b_metrics.RUN_KEYS)
    # hard rule 10: no field for file contents, spec text or the case note
    assert not {"note", "spec", "files", "text", "idea"} & set(eval_b_metrics.RUN_KEYS)
    assert len(eval_b.SMOKE_CASES) == 3


def test_the_demo_rule_statuses_the_set_relies_on() -> None:
    statuses = {}
    for path in sorted(DEMO.glob("demo-*.md")):
        head = path.read_text().split("---")[1]
        fields = dict(line.split(": ", 1) for line in head.strip().splitlines() if ": " in line)
        statuses[fields["id"]] = (fields["status"], fields["checkable_from"])
    assert all(statuses[r][0] == "approved" for r in eval_b_cases.RULES)
    assert statuses["demo-009"][0] == "proposed"
    assert statuses["demo-010"][0] == "retired"
    assert statuses["demo-007"][1] == "neither"  # the taste arm's known blind spot
    assert statuses["demo-006"][1] == "screenshot"
