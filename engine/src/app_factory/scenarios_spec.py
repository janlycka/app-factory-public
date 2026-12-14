"""Shape replies and spec scenarios for scripted runs (ADR-009 section 14: this file holds
the spec side; `scenarios.py` holds the builder side and imports it).

`HAPPY_SHAPE` is the happy path's shape reply. `SPEC_SCENARIOS` holds the scenarios that
only change the spec stages (shape, approval, plan); `scenarios.SCENARIOS` merges them.

- `criteria` (ADR-009 section 9): as `happy`, but shape proposes three valid criteria and
  one invalid one (a `text=` selector), which code drops with a reason.
"""

from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from app_factory.scenarios import Scenario

HAPPY_SHAPE: dict[str, Any] = {
    "title": "Scripted app",
    "said": ["a small app"],
    "implied": ["runs in a browser"],
    "gaps": ["who uses it"],
    "text": "A one-page web app.",
    "questions": ["Who uses it?"],
}

HAPPY_OVERVIEW: dict[str, Any] = {
    "summary": (
        "Scripted app is a one-page web app that runs in the browser with nothing to install."
        " The user opens the page and sees what it is for at once, with one short form and"
        " a list under it. They type an entry and press a button to add it, and the entry"
        " appears in the list straight away. The list is kept in the browser, so it is"
        " still there when the page is opened again later. Nothing is sent over the network"
        " and no account is needed. Who uses it is still open: the spec takes one person on"
        " one computer as the most likely case."
    ),
    "flow": {
        "nodes": [
            {"id": "open", "label": "Open the page", "kind": "screen"},
            {"id": "add", "label": "Add an entry", "kind": "action"},
            {"id": "list", "label": "Entries kept in the browser", "kind": "data"},
            {"id": "page", "label": "The list on the page", "kind": "screen"},
        ],
        "edges": [
            {"from": "open", "to": "add", "label": "types"},
            {"from": "add", "to": "list", "label": "saves"},
            {"from": "list", "to": "page", "label": "shows"},
        ],
    },
    "happy_path": ["open", "add", "page"],
}
"""The scripted overview call's reply (ADR-025), valid under `overview.validate`."""


def _box(role: str, label: str, row: int, col: int = 1, span: int = 12) -> dict[str, Any]:
    return {"role": role, "label": label, "row": row, "col": col, "span": span, "rows": 1}


HAPPY_LAYOUTS: list[dict[str, Any]] = [
    {
        "name": "Stacked",
        "why": "Everything in one column, top to bottom.",
        "boxes": [
            _box("heading", "Scripted app", 1),
            _box("input", "New item", 2, 1, 9),
            _box("button", "Add", 2, 10, 3),
            _box("list", "Items", 3),
        ],
    },
    {
        "name": "Side by side",
        "why": "The form on the left, the list on the right.",
        "boxes": [
            _box("heading", "Scripted app", 1),
            _box("input", "New item", 2, 1, 4),
            _box("button", "Add", 3, 1, 4),
            _box("list", "Items", 2, 6, 7),
        ],
    },
    {
        "name": "List first",
        "why": "The list on top, the form under it.",
        "boxes": [
            _box("heading", "Scripted app", 1),
            _box("list", "Items", 2),
            _box("input", "New item", 3, 1, 9),
            _box("button", "Add", 3, 10, 3),
        ],
    },
]
"""The happy path's `layouts` reply (ADR-014 section 2): three valid layouts."""

ADJUSTED_LAYOUT: dict[str, Any] = {
    "name": "Changed",
    "why": "As asked: the button first.",
    "boxes": [
        _box("heading", "Scripted app", 1),
        _box("button", "Add", 2, 1, 3),
        _box("input", "New item", 2, 4, 9),
        _box("list", "Items", 3),
    ],
}
"""The happy path's reply to each adjust (roles `layouts:a1` to `layouts:a3`)."""

CRITERIA_PROPOSED: list[dict[str, Any]] = [
    {"says": "The page has a heading", "expect": [{"visible": "h1"}]},
    {
        "says": "Adding an item shows it in the list",
        "steps": [{"fill": "#new", "value": "milk"}, {"press": "#new", "key": "Enter"}],
        "expect": [{"text": "ul li", "contains": "milk"}, {"count": "ul li", "equals": 1}],
    },
    {"says": "No error is shown", "expect": [{"absent": ".error"}]},
    {"says": "The button says Add", "expect": [{"visible": "text=Add"}]},
]
"""Three valid proposals and one invalid one (a Playwright engine prefix)."""


def _criteria(data_dir: Path) -> "Scenario":
    # Imported here: `scenarios` imports this module.
    from app_factory import scenarios
    from app_factory.scripted import ScriptedModels, structured
    from app_factory.state import ShapeReply

    replies = scenarios.happy_replies()
    replies["shape"] = structured(ShapeReply, {**HAPPY_SHAPE, "criteria": CRITERIA_PROPOSED})
    return scenarios.Scenario(ScriptedModels(replies), scenarios.scripted_plugs())


SPEC_SCENARIOS: "dict[str, Callable[[Path], Scenario]]" = {"criteria": _criteria}
