"""G2: `webcheck.py` runs a spec's criteria on a fixture page (ADR-009 sections 1 and 3).

Offline: the fixture is a local file in a temporary workspace. One fixture page (a list:
typing in the input and pressing Enter or clicking Add appends an `li`, saved in
localStorage) serves every test. Criteria reach the subprocess on stdin; details name the
failing part by index and kind, never page text.
"""

import json
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any, ClassVar

import pytest

from app_factory import checks_web, criteria, webcheck
from app_factory.check_names import CHECK_NAMES, PROBE
from app_factory.checks_web import WebChecker
from app_factory.config import Settings
from app_factory.plugs import CheckRequest
from proc import own_chrome_pids

pytestmark = pytest.mark.browser

RUN = "run-g2"
MARKER = "ZEBRA-PAGE-TEXT-4417"

PAGE = f"""<!DOCTYPE html><html><head><title>t</title></head><body>
<h1>Shopping</h1>
<p id="secret">{MARKER}</p>
<p id="hidden" style="display:none">{MARKER}</p>
<input id="item"><button id="add">Add</button>
<ul id="list"></ul>
<script>
const list = document.getElementById('list');
const input = document.getElementById('item');
const load = () => JSON.parse(localStorage.getItem('items') || '[]');
function render() {{
  list.innerHTML = '';
  for (const t of load()) {{
    const li = document.createElement('li'); li.textContent = t; list.appendChild(li);
  }}
}}
function add() {{
  const v = input.value.trim();
  if (!v) return;
  const items = load(); items.push(v);
  localStorage.setItem('items', JSON.stringify(items));
  input.value = ''; render();
}}
document.getElementById('add').addEventListener('click', add);
input.addEventListener('keydown', e => {{ if (e.key === 'Enter') add(); }});
render();
// buttons b1..b8 appear one every 1.2 s (the per-criterion budget test)
for (let i = 1; i <= 8; i++) setTimeout(() => {{
  const b = document.createElement('button'); b.id = 'b' + i; b.textContent = 'b';
  document.body.appendChild(b);
}}, 1200 * i);
</script></body></html>"""


def _c(says: str, expect: list[dict[str, Any]], steps: list[dict[str, Any]] | None = None):
    return {"says": says, "steps": steps or [], "expect": expect}


ADD_MILK = [{"fill": "#item", "value": "milk"}, {"click": "#add"}]

# (criterion, expected passed, expected detail); ids c01.. in this order
CASES: list[tuple[dict[str, Any], bool, str]] = [
    # actions: fill + click, fill + press, reload keeps localStorage within a criterion
    (
        _c(
            "click adds",
            [{"count": "li", "equals": 1}, {"text": "li", "contains": "milk"}, {"visible": "li"}],
            ADD_MILK,
        ),
        True,
        "",
    ),
    (
        _c(
            "enter adds and reload keeps",
            [{"count": "#list li", "equals": 1}, {"text": "#list", "contains": "eggs"}],
            [
                {"fill": "#item", "value": "eggs"},
                {"press": "#item", "key": "Enter"},
                {"reload": True},
            ],
        ),
        True,
        "",
    ),
    # fresh context: what c01 and c02 saved is gone
    (_c("starts empty", [{"count": "li", "equals": 0}]), True, ""),
    (_c("absent passes", [{"absent": "#hidden"}, {"absent": "li"}]), True, ""),
    # each expectation kind failing
    (
        _c("visible fails", [{"visible": "h1"}, {"visible": "#nope"}]),
        False,
        "expect 2 visible: not found",
    ),
    (_c("hidden is not visible", [{"visible": "#hidden"}]), False, "expect 1 visible: not visible"),
    (_c("absent fails", [{"absent": "h1"}]), False, "expect 1 absent: present"),
    (
        _c("text fails", [{"text": "#secret", "contains": "nothere"}]),
        False,
        "expect 1 text: no match",
    ),
    (_c("count fails", [{"count": "li", "equals": 3}], ADD_MILK), False, "expect 1 count: 1"),
    # actions failing on a missing element
    (
        _c(
            "click fails",
            [{"visible": "h1"}],
            [{"fill": "#item", "value": "x"}, {"click": "#missing"}],
        ),
        False,
        "step 2 click: timeout",
    ),
    (
        _c("fill fails", [{"visible": "h1"}], [{"fill": "#missing", "value": "x"}]),
        False,
        "step 1 fill: timeout",
    ),
    (
        _c("press fails", [{"visible": "h1"}], [{"press": "#missing", "key": "Enter"}]),
        False,
        "step 1 press: timeout",
    ),
    # a selector Playwright cannot parse is an error, never a crash
    (_c("bad css", [{"visible": "div["}]), False, "expect 1 visible: error"),
]


def _chrome_left() -> set[int]:
    return own_chrome_pids()


@pytest.fixture(autouse=True)
def _no_chromium_left() -> Iterator[None]:
    before = _chrome_left()
    yield
    deadline = time.monotonic() + 5
    while _chrome_left() - before and time.monotonic() < deadline:
        time.sleep(0.1)
    assert not (_chrome_left() - before), "a Chromium process outlived the check"


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "workspaces" / RUN
    ws.mkdir(parents=True)
    (ws / "index.html").write_text(PAGE)
    return ws


def _request(
    settings: Settings, ws: Path, crits: list[dict[str, Any]], only: str | None = None
) -> CheckRequest:
    artifacts = settings.artifacts_dir / RUN
    artifacts.mkdir(parents=True, exist_ok=True)
    return CheckRequest(
        run_id=RUN,
        workspace=ws,
        round=0,
        artifacts=artifacts,
        data_dir=settings.data_dir,
        only=only,
        criteria=crits,
    )


def _crit_items(result: dict[str, Any]) -> list[dict[str, Any]]:
    return [i for i in result["items"] if i["name"].startswith(criteria.ITEM_PREFIX)]


# --- real Chromium ---


def test_full_run_runs_every_criterion_after_the_fixed_checks(
    tmp_settings: Settings, workspace: Path
) -> None:
    crits = criteria.validate_fixed([c for c, _, _ in CASES])
    req = _request(tmp_settings, workspace, crits)
    result = WebChecker().check(req)
    names = [i["name"] for i in result["items"]]
    assert names == [*CHECK_NAMES, *(criteria.item_name(c["id"]) for c in crits)]
    for name in CHECK_NAMES:
        assert result["items"][names.index(name)]["passed"] is True, name
    got = [(i["passed"], i["detail"]) for i in _crit_items(result)]
    assert got == [(p, d) for _, p, d in CASES]
    assert result["passed"] is False
    # details are short and carry no page text
    assert all(len(i["detail"]) <= criteria.DETAIL_MAX for i in result["items"])
    assert MARKER not in json.dumps(result)
    # a full run still writes the screenshots
    assert result["screenshot"] == f"artifacts/{RUN}/screenshot-r0.png"
    assert (req.artifacts / "screenshot-r0.png").is_file()
    assert (req.artifacts / "review-r0.jpg").is_file()


def test_probe_runs_fixed_checks_and_criteria_without_screenshots(
    tmp_settings: Settings, workspace: Path
) -> None:
    crits = criteria.validate_fixed([CASES[0][0], CASES[2][0]])
    req = _request(tmp_settings, workspace, crits, only=PROBE)
    result = WebChecker().check(req)
    assert [i["name"] for i in result["items"]] == [
        *CHECK_NAMES,
        "criterion:c01",
        "criterion:c02",
    ]
    assert result["passed"] is True
    assert result["screenshot"] is None and result["review_image"] is None
    assert not list(req.artifacts.iterdir())


def test_a_single_fixed_check_runs_no_criteria(tmp_settings: Settings, workspace: Path) -> None:
    crits = criteria.validate_fixed([CASES[4][0]])
    result = WebChecker().check(_request(tmp_settings, workspace, crits, only="has-content"))
    assert [i["name"] for i in result["items"]] == ["has-content"]
    assert result["passed"] is True


def test_a_tampered_list_is_refused_and_xpath_never_runs(
    tmp_settings: Settings, workspace: Path
) -> None:
    """`//li` would count 0 as XPath on the fresh page and pass. `criteria.parse` refuses
    it in the subprocess, so every criterion fails as `invalid` and none runs."""
    good = criteria.validate_fixed([CASES[2][0]])[0]
    tampered = {"id": "c02", "says": "x", "steps": [], "expect": [{"count": "//li", "equals": 0}]}
    result = WebChecker().check(_request(tmp_settings, workspace, [good, tampered], only=PROBE))
    assert _crit_items(result) == [
        {"name": "criterion:c01", "passed": False, "detail": "invalid"},
        {"name": "criterion:c02", "passed": False, "detail": "invalid"},
    ]
    assert result["passed"] is False


def test_criteria_use_the_css_engine_and_keep_to_the_budget(
    workspace: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """In this process (to shrink the budget): every selector goes through
    `criteria.playwright_selector`; clicks that each wait 1.2 s for their button run out of
    a 3 s criterion budget as `criterion: timeout`, in about that time."""
    seen: list[str] = []
    real = criteria.playwright_selector

    def spy(selector: str) -> str:
        seen.append(selector)
        return real(selector)

    monkeypatch.setattr(criteria, "playwright_selector", spy)
    monkeypatch.setattr(webcheck, "CRITERION_MS", 3000)
    crits = criteria.validate_fixed(
        [
            _c("slow", [{"visible": "h1"}], [{"click": f"#b{i}"} for i in range(1, 9)]),
            _c("fast", [{"count": "li", "equals": 0}]),
        ]
    )
    emitted: list[dict[str, Any]] = []
    started = time.monotonic()
    result = webcheck.run_checks(workspace, tmp_path, 0, PROBE, emitted.append, crits)
    elapsed = time.monotonic() - started
    crit = _crit_items(result)
    assert crit[0] == {"name": "criterion:c01", "passed": False, "detail": "criterion: timeout"}
    assert crit[1]["passed"] is True
    assert elapsed < 10, elapsed
    assert seen[:3] == ["#b1", "#b2", "#b3"] and "li" in seen
    # each item was emitted as it finished, criteria included
    assert [e["item"]["name"] for e in emitted] == [i["name"] for i in result["items"]]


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


def _n(n: int) -> list[dict[str, Any]]:
    if n == 0:
        return []
    return criteria.validate_fixed(
        [_c(f"{MARKER} {i}", [{"text": "#secret", "contains": MARKER}]) for i in range(n)]
    )


def test_criteria_go_on_stdin_never_in_argv(
    tmp_settings: Settings, workspace: Path, fake: type[_FakePopen]
) -> None:
    crits = _n(2)
    req = _request(tmp_settings, workspace, crits)
    WebChecker().check(req)
    args, kw = fake.seen["args"], fake.seen["kw"]
    assert args[4:] == [str(workspace), str(req.artifacts), "0"]
    assert MARKER not in json.dumps(args)
    assert kw["stdin"] == subprocess.PIPE
    # ADR-014 section 4: the criteria sit beside the (here absent) wireframe
    assert json.loads(fake.seen["input"]) == {"criteria": crits, "wireframe": None}

    WebChecker().check(_request(tmp_settings, workspace, crits, only=PROBE))
    assert fake.seen["args"][4:] == [str(workspace), str(req.artifacts), "0", PROBE]
    assert json.loads(fake.seen["input"]) == {"criteria": crits, "wireframe": None}

    WebChecker().check(_request(tmp_settings, workspace, crits, only="has-content"))
    assert fake.seen["input"] is None and fake.seen["kw"]["stdin"] == subprocess.DEVNULL


def test_an_unknown_only_is_refused(
    tmp_settings: Settings, workspace: Path, fake: type[_FakePopen]
) -> None:
    result = WebChecker().check(_request(tmp_settings, workspace, _n(1), only="other"))
    assert result == {
        "passed": False,
        "items": [],
        "screenshot": None,
        "review_image": None,
        "dialogs": [],
        "info": [],
    }
    assert fake.seen == {}


@pytest.mark.parametrize(("n", "seconds"), [(0, 60), (3, 60), (4, 70), (12, 150), (20, 150)])
def test_the_timeout_grows_with_the_count(
    tmp_settings: Settings, workspace: Path, fake: type[_FakePopen], n: int, seconds: float
) -> None:
    WebChecker().check(_request(tmp_settings, workspace, _n(n)))
    assert fake.seen["timeout"] == seconds
    assert checks_web.timeout_for(n, checks_web.TIMEOUT_SECONDS) == seconds


def test_missing_and_long_details(
    tmp_settings: Settings, workspace: Path, fake: type[_FakePopen]
) -> None:
    """A criterion missing from the output is `error` (first missing) or `not run`;
    criterion details are cut at 60, fixed checks keep 20."""
    long = "x" * 100
    lines = [{"item": {"name": n, "passed": True, "detail": long}} for n in CHECK_NAMES]
    lines.append({"item": {"name": "criterion:c01", "passed": False, "detail": long}})
    fake.out = "\n".join(json.dumps(x) for x in lines)
    result = WebChecker().check(_request(tmp_settings, workspace, _n(3), only=PROBE))
    items = result["items"]
    assert [len(i["detail"]) for i in items[:5]] == [20] * 5
    assert items[5] == {"name": "criterion:c01", "passed": False, "detail": "x" * 60}
    assert items[6] == {"name": "criterion:c02", "passed": False, "detail": "error"}
    assert items[7] == {"name": "criterion:c03", "passed": False, "detail": "not run"}
    assert result["passed"] is False
