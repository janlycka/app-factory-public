"""T1, hard rule 9 (ADR-021 section 1): the user's own `adb` runs with the allow-listed
environment only: the real `HOME`, a fixed `PATH` and `LANG`; no `ANDROID_ADB_SERVER_PORT`
(so it never reaches the factory's server), no key variable, never the factory's
`adb-home`. Every command of it goes through `devices.user_env`: the listing, Wi-Fi
connect and the device's identity.

Switch-off: with `off_rule9_user_adb_env` loaded (`devices.user_env` gives the whole
`os.environ`), every test here goes red. Moved from `test_m18_t1_devices.py` (M18
close-out item 4), whose other tests do not depend on the environment."""

from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app_factory import devices, flutter_env
from app_factory.runner import Engine
from devices_fakes import SERIAL, UserAdb, user_adb
from flutter_fakes import Machine, make_machine

KEYS = ("OPENROUTER_API_KEY", "FACTORY_API_TOKEN", "GITHUB_TOKEN")


@pytest.fixture
def setup(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[Machine, UserAdb, Path, Engine]]:
    m = make_machine(tmp_path, monkeypatch)
    for name in KEYS:
        monkeypatch.setenv(name, "secret-value")
    monkeypatch.setenv("ANDROID_ADB_SERVER_PORT", "5137")
    monkeypatch.setenv("LANG", "de_DE.UTF-8")
    home = tmp_path / "jan-home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    fake = user_adb(tmp_path, monkeypatch)
    engine = Engine(m.settings)
    yield m, fake, home, engine
    engine.close()


def _allow_listed(entry: dict[str, Any], m: Machine, home: Path) -> None:
    assert set(entry["env_names"]) == {"HOME", "PATH", "LANG"}
    assert entry["env"]["HOME"] == str(home)
    assert entry["env"]["HOME"] != str(flutter_env.adb_home(m.settings))
    assert entry["env"]["PATH"] == flutter_env.FIXED_PATH
    assert entry["env"]["LANG"] == flutter_env.LANG


def test_rule9_the_listing_runs_with_the_allow_listed_environment(
    setup: tuple[Machine, UserAdb, Path, Engine],
) -> None:
    m, fake, home, engine = setup
    devices.DeviceService(engine).devices()
    (entry,) = fake.entries()
    assert entry["argv"] == ["devices", "-l"]
    _allow_listed(entry, m, home)


def test_rule9_connect_runs_with_the_allow_listed_environment(
    setup: tuple[Machine, UserAdb, Path, Engine],
) -> None:
    m, fake, home, engine = setup
    devices.DeviceService(engine).connect("192.168.1.20", 5555)
    entries = fake.entries()
    assert [e["argv"][0] for e in entries] == ["connect", "devices"]
    for entry in entries:
        _allow_listed(entry, m, home)


def test_rule9_the_identity_runs_with_the_allow_listed_environment(
    setup: tuple[Machine, UserAdb, Path, Engine],
) -> None:
    m, fake, home, _engine = setup
    device = devices.Device(id=SERIAL, kind="usb", model="x", state="device")
    devices.identity_of(m.settings, device)
    (entry,) = fake.entries()
    assert entry["argv"] == ["-s", SERIAL, *devices.GETPROP]
    _allow_listed(entry, m, home)
