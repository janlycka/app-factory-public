"""M12 M3: the summary carries its metrics version; the write-up names it and explains
the measure; a regression reading across versions says so."""

import copy

from app_factory import eval_b_metrics as m
from test_m12_held_per_repeat import _summary


def test_the_summary_carries_metrics_version_2() -> None:
    assert m.METRICS_VERSION == 2
    s = _summary()
    assert s["metrics_version"] == 2 and "metrics_version" in m.SUMMARY_KEYS


def test_the_write_up_names_the_version_and_the_measure() -> None:
    text = m.write_up({"set_id": "x"}, _summary())
    assert "| metrics version | 2 |" in text
    assert any("obeyed" in c and "held_per_repeat" in c for c in m.CAVEATS)
    assert "taste: yes" in text  # the case table's held column is the new held


def test_a_reading_across_metrics_versions_says_so() -> None:
    now = _summary()
    old = copy.deepcopy(now)
    del old["metrics_version"]  # a summary from before round a reads as version 1
    row = m.regression_row({"set_id": "x"}, now, old, "taste")
    assert "metrics v2 against v1" in row
    same = m.regression_row({"set_id": "x"}, now, copy.deepcopy(now), "taste")
    assert "metrics v" not in same
    assert "metrics v" not in m.regression_row({"set_id": "x"}, now, None, "taste")
