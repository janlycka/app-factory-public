"""The `web-small` browser checks, run as a subprocess (ADR-005 sections 3 and 10):

    python -P -m app_factory.webcheck <workspace> <artifacts> <round> [<only>]

Opens the workspace's `index.html` in Playwright's headless Chromium at 1280x800 and
checks the five items of `check_names.CHECK_NAMES`, in that order. No network: the browser
context is offline, service workers are blocked, every request goes through
`context.route` and is served only when it is a `file://` URL whose resolved path lies
inside the resolved workspace (`plugs.contained_path`, looked up through its module);
anything else (http, https, a symlink pointing out, a WebSocket, a popup's navigation) is
aborted and counted. Popups are closed when they open.

Output on stdout, one JSON object per line: `{"item": {...}}` as each item finishes (so the
caller keeps what was reached if it has to kill this process), then
`{"result": {"passed", "items", "screenshot", "review_image"}}`, where the two images are
file names inside the artifacts folder, or null. Details are counts or fixed words, never
page text.

Criteria (ADR-009 section 1): `<only>` may also be `criteria`, the progress probe (the five
fixed checks without screenshots, then every criterion). A full run and the probe read the
stored criteria as JSON on stdin (never argv), re-validate them with `criteria.parse` (any
invalid one: every criterion fails as `invalid`), and run each on a fresh browser context
and page load: steps in order, then expectations, 2 s per part and 10 s per criterion.
Selectors always go through `criteria.playwright_selector` (`css=`). A criterion's item is
`criterion:<id>`; its detail names the first failing part by index and kind.

Wireframe (ADR-014 section 4): stdin is `{"criteria": [...], "wireframe": {...} | null}`.
A full run with a wireframe adds `info: [{name, passed, detail}]` beside `items`:
`wireframe-order`, information only (never in `items` or `passed`, never in the probe or a
single check). See `wireframe_order`.
"""

import json
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from itertools import pairwise
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from playwright.sync_api import (
    Browser,
    ElementHandle,
    Locator,
    Page,
    Route,
    WebSocketRoute,
    sync_playwright,
)
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeout

from app_factory import criteria, plugs
from app_factory.check_names import (
    CHECK_NAMES,
    INFO_DETAIL_MAX,
    PROBE,
    WIREFRAME_MS,
    WIREFRAME_ORDER,
)
from app_factory.checks_web import (
    DIALOG_KINDS,
    DIALOG_TEXT_MAX,
    DIALOGS_MAX,
    criterion_names,
)
from app_factory.errors import WorkspaceEscapeError

VIEWPORT = {"width": 1280, "height": 800}
MAX_SHOT_HEIGHT = 2400
"""The full-page screenshot is clipped to 1280 x this."""
NAV_MS = 10_000
SHOT_MS = 10_000
SETTLE_MS = 500
"""After `load`, how long late console errors and requests are still counted."""
ACTION_MS = 2_000
"""A criterion's step or expectation waits at most this long (ADR-009 section 1)."""
CRITERION_MS = 10_000
"""A criterion's whole budget: page load, steps and expectations."""
POLL_MS = 100
JPEG_QUALITY = 70
JPEG_FALLBACK_QUALITY = 40
JPEG_LIMIT = 1_000_000
LAUNCH_ARGS = ["--force-webrtc-ip-handling-policy=disable_non_proxied_udp"]
"""No WebRTC UDP outside a proxy (ADR-005 10.1). Chromium's own sandbox is off on this
machine (10.3, question 31): Playwright's default `chromium_sandbox=False`."""


@dataclass
class Counts:
    blocked: int = 0
    console_errors: int = 0
    page_errors: int = 0
    dialogs: list[dict[str, str]] = field(default_factory=list)


def served_file(root: Path, url: str) -> Path | None:
    """The file a `file://` URL names, resolved, if it lies inside `root` and is a file;
    else None (the request is then aborted)."""
    parsed = urlparse(url)
    if parsed.scheme != "file" or parsed.netloc not in ("", "localhost"):
        return None
    try:
        target = plugs.contained_path(root, unquote(parsed.path))
        return target if target.is_file() else None
    except (WorkspaceEscapeError, ValueError, OSError):
        return None


def _offline_page(browser: Browser, root: Path, counts: Counts, scale: float = 1.0) -> Page:
    """A page in a new offline, routed browser context of `browser` (every request served
    only from inside `root`, popups closed), counting into `counts`. `scale` is the
    context's device scale factor (the pitch's previews, M23 P4)."""
    context = browser.new_context(
        viewport={"width": VIEWPORT["width"], "height": VIEWPORT["height"]},
        device_scale_factor=scale,
        offline=True,
        service_workers="block",
        accept_downloads=False,
    )
    context.set_default_timeout(NAV_MS)
    context.set_default_navigation_timeout(NAV_MS)

    def on_route(route: Route) -> None:
        target = served_file(root, route.request.url)
        if target is None:
            counts.blocked += 1
            route.abort()
        else:
            route.fulfill(path=target)

    def on_websocket(ws: WebSocketRoute) -> None:
        counts.blocked += 1  # never connected to a server
        ws.close()

    context.route("**/*", on_route)
    context.route_web_socket("**/*", on_websocket)
    main: list[Page] = []

    def on_page(new: Page) -> None:
        if main and new is not main[0]:
            with suppress(PlaywrightError):
                new.close()

    context.on("page", on_page)
    page = context.new_page()
    main.append(page)

    def on_console(msg: Any) -> None:
        if msg.type == "error":
            counts.console_errors += 1

    def on_page_error(_: Any) -> None:
        counts.page_errors += 1

    def on_dialog(dialog: Any) -> None:
        # Round 1 of evaluation C (question 53): accept, as a person clicking OK would.
        # Playwright dismisses an unhandled dialog, which read a confirmed delete as kept.
        with suppress(Exception):
            kind = str(dialog.type)
            counts.dialogs.append(
                {
                    "kind": kind if kind in DIALOG_KINDS else "other",
                    "text": str(dialog.message)[:DIALOG_TEXT_MAX],
                }
            )
        with suppress(PlaywrightError):
            dialog.accept()

    page.on("console", on_console)
    page.on("pageerror", on_page_error)
    page.on("dialog", on_dialog)
    return page


@contextmanager
def browser_for(workspace: Path, scale: float = 1.0) -> Iterator[Callable[[Counts], Page]]:
    """A launched browser, as a maker of offline pages for `workspace` (each in a fresh
    context). The browser is closed on exit."""
    root = workspace.resolve()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=LAUNCH_ARGS)
        try:
            yield lambda counts: _offline_page(browser, root, counts, scale)
        finally:
            browser.close()


@contextmanager
def session(workspace: Path) -> Iterator[tuple[Page, Counts]]:
    """A page in an offline, routed browser context, and its counters. The browser is
    closed on exit."""
    counts = Counts()
    with browser_for(workspace) as new_page:
        yield new_page(counts), counts


def _screenshots(page: Page, artifacts: Path, round_: int) -> tuple[str | None, str | None]:
    """The full-page PNG (clipped to 1280x2400) and the viewport JPEG for the reviewer
    (quality 70, else 40 when over 1 MB, else none). File names, or None on failure."""
    png: str | None = None
    jpg: str | None = None
    try:
        height = int(page.evaluate("() => document.documentElement.scrollHeight") or 1)
        height = max(1, min(MAX_SHOT_HEIGHT, height))
        name = f"screenshot-r{round_}.png"
        page.screenshot(
            path=artifacts / name,
            full_page=True,
            clip={"x": 0, "y": 0, "width": VIEWPORT["width"], "height": height},
            timeout=SHOT_MS,
        )
        png = name
    except (PlaywrightError, ValueError, TypeError):
        pass
    try:
        for quality in (JPEG_QUALITY, JPEG_FALLBACK_QUALITY):
            data = page.screenshot(type="jpeg", quality=quality, timeout=SHOT_MS)
            if len(data) <= JPEG_LIMIT:
                name = f"review-r{round_}.jpg"
                (artifacts / name).write_bytes(data)
                jpg = name
                break
    except (PlaywrightError, OSError):
        pass
    return png, jpg


class _Fail(Exception):
    """A criterion's first failing part; `detail` is index and kind only."""

    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


def _remaining_ms(deadline: float) -> float:
    return (deadline - time.monotonic()) * 1000


def _part_ms(deadline: float) -> tuple[float, bool]:
    """The timeout for the next part: the action timeout, or what is left of the
    criterion's budget, and whether the budget cut it."""
    left = _remaining_ms(deadline)
    if left <= 0:
        raise _Fail("criterion: timeout")
    return min(float(ACTION_MS), left), left < ACTION_MS


def _step(page: Page, step: criteria.Action, timeout: float) -> None:
    if isinstance(step, criteria.Reload):
        page.reload(wait_until="load", timeout=timeout)
        return
    if isinstance(step, criteria.Fill):
        page.locator(criteria.playwright_selector(step.fill)).first.fill(
            step.value, timeout=timeout
        )
    elif isinstance(step, criteria.Click):
        page.locator(criteria.playwright_selector(step.click)).first.click(timeout=timeout)
    else:
        page.locator(criteria.playwright_selector(step.press)).first.press(
            step.key, timeout=timeout
        )


def _kind(part: criteria.Action | criteria.Expectation) -> str:
    """The part's kind: its first field name (`fill`, `click`, `visible`, ...)."""
    return next(iter(type(part).model_fields))


def _visible(loc: Locator) -> int:
    return sum(1 for el in loc.all() if el.is_visible())


def _expect_once(page: Page, exp: criteria.Expectation) -> str | None:
    """None when `exp` holds now, else why not (a fixed word or a count)."""
    if isinstance(exp, criteria.Visible):
        loc = page.locator(criteria.playwright_selector(exp.visible))
        if _visible(loc):
            return None
        return "not visible" if loc.count() else "not found"
    if isinstance(exp, criteria.Absent):
        loc = page.locator(criteria.playwright_selector(exp.absent))
        return "present" if _visible(loc) else None
    if isinstance(exp, criteria.Text):
        loc = page.locator(criteria.playwright_selector(exp.text))
        texts = loc.all_inner_texts()
        if any(exp.contains in t for t in texts):
            return None
        return "no match" if texts else "not found"
    loc = page.locator(criteria.playwright_selector(exp.count))
    found = loc.count()
    return None if found == exp.equals else str(found)


def _expect(page: Page, exp: criteria.Expectation, timeout: float) -> str | None:
    """Wait up to `timeout` ms for `exp` to hold; the last reason it did not, or None."""
    until = time.monotonic() + timeout / 1000
    while True:
        why = _expect_once(page, exp)
        if why is None or time.monotonic() >= until:
            return why
        page.wait_for_timeout(POLL_MS)


def run_criterion(
    new_page: Callable[[Counts], Page],
    url: str,
    crit: criteria.Criterion,
    counts: Counts | None = None,
) -> str:
    """Run one criterion on a fresh context and page load of `url`: "" when it passed,
    else the first failing part by index and kind (never page text)."""
    deadline = time.monotonic() + CRITERION_MS / 1000
    page = new_page(counts if counts is not None else Counts())
    try:
        try:
            page.goto(url, wait_until="load", timeout=max(1.0, _remaining_ms(deadline)))
        except PlaywrightTimeout:
            raise _Fail("criterion: timeout") from None
        except PlaywrightError:
            raise _Fail("load: error") from None
        for n, step in enumerate(crit.steps, 1):
            timeout, cut = _part_ms(deadline)
            try:
                _step(page, step, timeout)
            except PlaywrightTimeout:
                raise _Fail(
                    "criterion: timeout" if cut else f"step {n} {_kind(step)}: timeout"
                ) from None
            except PlaywrightError:
                raise _Fail(f"step {n} {_kind(step)}: error") from None
        for n, exp in enumerate(crit.expect, 1):
            timeout, cut = _part_ms(deadline)
            try:
                why = _expect(page, exp, timeout)
            except PlaywrightError:
                raise _Fail(f"expect {n} {_kind(exp)}: error") from None
            if why is not None:
                raise _Fail("criterion: timeout" if cut else f"expect {n} {_kind(exp)}: {why}")
        return ""
    except _Fail as fail:
        return fail.detail[: criteria.DETAIL_MAX]
    except Exception:  # a Playwright error never crashes the run
        return "criterion: error"
    finally:
        with suppress(Exception):
            page.context.close()


def _parse_criteria(raw: Any) -> list[criteria.Criterion] | None:
    """The stored criteria, re-validated here; None when any of them does not parse."""
    if not isinstance(raw, list) or len(raw) > criteria.FIXED_MAX:
        return None
    try:
        return criteria.parse(raw)
    except Exception:
        return None


WIREFRAME_ROLES = frozenset({"heading", "button", "input", "nav", "text"})
"""The box roles whose labels take part in `wireframe-order`."""
LABEL_MIN = 3
LABEL_MAX = 60
BOXES_MAX = 30
FOUND_SHARE = 0.8
"""`wireframe-order` passes when at least this share of the labels is found, in order."""
SAME_ROW_PX = 8.0
_NOT_RUN = {"name": WIREFRAME_ORDER, "passed": False, "detail": "not run"}

_CANDIDATES_JS = r"""(labels) => {
  const norm = (s) => (s == null ? '' : String(s)).replace(/\s+/g, ' ').trim().toLowerCase();
  const skip = new Set(['HTML', 'HEAD', 'BODY', 'SCRIPT', 'STYLE', 'TEMPLATE', 'NOSCRIPT',
                        'TITLE', 'META', 'LINK']);
  const els = [];
  const texts = [];
  for (const el of (document.body ? document.body.querySelectorAll('*') : [])) {
    if (skip.has(el.tagName)) continue;
    const own = [el.innerText !== undefined ? el.innerText : el.textContent];
    if (el.matches('input, textarea, select')) {
      own.push(el.getAttribute('placeholder'), el.value, el.getAttribute('aria-label'));
      for (const l of (el.labels || [])) own.push(l.innerText);
    }
    els.push(el);
    texts.push(own.map(norm));
  }
  return labels.map((label) => {
    const want = norm(label);
    return els.filter((_, i) => texts[i].some((t) => t.includes(want)));
  });
}"""
"""Per label, every element inside `body` whose rendered text holds it (case and
whitespace ignored), in DOM order; an input, textarea or select also by its placeholder,
value, aria-label or its labels' text. `innerText` leaves hidden parts out, so a visible
parent does not hold the text of a hidden child; `body` itself never matches."""

_INNERMOST_JS = "(els) => els.findIndex((a) => !els.some((b) => a !== b && a.contains(b)))"
"""The first element in DOM order that holds none of the others."""


def wireframe_labels(raw: Any) -> list[str] | None:
    """The labels that take part, in the wireframe's reading order (row, then col): boxes
    of the listed roles with a label of at least 3 characters, each label once (case
    ignored; the first box keeps it). None when the wireframe does not parse."""
    if not isinstance(raw, dict) or not isinstance(raw.get("boxes"), list):
        return None
    if len(raw["boxes"]) > BOXES_MAX:
        return None
    boxes: list[tuple[int, int, str, str]] = []
    for box in raw["boxes"]:
        if not isinstance(box, dict):
            return None
        role, label, row, col = (box.get(k) for k in ("role", "label", "row", "col"))
        if not (isinstance(role, str) and isinstance(label, str) and len(label) <= LABEL_MAX):
            return None
        if not (isinstance(row, int) and isinstance(col, int)):
            return None
        if isinstance(row, bool) or isinstance(col, bool):
            return None
        boxes.append((row, col, role, " ".join(label.split())))
    labels: list[str] = []
    seen: set[str] = set()
    for _, _, role, label in sorted(boxes, key=lambda b: (b[0], b[1])):
        if role in WIREFRAME_ROLES and len(label) >= LABEL_MIN and label.lower() not in seen:
            seen.add(label.lower())
            labels.append(label)
    return labels


def _by_index(props: dict[str, Any]) -> list[Any]:
    """A JS array's items from `get_properties`, in index order."""
    return [props[k] for k in sorted((k for k in props if k.isdigit()), key=int)]


def find_labels(
    page: Page, labels: list[str], deadline: float | None = None
) -> dict[str, tuple[float, float] | None]:
    """Each label's (top, left) at the innermost visible element that holds it (first in
    DOM order), or None when no visible element does. Visible is Playwright's
    `is_visible`. Past `deadline` (monotonic) it raises `PlaywrightTimeout`."""
    found: dict[str, tuple[float, float] | None] = {}
    lists = page.evaluate_handle(_CANDIDATES_JS, labels)
    try:
        per_label = _by_index(lists.get_properties())
        for label, handle in zip(labels, per_label, strict=True):
            if deadline is not None and time.monotonic() > deadline:
                raise PlaywrightTimeout("wireframe-order")
            found[label] = None
            visible: list[ElementHandle] = []
            for h in _by_index(handle.get_properties()):
                # Checked per element too: a label held by many elements cannot run past
                # the budget (M8 review fix 3).
                if deadline is not None and time.monotonic() > deadline:
                    raise PlaywrightTimeout("wireframe-order")
                el = h.as_element()
                if el is not None and el.is_visible():
                    visible.append(el)
            if not visible:
                continue
            at = int(page.evaluate(_INNERMOST_JS, visible))
            box = visible[at].bounding_box() if at >= 0 else None
            if box is not None:
                found[label] = (box["y"], box["x"])
    finally:
        with suppress(Exception):
            lists.dispose()
    return found


def _before(a: tuple[float, float], b: tuple[float, float]) -> bool:
    """True when position `a` reads strictly before `b`: the same row (tops within 8 px)
    and further left, or a row above."""
    if abs(a[0] - b[0]) <= SAME_ROW_PX:
        return a[1] < b[1]
    return a[0] < b[0]


def wireframe_order(page: Page, raw: Any, deadline: float | None = None) -> tuple[bool, str]:
    """ADR-014 section 4: (passed, detail). Passes when at least 80 % of the labels are
    found and the found ones keep the wireframe's reading order; "no labels" when none
    take part. The detail names the missing labels and the first pair out of order, cut
    to `INFO_DETAIL_MAX`."""
    labels = wireframe_labels(raw)
    if labels is None:
        return False, "invalid wireframe"
    if not labels:
        return True, "no labels"
    found = find_labels(page, labels, deadline)
    missing = [label for label in labels if found.get(label) is None]
    seen = [(label, pos) for label in labels if (pos := found.get(label)) is not None]
    pair = next(
        ((a, b) for (a, pa), (b, pb) in pairwise(seen) if _before(pb, pa)),
        None,
    )
    passed = pair is None and len(seen) >= FOUND_SHARE * len(labels)
    parts: list[str] = []
    if missing:
        parts.append("missing " + ", ".join(missing))
    if pair is not None:
        parts.append(f"order {pair[0]} / {pair[1]}")
    return passed, ("; ".join(parts) or "ok")[:INFO_DETAIL_MAX]


def _wireframe_item(page: Page, raw: Any) -> dict[str, Any]:
    """The `wireframe-order` info item; every failure becomes a failed item."""
    try:
        passed, detail = wireframe_order(page, raw, time.monotonic() + WIREFRAME_MS / 1000)
    except PlaywrightTimeout:
        passed, detail = False, "timeout"
    except Exception:
        passed, detail = False, "error"
    return {"name": WIREFRAME_ORDER, "passed": passed, "detail": detail}


def run_checks(
    workspace: Path,
    artifacts: Path,
    round_: int,
    only: str | None,
    emit: Callable[[dict[str, Any]], None],
    raw_criteria: Any = None,
    wireframe: Any = None,
) -> dict[str, Any]:
    """Run the items (all, the probe, or one fixed check), calling `emit` with each
    finished item, and return the result. Only a full run (`only` None) writes the
    screenshots and, with a wireframe, runs `wireframe-order` (into `info`); a full run
    and the probe then run every criterion."""
    items: dict[str, dict[str, Any]] = {}

    def put(name: str, passed: bool, detail: str) -> None:
        items[name] = {"name": name, "passed": passed, "detail": detail}
        emit({"item": items[name]})

    with_criteria = only in (None, PROBE)
    raw = (raw_criteria if raw_criteria is not None else []) if with_criteria else []
    crit_names = criterion_names(raw) if isinstance(raw, list) else []
    parsed = _parse_criteria(raw)
    fixed_only = only if only in CHECK_NAMES else None
    png: str | None = None
    jpg: str | None = None
    dialogs: list[dict[str, str]] = []
    with_wireframe = only is None and wireframe is not None
    info: list[dict[str, Any]] = []
    try:
        page_file = served_file(workspace.resolve(), (workspace.resolve() / "index.html").as_uri())
        put("index-exists", page_file is not None, "ok" if page_file else "missing")
        if parsed is None:
            for name in crit_names:
                put(name, False, "invalid")
        if page_file is not None and fixed_only != "index-exists":
            with browser_for(workspace) as new_page:
                counts = Counts()
                page = new_page(counts)
                opened = False
                try:
                    page.goto(page_file.as_uri(), wait_until="load", timeout=NAV_MS)
                except PlaywrightTimeout:
                    put("page-opens", False, "timeout")
                except PlaywrightError:
                    put("page-opens", False, "error")
                else:
                    opened = True
                    put("page-opens", True, "ok")
                    page.wait_for_timeout(SETTLE_MS)
                    errors = counts.console_errors + counts.page_errors
                    put("console-clean", errors == 0, str(errors))
                    put("no-external-requests", counts.blocked == 0, str(counts.blocked))
                    chars = int(
                        page.evaluate(
                            "() => document.body ? document.body.innerText.trim().length : 0"
                        )
                        or 0
                    )
                    put("has-content", chars >= 1, str(chars))
                    if only is None:
                        png, jpg = _screenshots(page, artifacts, round_)
                    if with_wireframe:
                        info.append(_wireframe_item(page, wireframe))
                with suppress(Exception):
                    page.context.close()
                dialogs += [{**d, "where": "page"} for d in counts.dialogs]
                if opened and parsed:
                    for name, crit in zip(crit_names, parsed, strict=True):
                        seen = Counts()
                        detail = run_criterion(new_page, page_file.as_uri(), crit, seen)
                        dialogs += [{**d, "where": name} for d in seen.dialogs]
                        put(name, not detail, detail)
    except Exception:  # every failure becomes a result
        if "page-opens" not in items:
            items["page-opens"] = {"name": "page-opens", "passed": False, "detail": "error"}

    names = [fixed_only] if fixed_only else list(CHECK_NAMES)
    out = [items.get(n) or {"name": n, "passed": False, "detail": "not run"} for n in names]
    out += [items.get(n) or {"name": n, "passed": False, "detail": "not run"} for n in crit_names]
    return {
        "passed": all(i["passed"] for i in out),
        "items": out,
        "screenshot": png,
        "review_image": jpg,
        "dialogs": dialogs[:DIALOGS_MAX],
        "info": info or ([dict(_NOT_RUN)] if with_wireframe else []),
    }


def _emit(obj: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def _read_stdin() -> tuple[Any, Any]:
    """The criteria and the wireframe from stdin, `{"criteria": [...], "wireframe": ...}`
    (a bare list is criteria alone). Empty stdin is neither; unreadable JSON gives None
    for both, as before."""
    text = sys.stdin.read() if sys.stdin is not None else ""
    if not text.strip():
        return [], None
    try:
        data = json.loads(text)
    except ValueError:
        return None, None
    if isinstance(data, list):
        return data, None
    if not isinstance(data, dict):
        return None, None
    return data.get("criteria"), data.get("wireframe")


def main(argv: list[str]) -> int:
    allowed = (*CHECK_NAMES, PROBE)
    if len(argv) not in (3, 4) or (len(argv) == 4 and argv[3] not in allowed):
        sys.stderr.write("usage: webcheck <workspace> <artifacts> <round> [<check name>]\n")
        return 2
    workspace, artifacts = Path(argv[0]), Path(argv[1])
    only = argv[3] if len(argv) == 4 else None
    raw, wireframe = _read_stdin() if only in (None, PROBE) else ([], None)
    result = run_checks(workspace, artifacts, int(argv[2]), only, _emit, raw, wireframe)
    _emit({"result": result})
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
