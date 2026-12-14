"""`WebChecker`: the `web-small` checks (ADR-005 sections 3, 10.12). Runs
`python -P -m app_factory.webcheck` in its own session with `config.child_env()` (hard rule
9, looked up through the module), cwd = the artifacts folder, paths as arguments (no
shell), and kills the whole process group at the timeout (after a clean exit, only if
the group still exists). Every failure is a result.

Criteria (ADR-009 sections 1 and 3) go to the subprocess as JSON on stdin, never as
arguments, in a full run and in the probe (`only="criteria"`); a single fixed check gets
none. The timeout grows with their count.

The stdin is `{"criteria": [...], "wireframe": {...} | null}` (ADR-014 section 4). The
wireframe goes only to a full run; its `wireframe-order` result comes back as `info`,
checked again here, never in `items` or `passed`.
"""

import contextlib
import json
import os
import re
import signal
import subprocess
import sys
from dataclasses import dataclass
from typing import Any

from app_factory import config, criteria
from app_factory.check_names import (
    CHECK_NAMES,
    INFO_CHECKS,
    INFO_DETAIL_MAX,
    PROBE,
    WIREFRAME_MS,
    WIREFRAME_ORDER,
)
from app_factory.plugs import CheckRequest

TIMEOUT_SECONDS = 60.0
TIMEOUT_MAX_SECONDS = 150.0
"""With criteria: 30 s plus 10 s per criterion, at most this (ADR-009 section 1)."""
FIXED_DETAIL_MAX = 20
_ID = re.compile(r"^c\d\d$")


def timeout_for(count: int, base: float, wireframe: bool = False) -> float:
    """The subprocess timeout for `count` criteria: `base` with none, else
    `max(base, min(150, 30 + 10 * count))`; plus the `wireframe-order` budget
    (`WIREFRAME_MS`) when a wireframe is sent (M8 review fix 3)."""
    extra = WIREFRAME_MS / 1000 if wireframe else 0.0
    if count <= 0:
        return base + extra
    return max(base, min(TIMEOUT_MAX_SECONDS, 30.0 + 10.0 * count)) + extra


def criterion_names(raw: list[Any]) -> list[str]:
    """The result item names of a stored criteria list, in order: `criterion:<id>`, or
    the position's id (`c01`...) where the id is not of that form."""
    names: list[str] = []
    for i, item in enumerate(raw):
        cid = item.get("id") if isinstance(item, dict) else None
        if not (isinstance(cid, str) and _ID.match(cid)):
            cid = criteria.criterion_id(i + 1)
        names.append(criteria.item_name(cid))
    return names


def _kill_group(pid: int) -> None:
    if pid > 0:
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(pid, signal.SIGKILL)


def _kill_group_if_there(pid: int) -> None:
    """After a clean exit: SIGKILL the group only if it still has a member (Chromium left
    behind); signal 0 asks first, so a group that is gone is not signalled blindly."""
    if pid <= 0:
        return
    try:
        os.killpg(pid, 0)
    except (ProcessLookupError, PermissionError):
        return
    _kill_group(pid)


def _parse(out: str) -> tuple[dict[str, dict[str, Any]], dict[str, Any] | None]:
    """Progress items by name, and the final result if the child got that far."""
    items: dict[str, dict[str, Any]] = {}
    result: dict[str, Any] | None = None
    for line in (out or "").splitlines():
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if not isinstance(obj, dict):
            continue
        if isinstance(obj.get("item"), dict):
            item = obj["item"]
            items[str(item.get("name"))] = item
        elif isinstance(obj.get("result"), dict):
            final: dict[str, Any] = obj["result"]
            result = final
            for item in final.get("items", []) or []:
                if isinstance(item, dict):
                    items[str(item.get("name"))] = item
    return items, result


def _image(req: CheckRequest, result: dict[str, Any] | None, key: str, expected: str):
    """The data-relative path of an image the child wrote, only under its expected name."""
    if result is None or result.get(key) != expected:
        return None
    path = req.artifacts / expected
    if not path.is_file():
        return None
    try:
        return path.relative_to(req.data_dir).as_posix()
    except ValueError:
        return None


DIALOG_KINDS = ("alert", "confirm", "prompt", "beforeunload")
DIALOG_TEXT_MAX = 200
DIALOGS_MAX = 20
"""Dialogs recorded per check run (round 1 of C): kind, text cut, where; the rest dropped."""


def _dialogs(result: dict[str, Any] | None) -> list[dict[str, str]]:
    """The dialogs the page opened (round 1 of evaluation C), re-checked here: known kind
    or `other`, text and place cut, at most `DIALOGS_MAX`. Recorded only; no model is
    shown them."""
    raw = (result or {}).get("dialogs")
    if not isinstance(raw, list):
        return []
    out: list[dict[str, str]] = []
    for d in raw[:DIALOGS_MAX]:
        if not isinstance(d, dict):
            continue
        kind = str(d.get("kind"))
        out.append(
            {
                "kind": kind if kind in DIALOG_KINDS else "other",
                "text": str(d.get("text") or "")[:DIALOG_TEXT_MAX],
                "where": str(d.get("where") or "")[:40],
            }
        )
    return out


def _wireframe(req: CheckRequest) -> Any:
    """The request's wireframe (a `wireframe.Layout`) as plain JSON data, or None; a dict
    is taken as it is."""
    raw: Any = req.wireframe
    if raw is None:
        return None
    dump = getattr(raw, "model_dump", None)
    if callable(dump):
        return dump(mode="json")
    return raw


def _info(result: dict[str, Any] | None, wanted: bool) -> list[dict[str, Any]]:
    """The child's information items, checked again: only `wireframe-order`, and only when
    the request had a wireframe; `passed` must be `True`, the detail is cut, each name
    once. A wanted item the child did not return is "not run"."""
    if not wanted:
        return []
    raw = (result or {}).get("info")
    got: dict[str, dict[str, Any]] = {}
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict) or item.get("name") not in INFO_CHECKS:
            continue
        name = str(item["name"])
        if name not in got:
            got[name] = {
                "name": name,
                "passed": item.get("passed") is True,
                "detail": str(item.get("detail"))[:INFO_DETAIL_MAX],
            }
    item = got.get(WIREFRAME_ORDER)
    return [item or {"name": WIREFRAME_ORDER, "passed": False, "detail": "not run"}]


@dataclass
class WebChecker:
    timeout: float = TIMEOUT_SECONDS

    def check(self, req: CheckRequest) -> dict[str, Any]:
        if req.only is not None and req.only not in CHECK_NAMES and req.only != PROBE:
            return {
                "passed": False, "items": [], "screenshot": None, "review_image": None,
                "dialogs": [], "info": [],
            }  # fmt: skip
        crits = list(req.criteria) if req.only in (None, PROBE) else []
        crit_names = criterion_names(crits)
        fixed = [req.only] if req.only in CHECK_NAMES else list(CHECK_NAMES)
        names = [*fixed, *crit_names]
        wireframe = _wireframe(req) if req.only is None else None
        payload = (
            json.dumps({"criteria": crits, "wireframe": wireframe}, default=str)
            if req.only in (None, PROBE) and (crits or wireframe is not None)
            else None  # nothing to send: stdin stays closed, the child reads neither
        )
        cmd = [
            sys.executable,
            "-P",
            "-m",
            "app_factory.webcheck",
            str(req.workspace),
            str(req.artifacts),
            str(req.round),
            *([req.only] if req.only else []),
        ]
        timed_out = False
        out = ""
        proc = subprocess.Popen(
            cmd,
            cwd=req.artifacts,
            env=config.child_env(),
            stdin=subprocess.PIPE if payload is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            start_new_session=True,
        )
        timeout = timeout_for(len(crits), self.timeout, wireframe is not None)
        try:
            if payload is None:
                out, _ = proc.communicate(timeout=timeout)
            else:
                out, _ = proc.communicate(input=payload, timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            _kill_group(proc.pid)
            out, _ = proc.communicate()
        finally:
            _kill_group_if_there(proc.pid)  # nothing of the group outlives the check

        got, result = _parse(out)
        items: list[dict[str, Any]] = []
        first_missing = True
        for name in names:
            item = got.get(name)
            if item is not None:
                passed = item.get("passed") is True
                cut = criteria.DETAIL_MAX if name in crit_names else FIXED_DETAIL_MAX
                items.append(
                    {"name": name, "passed": passed, "detail": str(item.get("detail"))[:cut]}
                )
            elif first_missing:
                first_missing = False
                detail = "timeout" if timed_out else "error"
                items.append({"name": name, "passed": False, "detail": detail})
            else:
                items.append({"name": name, "passed": False, "detail": "not run"})
        complete = result is not None and not timed_out
        if not complete:
            result = None
        return {
            "passed": all(i["passed"] for i in items),
            "items": items,
            "screenshot": _image(req, result, "screenshot", f"screenshot-r{req.round}.png"),
            "review_image": _image(req, result, "review_image", f"review-r{req.round}.jpg"),
            "dialogs": _dialogs(result),
            "info": _info(result, wireframe is not None),
        }
