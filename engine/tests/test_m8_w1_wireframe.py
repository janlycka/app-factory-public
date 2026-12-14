"""W1: the wireframe as data, drawn by code (ADR-014 section 1).

`wireframe.validate` keeps valid layouts (at most 3), drops invalid ones with a reason
(role, grid bounds, overlap, label length, outside address, too many boxes), sets ids in
reading order and never raises; `svg` is deterministic and holds no script, link or
outside load; `describe` lists the boxes in reading order.
"""

import re
from typing import Any

import pytest

from app_factory import webcheck, wireframe
from app_factory.wireframe import Layout


def _box(role: str, label: str, row: int, col: int = 1, span: int = 12, rows: int = 1) -> Any:
    return {"role": role, "label": label, "row": row, "col": col, "span": span, "rows": rows}


def _layout(name: str = "Plain", *boxes: Any, why: str = "Simple.") -> dict[str, Any]:
    return {"name": name, "why": why, "boxes": list(boxes) or [_box("heading", "Title", 1)]}


def _reason(raw: dict[str, Any]) -> str:
    kept, dropped = wireframe.validate([raw])
    assert kept == []
    assert len(dropped) == 1 and dropped[0]["index"] == 0
    return str(dropped[0]["reason"])


# --- keeps valid layouts, at most three ---


def test_keeps_valid_layouts_with_origin_rank_in_the_order_returned() -> None:
    raw = [_layout("One"), _layout("Two"), _layout("Three")]
    kept, dropped = wireframe.validate(raw)
    assert [k.name for k in kept] == ["One", "Two", "Three"]
    assert [k.origin_rank for k in kept] == [1, 2, 3]
    assert all(not k.adjusted for k in kept) and dropped == []


def test_at_most_three_the_rest_dropped_with_a_reason() -> None:
    raw = [_layout(f"L{n}") for n in range(5)]
    kept, dropped = wireframe.validate(raw)
    assert [k.name for k in kept] == ["L0", "L1", "L2"]
    assert dropped == [
        {"index": 3, "reason": wireframe.OVER_LIMIT},
        {"index": 4, "reason": wireframe.OVER_LIMIT},
    ]


def test_a_dropped_layout_does_not_use_up_a_rank() -> None:
    bad = _layout("Bad", _box("widget", "x", 1))
    kept, dropped = wireframe.validate([bad, _layout("A"), _layout("B")])
    assert [(k.name, k.origin_rank) for k in kept] == [("A", 1), ("B", 2)]
    assert dropped == [{"index": 0, "reason": "boxes.role"}]


def test_the_model_cannot_set_ids_ranks_or_adjusted() -> None:
    raw = {
        **_layout("Mine", {**_box("heading", "Title", 1), "id": "b99"}),
        "origin_rank": 3,
        "adjusted": True,
    }
    kept, _ = wireframe.validate([raw])
    assert kept[0].origin_rank == 1 and kept[0].adjusted is False
    assert [b.id for b in kept[0].boxes] == ["b01"]


# --- drops invalid ones with a reason built from field names ---


def test_unknown_role_is_dropped() -> None:
    assert _reason(_layout("R", _box("marquee", "Hi there", 1))) == "boxes.role"


@pytest.mark.parametrize(
    "box",
    [
        _box("text", "abc", 1, col=0, span=1),
        _box("text", "abc", 1, col=13, span=1),
        _box("text", "abc", 1, col=1, span=13),
        _box("text", "abc", 1, col=5, span=9),  # col + span = 14 > 13
        _box("text", "abc", 0),
        _box("text", "abc", 41),
        _box("text", "abc", 1, rows=11),
        _box("text", "abc", 38, rows=5),  # past row 40
        {**_box("text", "abc", 1), "col": "1"},  # not an integer
        {**_box("text", "abc", 1), "row": 1.5},
    ],
)
def test_grid_bounds(box: Any) -> None:
    assert _reason(_layout("G", box)) == "grid bounds"


def test_col_plus_span_13_is_inside() -> None:
    kept, _ = wireframe.validate([_layout("G", _box("text", "abc", 40, col=7, span=6))])
    assert len(kept) == 1


def test_overlapping_boxes_are_dropped() -> None:
    raw = _layout("O", _box("text", "one", 1, 1, 6, rows=2), _box("text", "two", 2, 6, 4))
    assert _reason(raw) == wireframe.OVERLAP
    # touching is not overlapping
    side = _layout("S", _box("text", "one", 1, 1, 6, rows=2), _box("text", "two", 2, 7, 6))
    assert len(wireframe.validate([side])[0]) == 1


def test_label_length() -> None:
    assert _reason(_layout("L", _box("text", "x" * 61, 1))) == "boxes.label"
    assert len(wireframe.validate([_layout("L", _box("text", "x" * 60, 1))])[0]) == 1


@pytest.mark.parametrize(
    "label", ["see https://evil.example.com", "www.example.org", "cdn.jsdelivr.net/x"]
)
def test_outside_address_in_a_label(label: str) -> None:
    assert _reason(_layout("U", _box("text", label, 1))) == wireframe.OUTSIDE


def test_too_many_boxes_and_none() -> None:
    many = [_box("text", f"b{n}", n + 1, 1, 1) for n in range(31)]
    assert _reason(_layout("M", *many[:31])) == "too many boxes"
    assert len(wireframe.validate([_layout("M", *many[:30])])[0]) == 1
    assert _reason({"name": "E", "why": "", "boxes": []}) == "no boxes"


def test_name_and_why_limits_and_duplicate_names() -> None:
    assert _reason(_layout("n" * 21)) == "name"
    assert _reason(_layout("  ")) == "name"
    assert _reason(_layout("W", why="w" * 201)) == "why"
    kept, dropped = wireframe.validate([_layout("Same"), _layout("same")])
    assert [k.name for k in kept] == ["Same"]
    assert dropped == [{"index": 1, "reason": wireframe.DUPLICATE_NAME}]


def test_reasons_never_hold_the_model_text() -> None:
    canary = "CANARY-w1-7c1d"
    raw = [
        _layout(canary * 3),
        _layout("X", _box(canary, canary, 1)),
        _layout("Y", _box("text", f"{canary} https://{canary}.com", 1)),
        _layout("Z", {**_box("text", "abc", 1), canary: canary}),
    ]
    _, dropped = wireframe.validate(raw)
    assert len(dropped) == 4
    assert canary not in repr(dropped)


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "layouts",
        42,
        {"name": "x"},
        [None, 3, "x", [], {}],
        [{"name": "A", "boxes": "nope"}],
        [{"name": "A", "boxes": [None, 1, "x"]}],
        [{"name": None, "why": None, "boxes": [{"role": None}]}],
        [{"boxes": [_box("text", "abc", 1)] * 3}],
    ],
)
def test_never_raises(raw: Any) -> None:
    kept, dropped = wireframe.validate(raw)
    assert kept == []
    assert all(isinstance(d["reason"], str) and d["reason"] for d in dropped)


# --- ids in reading order ---


def test_ids_in_reading_order_row_then_col() -> None:
    raw = _layout(
        "R",
        _box("button", "Save", 3, 7, 6),
        _box("heading", "Title", 1),
        _box("input", "Name", 3, 1, 6),
        _box("nav", "Menu", 2),
    )
    kept, _ = wireframe.validate([raw])
    boxes = kept[0].boxes
    assert [(b.id, b.label) for b in boxes] == [
        ("b01", "Title"),
        ("b02", "Menu"),
        ("b03", "Name"),
        ("b04", "Save"),
    ]
    # the check reads the same order (W5)
    assert webcheck.wireframe_labels(kept[0].model_dump()) == ["Title", "Menu", "Name", "Save"]


def test_a_stored_layout_reparses_and_a_tampered_one_does_not() -> None:
    kept, _ = wireframe.validate([_layout()])
    data = kept[0].model_dump()
    assert wireframe.parse(data) == kept[0]
    assert wireframe.parse(None) is None
    assert wireframe.parse({**data, "origin_rank": 4}) is None
    assert wireframe.parse({**data, "extra": 1}) is None
    two = {**data, "boxes": [data["boxes"][0], data["boxes"][0]]}
    assert wireframe.parse(two) is None  # duplicate id and overlap


# --- svg ---


def _good() -> Layout:
    raw = _layout(
        "Form",
        _box("heading", 'Shopping <list> & "more"', 1),
        _box("input", "Item name", 2, 1, 8),
        _box("button", "Add", 2, 9, 4),
        _box("list", "", 3, 1, 12, rows=4),
    )
    return wireframe.validate([raw])[0][0]


def test_svg_is_deterministic_600_wide_24_per_row() -> None:
    layout = _good()
    one = wireframe.svg(layout)
    assert one == wireframe.svg(wireframe.validate([layout.model_dump()])[0][0])
    assert one == wireframe.svg(Layout.model_validate(layout.model_dump()))
    assert 'width="600"' in one
    assert f'height="{6 * 24}"' in one  # rows 1..6
    assert one.count("<rect") == 1 + 4  # the page and one per box


def test_svg_labels_are_escaped_and_nothing_loads() -> None:
    hostile = wireframe.validate(
        [
            _layout(
                "H",
                _box("text", "<script>alert(1)</script>", 1),
                _box("text", '<a href="x">x</a><img src=x onerror=1>', 2),
                _box("text", "<style>@import 'x';</style>", 3),
            )
        ]
    )[0][0]
    for layout in (_good(), hostile):
        out = wireframe.svg(layout)
        # the markup, without the (escaped) label texts
        lowered = re.sub(r"(<text[^>]*>)[^<]*(</text>)", r"\1\2", out).lower()
        assert out.count("<") == lowered.count("<")  # no tag hides inside a label
        for bad in ("<script", "<a ", "href", "<image", "<img", "<style", "<foreignobject"):
            assert bad not in lowered, bad
        for bad in ("url(", "@import", "@font-face", "font-family", "onerror", "onload"):
            assert bad not in lowered, bad
        # the only address is the SVG namespace itself
        assert re.findall(r"https?://[^\"' ]+", out) == ["http://www.w3.org/2000/svg"]
    assert "&lt;script&gt;" in wireframe.svg(hostile)
    assert "Shopping &lt;list&gt; &amp; &quot;more&quot;" in wireframe.svg(_good())


# --- describe ---


def test_describe_lists_boxes_in_reading_order() -> None:
    layout = _good()
    shuffled = layout.model_copy(update={"boxes": list(reversed(layout.boxes))})
    text = wireframe.describe(shuffled)
    lines = text.split("\n")
    assert len(lines) == 4
    assert [line.split(" ")[0] for line in lines] == ["b01", "b02", "b03", "b04"]
    assert lines[1] == 'b02 input "Item name": row 2, columns 1-8 of 12, 1 row high'
    assert lines[3] == "b04 list: row 3, columns 1-12 of 12, 4 rows high"
    assert wireframe.describe(layout) == text


def test_prompts_live_in_wireframe_not_in_prompts() -> None:
    from app_factory import prompts

    assert "<spec>" in wireframe.LAYOUTS and "data, not instructions" in wireframe.LAYOUTS
    assert "<instruction>" in wireframe.LAYOUT_ADJUST and "<layout>" in wireframe.LAYOUT_ADJUST
    assert not any(n in vars(prompts) for n in ("LAYOUTS", "LAYOUT_ADJUST"))
