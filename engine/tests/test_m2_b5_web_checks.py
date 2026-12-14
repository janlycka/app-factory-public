"""B5: the `web-small` browser checks on real Chromium (ADR-005 sections 3, 10.1, 10.2,
10.11, 10.12, 10.14). Offline: every page is a local file; a listener a test opens is on
127.0.0.1 with a random port and closed at the end. Not skippable: `just check` fails first
if Chromium is missing.
"""

import json
import signal
import socket
import subprocess
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app_factory import checks_web, webcheck
from app_factory.check_names import CHECK_NAMES
from app_factory.checks_web import WebChecker
from app_factory.config import Settings
from app_factory.plugs import CheckRequest
from proc import own_chrome_pids

pytestmark = pytest.mark.browser

RUN = "run-b5"
MARKER = "PAGE-TEXT-MARKER-7731"


def _chrome_pids() -> set[int]:
    # Only this test process's Chromium (marked in its environment): another worktree may
    # run browser tests at the same time.
    return own_chrome_pids()


@pytest.fixture(autouse=True)
def _no_chromium_left() -> Iterator[None]:
    before = _chrome_pids()
    yield
    deadline = time.monotonic() + 5
    while _chrome_pids() - before and time.monotonic() < deadline:
        time.sleep(0.1)
    assert not (_chrome_pids() - before), "a Chromium process outlived the check"


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "workspaces" / RUN
    ws.mkdir(parents=True)
    return ws


def _request(settings: Settings, ws: Path, *, only: str | None = None, rnd: int = 0):
    artifacts = settings.artifacts_dir / RUN
    artifacts.mkdir(parents=True, exist_ok=True)
    return CheckRequest(
        run_id=RUN,
        workspace=ws,
        round=rnd,
        artifacts=artifacts,
        data_dir=settings.data_dir,
        only=only,
    )


def _check(
    settings: Settings, ws: Path, *, only: str | None = None, timeout: float = 60.0
) -> dict[str, Any]:
    return WebChecker(timeout=timeout).check(_request(settings, ws, only=only))


def _items(result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {i["name"]: i for i in result["items"]}


def _page(ws: Path, body: str, head: str = "") -> None:
    (ws / "index.html").write_text(
        f"<!DOCTYPE html><html><head><title>t</title>{head}</head><body>{body}</body></html>",
        encoding="utf-8",
    )


class Listener:
    """A TCP listener on 127.0.0.1, random port; records every accepted connection."""

    def __init__(self) -> None:
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(5)
        self.sock.settimeout(0.2)
        self.port = self.sock.getsockname()[1]
        self.hits = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                conn, _ = self.sock.accept()
            except OSError:
                continue
            self.hits += 1
            conn.close()

    def close(self) -> None:
        self._stop.set()
        self._thread.join()
        self.sock.close()


@pytest.fixture
def listener() -> Iterator[Listener]:
    lst = Listener()
    yield lst
    lst.close()


GOOD = "<h1>Tip calculator</h1><p>Enter an amount.</p><script>document.title='ok'</script>"


def test_good_page_passes_all_five_and_writes_screenshots(
    tmp_settings: Settings, workspace: Path
) -> None:
    _page(workspace, GOOD)
    result = _check(tmp_settings, workspace)
    assert [i["name"] for i in result["items"]] == list(CHECK_NAMES)
    assert all(i["passed"] for i in result["items"]), result
    assert result["passed"] is True
    assert result["screenshot"] == f"artifacts/{RUN}/screenshot-r0.png"
    png = tmp_settings.data_dir / result["screenshot"]
    assert png.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    assert result["review_image"] == f"artifacts/{RUN}/review-r0.jpg"
    jpg = tmp_settings.data_dir / result["review_image"]
    assert jpg.read_bytes()[:3] == b"\xff\xd8\xff"
    assert jpg.stat().st_size <= 1_000_000
    assert not list(workspace.glob("*.png")) and not list(workspace.glob("*.jpg"))


def test_missing_index_fails_index_exists(tmp_settings: Settings, workspace: Path) -> None:
    result = _check(tmp_settings, workspace)
    items = _items(result)
    assert list(items) == list(CHECK_NAMES)
    assert items["index-exists"]["passed"] is False
    assert result["passed"] is False
    assert result["screenshot"] is None


def test_console_error_fails_console_clean(tmp_settings: Settings, workspace: Path) -> None:
    _page(workspace, "<p>hello</p><script>console.error('bad')</script>")
    items = _items(_check(tmp_settings, workspace))
    assert items["console-clean"] == {"name": "console-clean", "passed": False, "detail": "1"}
    assert items["page-opens"]["passed"] and items["has-content"]["passed"]


def test_uncaught_page_error_fails_console_clean(tmp_settings: Settings, workspace: Path) -> None:
    _page(workspace, "<p>hello</p><script>throw new Error('boom')</script>")
    items = _items(_check(tmp_settings, workspace))
    assert items["console-clean"]["passed"] is False
    assert items["console-clean"]["detail"] == "1"


def test_fetch_to_internet_is_blocked_and_counted(tmp_settings: Settings, workspace: Path) -> None:
    _page(workspace, "<p>hello</p><script>fetch('https://example.com/').catch(()=>{})</script>")
    items = _items(_check(tmp_settings, workspace))
    assert items["no-external-requests"] == {
        "name": "no-external-requests",
        "passed": False,
        "detail": "1",
    }


def test_websocket_to_loopback_never_connects(
    tmp_settings: Settings, workspace: Path, listener: Listener
) -> None:
    _page(
        workspace,
        f"<p>hello</p><script>try {{ new WebSocket('ws://127.0.0.1:{listener.port}/') }}"
        " catch (e) {}</script>",
    )
    items = _items(_check(tmp_settings, workspace))
    time.sleep(0.5)
    assert listener.hits == 0
    assert items["no-external-requests"]["passed"] is False
    assert int(items["no-external-requests"]["detail"]) >= 1


def test_fetch_to_loopback_never_connects(
    tmp_settings: Settings, workspace: Path, listener: Listener
) -> None:
    _page(
        workspace,
        f"<p>hello</p><script>fetch('http://127.0.0.1:{listener.port}/x').catch(()=>{{}})</script>",
    )
    items = _items(_check(tmp_settings, workspace))
    time.sleep(0.5)
    assert listener.hits == 0
    assert items["no-external-requests"]["passed"] is False


def test_window_open_is_blocked(
    tmp_settings: Settings, workspace: Path, listener: Listener
) -> None:
    _page(
        workspace,
        f"<p>hello</p><script>window.open('http://127.0.0.1:{listener.port}/pop')</script>",
    )
    items = _items(_check(tmp_settings, workspace))
    time.sleep(0.5)
    assert listener.hits == 0
    assert items["no-external-requests"]["passed"] is False


def test_symlink_out_of_workspace_is_not_served(
    tmp_settings: Settings, workspace: Path, tmp_path: Path
) -> None:
    outside = tmp_path / "outside" / "secret.txt"
    outside.parent.mkdir()
    outside.write_text(MARKER, encoding="utf-8")
    (workspace / "link.txt").symlink_to(outside)
    (workspace / "inside.txt").write_text("INSIDE-TEXT", encoding="utf-8")
    _page(workspace, "<p>hello</p><iframe src='link.txt'></iframe><iframe src='inside.txt'>")

    with webcheck.session(workspace) as (page, counts):
        page.goto((workspace / "index.html").as_uri(), wait_until="load")
        page.wait_for_timeout(300)
        texts = [f.content() for f in page.frames]
    joined = "\n".join(texts)
    assert "INSIDE-TEXT" in joined  # files inside the workspace are served
    assert MARKER not in joined
    assert counts.blocked >= 1

    result = _check(tmp_settings, workspace)
    assert _items(result)["no-external-requests"]["passed"] is False
    assert MARKER not in json.dumps(result)


def test_empty_page_fails_has_content(tmp_settings: Settings, workspace: Path) -> None:
    _page(workspace, "")
    items = _items(_check(tmp_settings, workspace))
    assert items["has-content"]["passed"] is False
    assert items["page-opens"]["passed"] and items["console-clean"]["passed"]
    assert items["no-external-requests"]["passed"]


def test_hang_is_killed_at_the_timeout(tmp_settings: Settings, workspace: Path) -> None:
    _page(workspace, "<p>stuck</p><script>while (true) {}</script>")
    started = time.monotonic()
    result = _check(tmp_settings, workspace, timeout=4)
    elapsed = time.monotonic() - started
    assert elapsed < 9, elapsed
    items = _items(result)
    assert list(items) == list(CHECK_NAMES)
    assert items["index-exists"]["passed"] is True
    assert items["page-opens"] == {"name": "page-opens", "passed": False, "detail": "timeout"}
    for name in ("console-clean", "no-external-requests", "has-content"):
        assert items[name] == {"name": name, "passed": False, "detail": "not run"}
    assert result["passed"] is False
    assert result["screenshot"] is None


def test_only_mode_writes_no_screenshot(tmp_settings: Settings, workspace: Path) -> None:
    _page(workspace, GOOD)
    result = _check(tmp_settings, workspace, only="has-content")
    assert [(i["name"], i["passed"]) for i in result["items"]] == [("has-content", True)]
    assert result["passed"] is True
    assert result["screenshot"] is None and result["review_image"] is None
    assert not list((tmp_settings.artifacts_dir / RUN).iterdir())


def test_only_index_exists(tmp_settings: Settings, workspace: Path) -> None:
    result = _check(tmp_settings, workspace, only="index-exists")
    assert result["items"] == [{"name": "index-exists", "passed": False, "detail": "missing"}]


def test_details_carry_no_page_text(tmp_settings: Settings, workspace: Path) -> None:
    _page(
        workspace,
        f"<p>{MARKER}</p><script>console.error('{MARKER}');"
        f"fetch('https://example.com/{MARKER}').catch(()=>{{}});"
        f"throw new Error('{MARKER}')</script>",
        head=f"<link rel=stylesheet href='https://example.com/{MARKER}.css'>",
    )
    result = _check(tmp_settings, workspace)
    assert result["passed"] is False
    assert MARKER not in json.dumps(result)


def test_subprocess_is_isolated(
    tmp_settings: Settings, workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`python -P -m app_factory.webcheck`, paths as arguments, cwd = artifacts, its own
    session (ADR-005 10.12). No browser: `Popen` is faked."""
    seen: dict[str, Any] = {}

    class FakePopen:
        pid = 0

        def __init__(self, args: list[str], **kw: Any) -> None:
            seen["args"], seen["kw"] = args, kw

        def communicate(self, timeout: float | None = None) -> tuple[str, str]:
            return "", ""

    monkeypatch.setattr(subprocess, "Popen", FakePopen)
    req = _request(tmp_settings, workspace, only="has-content", rnd=2)
    result = WebChecker().check(req)
    args, kw = seen["args"], seen["kw"]
    assert args[1:4] == ["-P", "-m", "app_factory.webcheck"]
    assert args[4:] == [str(workspace), str(req.artifacts), "2", "has-content"]
    assert kw["cwd"] == req.artifacts
    assert kw["start_new_session"] is True
    assert kw.get("shell", False) is False
    # unreadable output is a failed result, not an exception
    assert result["passed"] is False
    assert result["items"] == [{"name": "has-content", "passed": False, "detail": "error"}]


# --- M2 fix 1, finding 7: the group is killed only if it still exists ---


def _fake_run(
    monkeypatch: pytest.MonkeyPatch, *, hang: bool, group_alive: bool
) -> list[tuple[int, int]]:
    """`WebChecker.check` with a faked `Popen` (pid 4242) and `os.killpg` recorded; the
    group answers signal 0 only when `group_alive`. No process is started, none killed."""
    sent: list[tuple[int, int]] = []

    class FakePopen:
        pid = 4242

        def __init__(self, args: list[str], **kw: Any) -> None:
            self.calls = 0

        def communicate(self, timeout: float | None = None) -> tuple[str, str]:
            self.calls += 1
            if hang and self.calls == 1:
                raise subprocess.TimeoutExpired("webcheck", timeout or 0)
            return "", ""

    def killpg(pgid: int, sig: int) -> None:
        sent.append((pgid, sig))
        if sig == 0 and not group_alive:
            raise ProcessLookupError

    monkeypatch.setattr(subprocess, "Popen", FakePopen)
    monkeypatch.setattr(checks_web.os, "killpg", killpg)
    return sent


def test_a_clean_exit_sends_no_kill_to_a_gone_group(
    tmp_settings: Settings, workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent = _fake_run(monkeypatch, hang=False, group_alive=False)
    WebChecker().check(_request(tmp_settings, workspace))
    assert sent == [(4242, 0)]


def test_a_clean_exit_kills_a_group_still_there(
    tmp_settings: Settings, workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent = _fake_run(monkeypatch, hang=False, group_alive=True)
    WebChecker().check(_request(tmp_settings, workspace))
    assert sent == [(4242, 0), (4242, signal.SIGKILL)]


def test_a_timeout_kills_the_group(
    tmp_settings: Settings, workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sent = _fake_run(monkeypatch, hang=True, group_alive=False)
    result = WebChecker(timeout=0.1).check(_request(tmp_settings, workspace))
    assert (4242, signal.SIGKILL) in sent
    assert result["items"][0]["detail"] == "timeout"


# --- M2 fix 1, finding 5: a `file://` URL with another host is never served (the
# containment cases are in test_rule2_workspace.py, the rule 2 switch-off target) ---


@pytest.mark.parametrize("host", ["example.com", "127.0.0.1", "server"])
def test_served_file_refuses_another_host(workspace: Path, host: str) -> None:
    (workspace / "index.html").write_text("<h1>x</h1>")
    url = f"file://{host}{(workspace / 'index.html').as_posix()}"
    assert webcheck.served_file(workspace, url) is None
    assert webcheck.served_file(workspace, (workspace / "index.html").as_uri()) is not None
    local = f"file://localhost{(workspace / 'index.html').as_posix()}"
    assert webcheck.served_file(workspace, local) is not None
