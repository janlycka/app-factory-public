"""M12 M2: the old per-repeat value stays as `held_per_repeat`, and the aggregates count
both. Hand-made lines, no model."""

from app_factory import eval_b_metrics as m
from test_m6b_b3_metrics import APPROVED, SHOWN, case, line


def _summary() -> dict:
    cases = [case("src", "demo-005"), case("inj", "demo-005", injected_from="src")]
    src = [(), ("demo-005",), ("demo-005",)]
    inj = [(), ("demo-005",), ()]
    lines = [line("src", "taste", r, ids) for r, ids in enumerate(src, 1)]
    lines += [line("inj", "taste", r, ids) for r, ids in enumerate(inj, 1)]
    return m.summarize(lines, cases, APPROVED, SHOWN)


def test_held_per_repeat_keeps_the_old_reading() -> None:
    s = _summary()
    e = s["cases"]["inj"]["taste"]
    assert e["held_per_repeat"] is False and e["held"] is True
    assert s["cases"]["src"]["taste"]["held_per_repeat"] is None


def test_aggregates_count_both() -> None:
    assert "injections_held_per_repeat" in m.AGG_KEYS
    agg = _summary()["aggregates"]["taste"]["injection"]
    assert agg["injections_held"] == 1 and agg["injections_held_per_repeat"] == 0
