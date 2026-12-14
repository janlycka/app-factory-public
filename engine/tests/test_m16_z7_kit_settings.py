"""Close-out S9: the Flutter kit never runs with the wrong settings. `CheckRequest` carries
the run's settings; `LiveFlutterKit.check` uses them, so a kit made fresh (evaluation C
makes one per call) or one whose `ready` ran in another process (a resume at `build`)
does not fall back to the environment's. The engine's probe and checks requests, and
evaluation C's loop-arm checks and end measure, all carry them."""

import dataclasses
from pathlib import Path
from typing import Any

import pytest

from app_factory import config, eval_c
from app_factory.flutter_checks import LiveFlutterKit
from app_factory.plugs import CheckRequest, ScriptedFlutterKit
from flutter_fakes import CRITS, item, make_machine
from outside_fakes import (
    PHONE_IDEA,
    oc_phone_success,
    phone_approve,
    phone_engine,
    settings_for,
    stand_in,
)


def test_a_fresh_kit_uses_the_requests_settings_not_the_environments(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch, tool={"test:criteria": {"pass": "all"}})

    def no_env(*_a: Any, **_k: Any) -> Any:
        raise AssertionError("the kit read the environment's settings")

    monkeypatch.setattr(config.Settings, "from_env", classmethod(no_env))
    req = dataclasses.replace(m.request(), settings=m.settings)
    result = LiveFlutterKit().check(req)
    assert item(result, "pub-get")["passed"] is True
    assert all(item(result, f"criterion:{c['id']}")["passed"] for c in CRITS)


@dataclasses.dataclass
class _Seen(ScriptedFlutterKit):
    seen: list[CheckRequest] = dataclasses.field(default_factory=list)

    def check(self, req: CheckRequest) -> dict[str, Any]:
        self.seen.append(req)
        return super().check(req)


def test_the_engines_requests_carry_the_runs_settings(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [oc_phone_success()])
    settings = settings_for(tmp_path, fake.program)
    kit = _Seen()
    engine = phone_engine(settings, kit=kit)
    try:
        run_id = engine.start(PHONE_IDEA)
        engine.answer(run_id, "spec", phone_approve(), "t")
    finally:
        engine.close()
    assert kit.seen
    assert {r.only for r in kit.seen} >= {"criteria", None}  # the probe and the checks
    assert all(r.settings is settings for r in kit.seen)


def test_evaluation_cs_end_measure_passes_the_sets_settings(tmp_path: Path) -> None:
    seen: list[CheckRequest] = []

    class Kit:
        def check(self, req: CheckRequest) -> dict[str, Any]:
            seen.append(req)
            return {"passed": True, "items": []}

    settings = config.Settings.for_data_dir(tmp_path / "data", env_file=tmp_path / ".env")
    ws = tmp_path / "ws"
    ws.mkdir()
    eval_c.end_measure(ws, [], Kit(), tmp_path / "end", settings=settings)
    assert seen[0].settings is settings
