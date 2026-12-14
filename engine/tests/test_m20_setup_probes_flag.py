"""Close-out fix 6 (M20): `FACTORY_SETUP_PROBES=off` makes `setup_check.default_probes`
give inert probes (nothing runs, both stay null), in the test process and in every child it
starts (`factory serve`), because conftest sets it in the environment. Any other value
keeps the real probes. The flag only stops the two probes: the route still needs the token.

Offline: the child is the real `factory serve` on 127.0.0.1 with the scripted model."""

from __future__ import annotations

import os
import socket
import time
from pathlib import Path
from typing import Any

import httpx
import pytest

from app_factory import flutter_env, setup_check
from app_factory.config import Settings
from proc import kill, start_factory

TOKEN = "f" * 43
AUTH = {"Authorization": f"Bearer {TOKEN}"}


def test_conftest_sets_the_flag_for_children() -> None:
    assert os.environ.get(setup_check.PROBES_FLAG) == "off"
    assert setup_check.PROBES_FLAG == "FACTORY_SETUP_PROBES"


@pytest.mark.real_probes
def test_the_flag_makes_the_default_probes_inert(
    tmp_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []

    def ready(_settings: Settings) -> list[str]:
        calls.append("flutter")
        return []

    def browser(_self: Any) -> bool:
        calls.append("browser")
        return True

    monkeypatch.setattr(flutter_env, "ready", ready)
    monkeypatch.setattr(setup_check.BrowserProbe, "__call__", browser)
    monkeypatch.setenv("FACTORY_SETUP_PROBES", "off")
    probes = setup_check.default_probes(tmp_settings)
    probes.start()
    probes.browser.outcome = False
    probes.browser.finished_at = -1000.0
    probes.again()
    time.sleep(0.3)
    probes.stop()
    assert calls == []
    assert probes.flutter.shown() is None


@pytest.mark.real_probes
@pytest.mark.parametrize("value", ["", "on", "OFF", "0"])
def test_any_other_value_keeps_the_real_probes(
    tmp_settings: Settings, monkeypatch: pytest.MonkeyPatch, value: str
) -> None:
    monkeypatch.setenv("FACTORY_SETUP_PROBES", value)
    probes = setup_check.default_probes(tmp_settings)
    assert isinstance(probes.browser.fn, setup_check.BrowserProbe)
    assert probes.browser.start.__func__ is setup_check.Probe.start  # type: ignore[attr-defined]


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def test_factory_serve_in_a_child_runs_no_probe(tmp_path: Path) -> None:
    """The child inherits the flag: its probes stay null (the real flutter probe would be
    false within a moment in an empty data folder), and `/setup` still needs the token."""
    port = _free_port()
    proc = start_factory(
        ["serve"], tmp_path / "data", {"FACTORY_API_PORT": str(port), "FACTORY_API_TOKEN": TOKEN}
    )
    base = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 30
        while True:
            try:
                if httpx.get(f"{base}/info", headers=AUTH, timeout=1).status_code == 200:
                    break
            except httpx.TransportError:
                pass
            assert time.monotonic() < deadline, "factory serve did not answer /info"
            time.sleep(0.1)
        assert httpx.get(f"{base}/setup", timeout=5).status_code == 401
        until = time.monotonic() + 5
        while time.monotonic() < until:
            body = httpx.get(f"{base}/setup", headers=AUTH, timeout=5).json()
            oks = {i["id"]: i["ok"] for i in body["items"]}
            assert (oks["browser"], oks["flutter"]) == (None, None)
            time.sleep(0.5)
    finally:
        kill(proc)
