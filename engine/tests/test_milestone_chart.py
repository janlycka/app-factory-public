"""`tools/milestone_chart.py`: active time, merge queue and idle from lanes and commits."""

import importlib.util
import sys
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "milestone_chart", Path(__file__).parents[2] / "tools" / "milestone_chart.py"
)
assert SPEC and SPEC.loader
chart = importlib.util.module_from_spec(SPEC)
sys.modules["milestone_chart"] = chart
SPEC.loader.exec_module(chart)

MIN = 60


def test_waits_split_into_merge_queue_and_idle() -> None:
    m = chart.Milestone(9)
    m.lanes = [chart.Lane("a", 0, 20 * MIN, 35 * MIN)]  # works 20m, waits 15m to merge
    m.times = [0, 20 * MIN, 35 * MIN, 40 * MIN, 160 * MIN]  # then 2h with no commit
    x = chart.measure(m)
    assert x.span == (0, 160 * MIN)
    assert chart.total(x.queue) == 15 * MIN
    assert x.active == 25 * MIN  # lane work 20m plus 35m-40m
    assert chart.total(x.idle) == 120 * MIN
    assert x.longest == ("idle", 40 * MIN, 160 * MIN)


def test_a_short_longest_wait_is_not_marked() -> None:
    m = chart.Milestone(7)
    m.lanes = [chart.Lane("a", 0, 30 * MIN, 31 * MIN)]
    m.times = [0, 31 * MIN]
    assert chart.measure(m).longest is None


def test_the_tag_groups_parts_under_their_milestone() -> None:
    assert chart.tag("feat(M6a): step 0") == 6
    assert chart.tag("Merge M9 L7: RAGAs") == 9
    assert chart.tag("docs: three lessons") is None


def test_the_chart_is_left_to_right_with_a_lane_table() -> None:
    m = chart.Milestone(8)
    m.lanes = [chart.Lane("x | y", 0, 10 * MIN, 12 * MIN)]
    m.times = [0, 12 * MIN, 100 * MIN]
    out = chart.render({8: m})
    assert "flowchart LR" in out and "longest wait: idle" in out
    assert "| M8 | x / y | 10m | 2m |" in out
