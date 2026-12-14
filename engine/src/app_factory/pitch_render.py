"""The pitch's renderer, run as a subprocess (ADR-026 section 4; M23 P4):

    python -P -m app_factory.pitch_render [--limit <seconds>] <folder> <page1.svg> ...

Reads the given SVG pages (already cleaned by `pitch_svg.clean_svg`) from inside
`<folder>`, writes `pitch.html` there holding them (`pitch_svg.page_html`), opens it in
Playwright's headless Chromium through `webcheck.browser_for` (an offline context: every
request outside the folder is aborted and counted), prints it to `pitch.pdf` (landscape A4,
one page per SVG, backgrounds printed) and screenshots each page to `page<n>.png` at a 1.6
device scale (as Jan's `/pitch` skill's `render.py` does with cairosvg). No cairosvg, no
pypdf: the page count is read from the PDF's page objects.

Prints one JSON line `{"pages": <PDF pages>, "blocked": <requests aborted>}` and exits 0
when the PDF has one page per SVG, else 1. The caller (`pitch.render_pages`) runs it with
`config.child_env()` in its own session and kills its group at the time cap.

Playwright starts Chromium in a process group of its own, which that group kill does not
reach (review fix 8). So once the browser runs, its processes (every descendant of this
one) and their groups are written to `browser.json` in the folder, for the caller to kill;
and with `--limit`, a watchdog kills them itself and exits 3 when the limit is reached.
`FACTORY_TEST_PITCH_HANG` (tests only) makes the render hang after that record.
"""

import contextlib
import json
import os
import signal
import sys
import threading
import time
from pathlib import Path
from typing import cast

from app_factory import pitch_svg
from app_factory.record import process_start

SCALE = 1.6
PDF_NAME = "pitch.pdf"
HTML_NAME = "pitch.html"
BROWSER_JSON = "browser.json"
HANG_FLAG = "FACTORY_TEST_PITCH_HANG"
BROWSER_NAMES = (b"chrome", b"chromium", b"headless_shell")


def _children() -> dict[int, list[int]]:
    found: dict[int, list[int]] = {}
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            stat = (entry / "stat").read_text()
        except OSError:
            continue
        rest = stat[stat.rfind(")") + 2 :].split()
        if len(rest) > 1 and rest[1].isdigit():
            found.setdefault(int(rest[1]), []).append(int(entry.name))
    return found


def descendants(pid: int) -> list[int]:
    """Every process below `pid` (from `/proc`)."""
    tree = _children()
    out: list[int] = []
    todo = list(tree.get(pid, []))
    while todo:
        child = todo.pop()
        out.append(child)
        todo += tree.get(child, [])
    return out


def is_browser(pid: int, start: int | None) -> bool:
    """True while `pid` is still the recorded browser process: its start time (field 22 of
    `/proc/<pid>/stat`) is `start` and its command line names Chromium (review round 2:
    a pid may have been reused)."""
    if start is None or pid <= 1 or process_start(pid) != start:
        return False
    try:
        cmdline = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return False
    return any(name in cmdline for name in BROWSER_NAMES)


def record_browser(folder: Path) -> dict[str, list[dict[str, int]]]:
    """Write the browser's processes (descendants of this one whose command line names
    Chromium) with their start times, and their process groups led by such a process (not
    this process's), to `browser.json`."""
    own = os.getpgrp()
    procs: list[dict[str, int]] = []
    groups: dict[int, int] = {}
    for pid in descendants(os.getpid()):
        start = process_start(pid)
        if start is None or not is_browser(pid, start):
            continue
        procs.append({"pid": pid, "start": start})
        with contextlib.suppress(OSError):
            pgid = os.getpgid(pid)
            leader = process_start(pgid)
            if pgid != own and leader is not None and is_browser(pgid, leader):
                groups[pgid] = leader
    data = {"procs": procs, "pgids": [{"pgid": g, "start": t} for g, t in sorted(groups.items())]}
    tmp = folder / f".{BROWSER_JSON}.tmp"
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp, folder / BROWSER_JSON)
    return data


def kill_recorded(data: object) -> None:
    """Kill the recorded groups and processes that are still the recorded browser
    (`is_browser`), never this process's group; anything else is left alone."""
    if not isinstance(data, dict):
        return
    own = os.getpgrp()
    for group in data.get("pgids") or []:
        if not isinstance(group, dict):
            continue
        pgid, start = group.get("pgid"), group.get("start")
        ok = isinstance(pgid, int) and pgid != own and isinstance(start, int)
        if ok and is_browser(cast(int, pgid), cast(int, start)):
            with contextlib.suppress(OSError):
                os.killpg(cast(int, pgid), signal.SIGKILL)
    for proc in data.get("procs") or []:
        if not isinstance(proc, dict):
            continue
        pid, start = proc.get("pid"), proc.get("start")
        ok = isinstance(pid, int) and pid != os.getpid() and isinstance(start, int)
        if ok and is_browser(cast(int, pid), cast(int, start)):
            with contextlib.suppress(OSError):
                os.kill(cast(int, pid), signal.SIGKILL)


def _watchdog(folder: Path, limit: float) -> None:
    def fire() -> None:
        try:
            data = json.loads((folder / BROWSER_JSON).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = record_browser(folder)
        kill_recorded(data)
        os._exit(3)

    timer = threading.Timer(limit, fire)
    timer.daemon = True
    timer.start()


def render(folder: Path, names: list[str]) -> dict[str, int]:
    from app_factory import webcheck  # Playwright: only in the renderer's own process

    root = folder.resolve()
    pages = [(root / name).read_text(encoding="utf-8") for name in names]
    html = root / HTML_NAME
    html.write_text(pitch_svg.page_html(pages), encoding="utf-8")
    counts = webcheck.Counts()
    with webcheck.browser_for(root, scale=SCALE) as new_page:
        page = new_page(counts)
        record_browser(root)
        if os.environ.get(HANG_FLAG):
            time.sleep(3600)
        page.set_viewport_size({"width": pitch_svg.WIDTH, "height": pitch_svg.HEIGHT})
        page.goto(html.as_uri(), wait_until="load")
        page.emulate_media(media="screen")
        for n in range(1, len(pages) + 1):
            page.locator(f"#p{n} > svg").screenshot(path=str(root / f"page{n}.png"))
        page.emulate_media(media="print")
        page.pdf(
            path=str(root / PDF_NAME),
            width="297mm",
            height="210mm",
            print_background=True,
            margin={"top": "0", "right": "0", "bottom": "0", "left": "0"},
        )
    return {"pages": pitch_svg.pdf_pages((root / PDF_NAME).read_bytes()), "blocked": counts.blocked}


def main(argv: list[str]) -> int:
    limit: float | None = None
    if argv[:1] == ["--limit"] and len(argv) > 1:
        limit = float(argv[1])
        argv = argv[2:]
    if len(argv) < 2:
        print(__doc__, file=sys.stderr)
        return 2
    names = argv[1:]
    if limit is not None:
        _watchdog(Path(argv[0]).resolve(), limit)
    result = render(Path(argv[0]), names)
    print(json.dumps(result), flush=True)
    return 0 if result["pages"] == len(names) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
