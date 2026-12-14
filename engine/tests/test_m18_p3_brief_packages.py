"""P3: the phone builder's brief names the packages setup warmed."""

import json
from pathlib import Path

from app_factory import flutter_env, outside_builder
from outside_fakes import PHONE_PASS, PhoneHarness, oc_phone_success, settings_for, stand_in


def test_phone_build_reads_warmed_package_versions_for_each_brief(tmp_path: Path) -> None:
    """P3: each brief uses current versions and omits packages outside the warm list."""
    fake = stand_in(tmp_path / "bin", [oc_phone_success(PHONE_PASS)])
    harness = PhoneHarness(settings_for(tmp_path, fake.program))
    build = outside_builder.OutsideBuilder("opencode", fake.program, harness.settings)
    ready = flutter_env.ready_path(harness.settings)
    ready.parent.mkdir(parents=True)
    data = {
        "warm": ["shared_preferences", "path_provider", "url_launcher"],
        "packages": {
            "shared_preferences": "2.5.1",
            "path_provider": "2.1.5",
            "url_launcher": "6.3.2",
            "url_launcher_android": "6.3.8",
            "sqflite": "2.4.0",
        },
    }
    for n, version in enumerate(("6.3.2", "6.3.3")):
        data["packages"]["url_launcher"] = version
        ready.write_text(json.dumps(data), encoding="utf-8")
        assert build.build(harness.request(round=n))["status"] == "done"
        message = fake.inv(n)["message"]
        assert "use exactly `shared_preferences: 2.5.1`" in message
        assert "use exactly `path_provider: 2.1.5`" in message
        assert f"use exactly `url_launcher: {version}`" in message
        assert "Any other version needs a download, which the checks refuse." in message
        assert "url_launcher_android" not in message
        assert "sqflite" not in message
        assert "other than shared_preferences and path_provider" not in message


def test_phone_build_without_ready_json_names_no_warmed_packages(tmp_path: Path) -> None:
    """P3: without ready.json the phone brief says no Android package is warmed."""
    fake = stand_in(tmp_path / "bin", [oc_phone_success(PHONE_PASS)])
    harness = PhoneHarness(settings_for(tmp_path, fake.program))
    outside_builder.OutsideBuilder("opencode", fake.program, harness.settings).build(
        harness.request()
    )
    message = fake.inv(0)["message"]
    assert "No package with Android code is warmed yet." in message
    assert "shared_preferences" not in message
    assert "path_provider" not in message
