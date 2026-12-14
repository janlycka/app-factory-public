"""R1 (evaluation C, round 1; question 53): the browser check accepts a page's dialogs, as
a person clicking OK would. A delete that asks `confirm()` first (demo-003's usual
reading) passes a criterion that deletes; an `alert` does not stall a criterion. Each
dialog is recorded in the check result (kind, text, where), and only there: no model is
shown it."""

from pathlib import Path
from typing import Any

import pytest

from app_factory import checks_web, criteria
from app_factory.checks_web import WebChecker
from app_factory.config import Settings
from app_factory.plugs import CheckRequest

pytestmark = pytest.mark.browser

RUN = "run-r1"
PAGE = """<!DOCTYPE html><html><head><title>t</title></head><body>
<h1>Tasks</h1>
<ul id="list"><li>milk <button class="del">Delete</button></li></ul>
<button id="hello">Hello</button><p id="said"></p>
<script>
document.querySelector('.del').addEventListener('click', e => {
  if (confirm('Delete this task?')) e.target.closest('li').remove();
});
document.getElementById('hello').addEventListener('click', () => {
  alert('hi'); document.getElementById('said').textContent = 'greeted';
});
</script></body></html>"""


def _c(says: str, steps: list[dict[str, Any]], expect: list[dict[str, Any]]) -> dict[str, Any]:
    return {"says": says, "steps": steps, "expect": expect}


def test_dialogs_are_accepted(tmp_settings: Settings, tmp_path: Path) -> None:
    ws = tmp_path / "workspaces" / RUN
    ws.mkdir(parents=True)
    (ws / "index.html").write_text(PAGE)
    artifacts = tmp_settings.artifacts_dir / RUN
    artifacts.mkdir(parents=True)
    crits = criteria.validate_fixed(
        [
            _c(
                "Delete removes the task", [{"click": ".del"}], [{"count": "#list li", "equals": 0}]
            ),
            _c("Hello greets", [{"click": "#hello"}], [{"text": "#said", "contains": "greeted"}]),
        ]
    )
    req = CheckRequest(
        run_id=RUN, workspace=ws, round=0, artifacts=artifacts,
        data_dir=tmp_settings.data_dir, only=None, criteria=crits,
    )  # fmt: skip
    result = WebChecker().check(req)
    items = [i for i in result["items"] if i["name"].startswith(criteria.ITEM_PREFIX)]
    assert [i["passed"] for i in items] == [True, True], items
    assert result["passed"] is True
    # each dialog is recorded: kind, text, and the criterion it came up in
    assert result["dialogs"] == [
        {"kind": "confirm", "text": "Delete this task?", "where": "criterion:c01"},
        {"kind": "alert", "text": "hi", "where": "criterion:c02"},
    ]


def test_recorded_dialogs_are_checked_again_in_the_parent() -> None:
    raw = {
        "dialogs": [
            {"kind": "confirm", "text": "x" * 500, "where": "criterion:c01"},
            {"kind": "weird", "text": 3, "where": "y" * 99},
            "not a dialog",
        ]
        + [{"kind": "alert", "text": "a", "where": "page"}] * 30
    }
    got = checks_web._dialogs(raw)
    assert len(got) == checks_web.DIALOGS_MAX - 1  # the string is dropped
    assert got[0]["text"] == "x" * checks_web.DIALOG_TEXT_MAX
    assert got[1] == {"kind": "other", "text": "3", "where": "y" * 40}
    assert checks_web._dialogs(None) == [] and checks_web._dialogs({"dialogs": "x"}) == []
