"""`factory serve` ends on SIGTERM within seconds and with exit code 0, even with a live
event stream open (the stream never ends by itself, and uvicorn used to wait for it forever
after freeing the port) or a run blocked in its build (`engine.close` waits only briefly;
the run is resumed after a restart)."""

from __future__ import annotations

import signal
import socket
import subprocess
import time
from pathlib import Path
from typing import Any

import httpx

from proc import kill, run_factory, start_factory

TOKEN = "t" * 43
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_for_info(base: str, deadline: float) -> None:
    while time.monotonic() < deadline:
        try:
            if httpx.get(f"{base}/info", headers=AUTH, timeout=1).status_code == 200:
                return
        except httpx.TransportError:
            pass
        time.sleep(0.1)
    raise AssertionError("factory serve did not answer /info")


def _open_stream(port: int) -> socket.socket:
    """An SSE request on a raw socket, left open: the server keeps polling for it."""
    sock = socket.create_connection(("127.0.0.1", port), timeout=5)
    sock.sendall(
        f"GET /events HTTP/1.1\r\nHost: 127.0.0.1\r\nAuthorization: Bearer {TOKEN}\r\n"
        "Accept: text/event-stream\r\n\r\n".encode()
    )
    head = sock.recv(4096)
    assert head.startswith(b"HTTP/1.1 200"), head[:40]
    return sock


def _stop(proc: subprocess.Popen[str], within: float = 10.0) -> None:
    proc.send_signal(signal.SIGTERM)
    started = time.monotonic()
    while proc.poll() is None and time.monotonic() - started < within:
        time.sleep(0.05)
    assert proc.poll() is not None, f"factory serve still alive {within} s after SIGTERM"
    # 0, not -15: the CLI's own shutdown ran (`engine.close`), not a default-handler kill.
    assert proc.returncode == 0


def test_serve_exits_on_sigterm_with_a_stream_open(tmp_path: Path) -> None:
    port = _free_port()
    proc = start_factory(
        ["serve"],
        tmp_path / "data",
        {"FACTORY_API_PORT": str(port), "FACTORY_API_TOKEN": TOKEN},
    )
    stream: socket.socket | None = None
    try:
        base = f"http://127.0.0.1:{port}"
        _wait_for_info(base, time.monotonic() + 30)
        resp = httpx.post(f"{base}/runs", headers=AUTH, json={"idea": "a todo app"}, timeout=5)
        assert resp.status_code == 202
        stream = _open_stream(port)
        time.sleep(0.5)
        _stop(proc)
    finally:
        if stream is not None:
            stream.close()
        kill(proc)


def test_serve_exits_on_sigterm_with_a_run_in_a_build_and_the_run_resumes(
    tmp_path: Path,
) -> None:
    """A background run blocked in its build does not hold the process: it ends like a
    killed process, and the run resumes after a restart."""
    data = tmp_path / "data"
    port = _free_port()
    env = {"FACTORY_API_PORT": str(port), "FACTORY_API_TOKEN": TOKEN, **SLOW}
    proc = start_factory(["serve"], data, env)
    try:
        base = f"http://127.0.0.1:{port}"
        _wait_for_info(base, time.monotonic() + 30)
        run_id = httpx.post(
            f"{base}/runs", headers=AUTH, json={"idea": "a todo app"}, timeout=5
        ).json()["run_id"]
        _wait_for_status(base, run_id, "waiting")
        answer = {"kind": "spec", "answer": {"decision": "approve"}}
        resp = httpx.post(f"{base}/runs/{run_id}/answer", headers=AUTH, json=answer, timeout=15)
        assert resp.status_code == 202
        _wait_for_build(base, run_id)
        _stop(proc)
    finally:
        kill(proc)

    (data / "gate-build-r0").touch()
    (data / "gate-build-r1").touch()
    resumed = run_factory(["resume", run_id], data, SLOW)
    assert resumed.returncode == 0, resumed.stderr
    assert "waiting for result approval" in resumed.stdout


SLOW = {"FACTORY_SCENARIO": "slow-build"}


def _view(base: str, run_id: str) -> dict[str, Any]:
    resp = httpx.get(f"{base}/runs/{run_id}", headers=AUTH, timeout=5)
    assert resp.status_code == 200
    return resp.json()


def _wait_for_status(base: str, run_id: str, status: str) -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        if _view(base, run_id)["summary"]["status"] == status:
            return
        time.sleep(0.1)
    raise AssertionError(f"run never reached {status}")


def _wait_for_build(base: str, run_id: str) -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        stages = _view(base, run_id)["stages"]
        if any(s["stage"] == "build" and s["outcome"] is None for s in stages):
            return
        time.sleep(0.1)
    raise AssertionError("the build never started")
