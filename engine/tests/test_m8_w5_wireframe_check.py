"""W5: `wireframe-order` (ADR-014 section 4), information beside the gating checks.

It runs only in a full check with a wireframe (never in the probe or with `only=`), is left
out of `passed` and of the items, and comes back as `info: [{name, passed, detail}]`. It
matches each label at the innermost visible element whose text holds it (inputs also by
placeholder, value, aria-label or their `<label>`), each label once, only the listed
roles, and passes when 80 % of the labels are found in the wireframe's reading order.

Offline: the pages are local files in a temporary workspace, as in the other web checks.
"""

import json
import subprocess
from pathlib import Path
from typing import Any, ClassVar

import pytest

from app_factory import checks_web, criteria, webcheck, wireframe
from app_factory.check_names import (
    CHECK_NAMES,
    INFO_CHECKS,
    INFO_DETAIL_MAX,
    PROBE,
    TOOL_CHECK_NAMES,
    WIREFRAME_MS,
)
from app_factory.checks_web import FIXED_DETAIL_MAX, WebChecker
from app_factory.config import Settings
from app_factory.plugs import CheckRequest

pytestmark = pytest.mark.browser

RUN = "run-w5"
ORDER = "wireframe-order"

PAGE = """<!DOCTYPE html><html><head><title>t</title></head>
<body style="margin:0;font:16px sans-serif">
<div id="wrap" style="padding:20px">
  <p id="ghost" style="display:none">Total</p>
  <h1 id="title">Shopping list</h1>
  <div style="display:flex;gap:12px;align-items:flex-start">
    <input id="name" placeholder="Item name">
    <input id="qty"><label for="qty">Quantity</label>
    <input id="mail" aria-label="Email address">
    <input id="pre" value="Prefilled">
    <button id="add"><span id="add-label">Add item</span></button>
  </div>
  <p id="total">Total: 3</p>
  <p id="secret-wrap">Hello <span id="secret" style="display:none">Secret note</span></p>
  <div style="display:flex;align-items:flex-start;gap:40px">
    <span id="alpha" style="margin-top:5px">Alpha</span><span id="bravo">Bravo</span>
  </div>
  <div style="display:flex;align-items:flex-start;gap:40px">
    <span id="charlie" style="margin-top:30px">Charlie</span><span id="delta">Delta</span>
  </div>
</div>
</body></html>"""


def _box(role: str, label: str, row: int, col: int = 1, span: int = 1) -> dict[str, Any]:
    return {"id": "b00", "role": role, "label": label, "col": col, "span": span, "row": row,
            "rows": 1}  # fmt: skip


def _wf(*boxes: dict[str, Any]) -> dict[str, Any]:
    return {"name": "Plain", "why": "w", "boxes": list(boxes), "origin_rank": 1,
            "adjusted": False}  # fmt: skip


GOOD = _wf(
    _box("heading", "Shopping list", 1, 1, 12),
    _box("input", "Item name", 2, 1, 3),
    _box("input", "Quantity", 2, 4, 3),
    _box("button", "Add item", 2, 9, 3),
    _box("text", "Total", 3, 1, 12),
)


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "workspaces" / RUN
    ws.mkdir(parents=True)
    (ws / "index.html").write_text(PAGE)
    return ws


@pytest.fixture
def page(workspace: Path):
    with webcheck.session(workspace) as (pg, _):
        pg.goto((workspace / "index.html").resolve().as_uri(), wait_until="load")
        yield pg


def _top_left(page: Any, selector: str) -> tuple[float, float]:
    box = page.locator(selector).bounding_box()
    assert box is not None
    return box["y"], box["x"]


# --- the labels that take part ---


def test_labels_listed_roles_three_characters_each_once_in_reading_order() -> None:
    wf = _wf(
        _box("button", "Save", 3, 7),
        _box("heading", "Title", 1, 1),
        _box("input", "Name", 3, 1),
        _box("nav", "Menu", 2, 1),
        _box("text", "Hi", 4, 1),  # too short
        _box("text", "  ab  ", 4, 3),  # too short once stripped
        _box("list", "Items", 5, 1),  # role not listed
        _box("card", "Card", 6, 1),
        _box("image", "Logo", 7, 1),
        _box("table", "Rows", 8, 1),
        _box("footer", "Foot", 9, 1),
        _box("text", "title", 10, 1),  # the same label again (case ignored): once
        _box("text", "Save", 11, 1),  # repeated label: the first box keeps it
    )
    assert webcheck.wireframe_labels(wf) == ["Title", "Menu", "Name", "Save"]


@pytest.mark.parametrize(
    "raw",
    [
        None,
        "x",
        [],
        {"boxes": "x"},
        {"boxes": [1]},
        {"boxes": [{"role": "text", "label": 3, "row": 1, "col": 1}]},
        {"boxes": [{"role": "text", "label": "abc", "row": "1", "col": 1}]},
        {"boxes": [{"role": "text", "label": "abc", "row": True, "col": 1}]},
        {"boxes": [{"role": "text", "label": "x" * 61, "row": 1, "col": 1}]},
        {"boxes": [_box("text", "abc", 1)] * 31},
    ],
)
def test_bad_wireframe_is_refused_not_raised(raw: Any) -> None:
    assert webcheck.wireframe_labels(raw) is None


# --- where a label is found ---


def test_innermost_visible_element_hidden_skipped_inputs_matched(page: Any) -> None:
    found = webcheck.find_labels(
        page,
        ["Shopping list", "Total", "Item name", "Quantity", "Email address", "Prefilled",
         "Add item", "Secret note", "Nowhere"],
    )  # fmt: skip
    # the innermost element: the span inside the button, not the button, div or body
    assert found["Add item"] == _top_left(page, "#add-label")
    assert found["Shopping list"] == _top_left(page, "#title")
    # a hidden element is skipped: the visible paragraph after it is the match
    assert found["Total"] == _top_left(page, "#total")
    # inputs: by placeholder, by their <label>, by aria-label, by value
    assert found["Item name"] == _top_left(page, "#name")
    assert found["Quantity"] == _top_left(page, "#qty")
    assert found["Email address"] == _top_left(page, "#mail")
    assert found["Prefilled"] == _top_left(page, "#pre")
    # text only in a hidden element is not found, although body and its parent hold it
    assert found["Secret note"] is None
    assert found["Nowhere"] is None


def test_body_containment_does_not_match_every_label(page: Any) -> None:
    found = webcheck.find_labels(page, ["Shopping list", "Total", "Alpha"])
    body = _top_left(page, "body")
    wrap = _top_left(page, "#wrap")
    assert all(pos not in (body, wrap) for pos in found.values()), found
    assert len(set(found.values())) == 3


# --- how it decides ---


def test_reading_order_kept_passes(page: Any) -> None:
    assert webcheck.wireframe_order(page, GOOD) == (True, "ok")


def test_first_pair_out_of_order_fails(page: Any) -> None:
    wf = _wf(
        _box("heading", "Shopping list", 1, 1, 12),
        _box("button", "Add item", 2, 1, 3),
        _box("input", "Item name", 2, 5, 3),
        _box("text", "Total", 3, 1, 12),
    )
    passed, detail = webcheck.wireframe_order(page, wf)
    assert passed is False
    assert detail == "order Add item / Item name"


def test_within_8_px_is_the_same_row_then_left(page: Any) -> None:
    # Alpha sits 5 px lower than Bravo: same row, Alpha is left, so Alpha comes first
    assert webcheck.wireframe_order(
        page, _wf(_box("text", "Alpha", 1, 1), _box("text", "Bravo", 1, 7))
    ) == (True, "ok")
    # Charlie sits 30 px lower than Delta: Delta's row comes first
    passed, detail = webcheck.wireframe_order(
        page, _wf(_box("text", "Charlie", 1, 1), _box("text", "Delta", 1, 7))
    )
    assert (passed, detail) == (False, "order Charlie / Delta")


def test_eighty_percent_found_passes_less_fails_naming_the_missing(page: Any) -> None:
    four_of_five = _wf(
        _box("heading", "Shopping list", 1),
        _box("input", "Item name", 2, 1),
        _box("button", "Add item", 2, 9),
        _box("text", "Total", 3),
        _box("text", "Nowhere", 4),
    )
    passed, detail = webcheck.wireframe_order(page, four_of_five)
    assert passed is True and detail == "missing Nowhere"
    three_of_four = _wf(
        _box("heading", "Shopping list", 1),
        _box("button", "Add item", 2),
        _box("text", "Total", 3),
        _box("text", "Nowhere", 4),
    )
    assert webcheck.wireframe_order(page, three_of_four) == (False, "missing Nowhere")


def test_missing_and_out_of_order_detail_names_them(page: Any) -> None:
    wf = _wf(
        _box("text", "Total", 1),
        _box("heading", "Shopping list", 2),
        _box("text", "Nowhere at all here", 3),
        _box("text", "Neither this one", 4),
    )
    passed, detail = webcheck.wireframe_order(page, wf)
    full = "missing Nowhere at all here, Neither this one; order Total / Shopping list"
    assert passed is False and detail == full


def test_detail_is_cut_to_info_detail_max(page: Any) -> None:
    # W1 correction: info details use INFO_DETAIL_MAX (200), not the fixed checks' 20
    assert INFO_DETAIL_MAX == 200 and FIXED_DETAIL_MAX == 20
    long = [f"{chr(65 + n)} label that is not on the page at all, number {n}" for n in range(5)]
    wf = _wf(_box("text", "Total", 1), *(_box("text", s, n + 2) for n, s in enumerate(long)))
    passed, detail = webcheck.wireframe_order(page, wf)
    full = "missing " + ", ".join(long)
    assert len(full) > INFO_DETAIL_MAX
    assert passed is False and detail == full[:INFO_DETAIL_MAX]


def test_no_labels_passes(page: Any) -> None:
    wf = _wf(_box("card", "A card", 1), _box("image", "Logo", 2), _box("text", "ab", 3))
    assert webcheck.wireframe_order(page, wf) == (True, "no labels")


# --- the full check: information, never a gate ---


def _request(settings: Settings, ws: Path, crits: list[dict[str, Any]], wireframe: Any,
             only: str | None = None) -> CheckRequest:  # fmt: skip
    artifacts = settings.artifacts_dir / RUN
    artifacts.mkdir(parents=True, exist_ok=True)
    return CheckRequest(
        run_id=RUN, workspace=ws, round=0, artifacts=artifacts, data_dir=settings.data_dir,
        only=only, criteria=crits, wireframe=wireframe,
    )  # fmt: skip


LAYOUT = wireframe.validate([GOOD])[0][0]
"""`GOOD` as the `wireframe.Layout` the engine sends (W1)."""


BAD_ORDER = _wf(_box("text", "Total", 1), _box("heading", "Shopping list", 2))


def test_full_check_reports_info_and_passed_ignores_it(
    tmp_settings: Settings, workspace: Path
) -> None:
    crits = criteria.validate_fixed(
        [{"says": "title", "steps": [], "expect": [{"visible": "#title"}]}]
    )
    result = WebChecker().check(_request(tmp_settings, workspace, crits, BAD_ORDER))
    names = [i["name"] for i in result["items"]]
    assert names == [*CHECK_NAMES, "criterion:c01"] and ORDER not in names
    assert result["passed"] is True
    assert result["info"] == [
        {"name": ORDER, "passed": False, "detail": "order Total / Shopping list"}
    ]
    # a pydantic layout (model_dump) works the same, and passes here
    result = WebChecker().check(_request(tmp_settings, workspace, [], LAYOUT))
    assert result["passed"] is True
    assert result["info"] == [{"name": ORDER, "passed": True, "detail": "ok"}]


def test_bad_wireframe_gives_a_failed_info_item(tmp_settings: Settings, workspace: Path) -> None:
    result = WebChecker().check(_request(tmp_settings, workspace, [], {"boxes": "nope"}))
    assert result["passed"] is True
    assert result["info"] == [{"name": ORDER, "passed": False, "detail": "invalid wireframe"}]


def test_no_wireframe_no_info(tmp_settings: Settings, workspace: Path) -> None:
    result = WebChecker().check(_request(tmp_settings, workspace, [], None))
    assert result["passed"] is True and result["info"] == []


def test_probe_and_only_never_run_it(tmp_path: Path, workspace: Path) -> None:
    for only in (PROBE, "has-content"):
        got = webcheck.run_checks(workspace, tmp_path, 0, only, lambda _: None, [], BAD_ORDER)
        assert got["info"] == [], only
        assert ORDER not in [i["name"] for i in got["items"]]
    full = webcheck.run_checks(workspace, tmp_path, 0, None, lambda _: None, [], BAD_ORDER)
    assert [i["name"] for i in full["info"]] == [ORDER]
    assert full["passed"] is True


def test_it_is_not_a_check_name() -> None:
    assert INFO_CHECKS == (ORDER,)
    assert ORDER not in CHECK_NAMES and ORDER not in TOOL_CHECK_NAMES
    # the subprocess refuses it as a single check
    assert webcheck.main(["ws", "art", "0", ORDER]) == 2


# --- no browser: `Popen` is faked ---


class _FakePopen:
    seen: ClassVar[dict[str, Any]] = {}
    out = ""
    pid = 0

    def __init__(self, args: list[str], **kw: Any) -> None:
        _FakePopen.seen = {"args": args, "kw": kw}

    def communicate(self, input: str | None = None, timeout: float | None = None):
        _FakePopen.seen["input"] = input
        _FakePopen.seen["timeout"] = timeout
        return _FakePopen.out, ""


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> type[_FakePopen]:
    _FakePopen.out = ""
    _FakePopen.seen = {}
    monkeypatch.setattr(subprocess, "Popen", _FakePopen)
    return _FakePopen


def _sent(fake: type[_FakePopen]) -> Any:
    """What the last check wrote to the child's stdin, parsed."""
    return json.loads(fake.seen["input"])


def test_stdin_holds_criteria_and_wireframe(
    tmp_settings: Settings, workspace: Path, fake: type[_FakePopen]
) -> None:
    crits = criteria.validate_fixed(
        [{"says": "title", "steps": [], "expect": [{"visible": "#title"}]}]
    )
    WebChecker().check(_request(tmp_settings, workspace, crits, LAYOUT))
    assert fake.seen["kw"]["stdin"] == subprocess.PIPE
    assert _sent(fake) == {"criteria": crits, "wireframe": LAYOUT.model_dump(mode="json")}
    WebChecker().check(_request(tmp_settings, workspace, [], GOOD))
    assert _sent(fake) == {"criteria": [], "wireframe": GOOD}
    # neither: stdin stays closed, which the child reads as both absent
    WebChecker().check(_request(tmp_settings, workspace, [], None))
    assert fake.seen["input"] is None and fake.seen["kw"]["stdin"] == subprocess.DEVNULL
    # the probe gets the criteria, never the wireframe; a single check gets nothing
    WebChecker().check(_request(tmp_settings, workspace, crits, GOOD, only=PROBE))
    assert _sent(fake) == {"criteria": crits, "wireframe": None}
    WebChecker().check(_request(tmp_settings, workspace, crits, GOOD, only="has-content"))
    assert fake.seen["input"] is None and fake.seen["kw"]["stdin"] == subprocess.DEVNULL
    # a request without the field (before W1) sends null
    plain = CheckRequest(
        run_id=RUN, workspace=workspace, round=0, artifacts=tmp_settings.artifacts_dir / RUN,
        data_dir=tmp_settings.data_dir, criteria=crits,
    )  # fmt: skip
    WebChecker().check(plain)
    assert _sent(fake) == {"criteria": crits, "wireframe": None}


def test_info_from_the_child_is_checked_again(
    tmp_settings: Settings, workspace: Path, fake: type[_FakePopen]
) -> None:
    items = [{"name": n, "passed": True, "detail": "ok"} for n in CHECK_NAMES]
    child = {
        "passed": True, "items": items, "screenshot": None, "review_image": None,
        "dialogs": [],
        "info": [
            {"name": "other", "passed": True, "detail": "x"},
            "junk",
            {"name": ORDER, "passed": "yes", "detail": "y" * 299},
            {"name": ORDER, "passed": True, "detail": "again"},
        ],
    }  # fmt: skip
    fake.out = json.dumps({"result": child}) + "\n"
    result = WebChecker().check(_request(tmp_settings, workspace, [], GOOD))
    assert result["passed"] is True
    assert result["info"] == [{"name": ORDER, "passed": False, "detail": "y" * INFO_DETAIL_MAX}]
    # the child never answered: the wireframe item is "not run", the gate is unchanged
    fake.out = ""
    result = WebChecker().check(_request(tmp_settings, workspace, [], GOOD))
    assert result["info"] == [{"name": ORDER, "passed": False, "detail": "not run"}]
    # no wireframe: no info, whatever the child says
    fake.out = json.dumps({"result": child}) + "\n"
    assert WebChecker().check(_request(tmp_settings, workspace, [], None))["info"] == []
    assert checks_web._info(None, True) == [{"name": ORDER, "passed": False, "detail": "not run"}]


# --- review fix 3: the wireframe check's budget in the timeout, its deadline per element ---


def test_the_timeout_grows_with_a_wireframe_and_not_without(
    tmp_settings: Settings, workspace: Path, fake: type[_FakePopen]
) -> None:
    extra = WIREFRAME_MS / 1000
    assert checks_web.timeout_for(0, 60.0, wireframe=True) == 60.0 + extra
    assert checks_web.timeout_for(12, 60.0, wireframe=True) == 150.0 + extra
    assert checks_web.timeout_for(2, 60.0) == 60.0
    crits = criteria.validate_fixed(
        [{"says": "title", "steps": [], "expect": [{"visible": "#title"}]}]
    )
    plain = checks_web.timeout_for(1, WebChecker.timeout)
    WebChecker().check(_request(tmp_settings, workspace, crits, LAYOUT))
    assert fake.seen["timeout"] == plain + extra
    WebChecker().check(_request(tmp_settings, workspace, crits, None))
    assert fake.seen["timeout"] == plain
    # the probe never sends the wireframe, so it gets no more time
    WebChecker().check(_request(tmp_settings, workspace, crits, LAYOUT, only=PROBE))
    assert fake.seen["timeout"] == plain


class _Handle:
    """A stand-in for Playwright's JS and element handles, enough for `find_labels`."""

    def __init__(self, props: dict[str, Any] | None = None, el: Any = None) -> None:
        self.props = props or {}
        self.el = el

    def get_properties(self) -> dict[str, Any]:
        return self.props

    def as_element(self) -> Any:
        return self.el

    def dispose(self) -> None:
        pass


def test_the_deadline_is_checked_inside_a_label_s_elements(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    clock = [0.0]
    asked: list[int] = []

    class _El:
        def __init__(self, n: int) -> None:
            self.n = n

        def is_visible(self) -> bool:
            asked.append(self.n)
            clock[0] = 200.0  # each visibility question is slow
            return True

        def bounding_box(self) -> dict[str, float]:
            return {"x": 0.0, "y": 0.0}

    elements = {str(i): _Handle(el=_El(i)) for i in range(3)}

    class _Page:
        def evaluate_handle(self, _js: str, _labels: Any) -> _Handle:
            return _Handle({"0": _Handle(elements)})

        def evaluate(self, _js: str, _els: Any) -> int:
            return 0

    monkeypatch.setattr(webcheck.time, "monotonic", lambda: clock[0])
    with pytest.raises(webcheck.PlaywrightTimeout):
        webcheck.find_labels(_Page(), ["Shopping list"], deadline=100.0)  # type: ignore[arg-type]
    assert asked == [0]
