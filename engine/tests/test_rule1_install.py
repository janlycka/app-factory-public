"""T6, hard rule 1 (install, ADR-021 section 1): nothing leaves the factory's sandbox for a
device without its own approval. `devices.install` calls `runner.require_install_approval`;
without an approval for that device hash and that APK it refuses and no `adb` runs. A
whole phone run to delivery installs nothing. Switch-off: `off_rule1_install` (every test
here goes red)."""

from pathlib import Path

import pytest

from apk_fake import fake_apk
from app_factory import devices, runner
from app_factory.config import Settings
from app_factory.errors import NotApprovedError
from app_factory.record import open_record
from devices_fakes import SERIAL, phone_run, user_adb

RUN_ID = "r-20261208-0a0b0c"
PKG = "dev.appfactory.r20261208"
PHONE = devices.Device(id=SERIAL, kind="usb", model="SM F731B", state="device")


def _apk(tmp_path: Path) -> tuple[Path, str]:
    src = tmp_path / "built.apk"
    src.write_bytes(fake_apk(PKG, b"ARM64APK" * 10))
    artifacts = tmp_path / "artifacts" / RUN_ID
    sha = devices.keep_apk(src, artifacts, "arm64")
    assert sha is not None
    return artifacts / "apk-arm64.apk", sha


def test_install_without_an_approval_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = user_adb(tmp_path, monkeypatch)
    record = open_record(tmp_path / "factory.sqlite")
    apk, sha = _apk(tmp_path)
    settings = phone_settings(tmp_path)
    mine = devices.device_hash(settings, SERIAL)
    with pytest.raises(NotApprovedError):
        devices.install(record, RUN_ID, settings, PHONE, mine, apk, sha, package=PKG)
    assert fake.calls() == []


def test_an_approval_for_another_device_or_apk_does_not_count(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = user_adb(tmp_path, monkeypatch)
    record = open_record(tmp_path / "factory.sqlite")
    apk, sha = _apk(tmp_path)
    settings = phone_settings(tmp_path)
    mine = devices.device_hash(settings, SERIAL)
    for key in (
        devices.approval_key(devices.device_hash(settings, "OTHER"), sha),
        devices.approval_key(mine, "f" * 64),
    ):
        record.record_approval(RUN_ID, "install", "approve", "t", None, commit=key)
    record.record_approval("r-20261208-ffffff", "install", "approve", "t", None,
                           commit=devices.approval_key(mine, sha))  # fmt: skip
    with pytest.raises(NotApprovedError):
        devices.install(record, RUN_ID, settings, PHONE, mine, apk, sha, package=PKG)
    assert fake.calls() == []

    runner.record_install_approval(record, RUN_ID, "t", mine, sha)
    assert devices.install(record, RUN_ID, settings, PHONE, mine, apk, sha, package=PKG) == "ok"
    assert [c[2] for c in fake.installs()] == ["install", "shell"]


def test_a_whole_phone_run_to_delivery_installs_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = user_adb(tmp_path, monkeypatch)
    run = phone_run(tmp_path, monkeypatch, deliver=True)
    try:
        assert fake.calls() == []
        assert not run.engine.record.has_approval(run.run_id, "install", "approve")
        events = run.engine.record.events_after(0, run.run_id)
        assert [e for e in events if e.type == "install"] == []
        apk, sha = _apk(tmp_path)
        with pytest.raises(NotApprovedError):
            mine = devices.device_hash(run.m.settings, SERIAL)
            devices.install(
                run.engine.record, run.run_id, run.m.settings, PHONE, mine, apk, sha, package=PKG
            )
        assert fake.calls() == []
    finally:
        run.engine.close()


def phone_settings(tmp_path: Path) -> Settings:
    return Settings.for_data_dir(tmp_path / "data", env_file=tmp_path / ".env")
