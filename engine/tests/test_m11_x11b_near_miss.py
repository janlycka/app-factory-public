"""X11b: the guard's near misses for an outside builder (ADR-017 section 5.3): one
rollback; a change between identical messages; every criterion passing; `loop:check`
never fires from probe failures. None of them stops the run."""

import hashlib
from pathlib import Path
from typing import Any

from app_factory import guard, outside_builder
from app_factory.caps import Caps
from app_factory.outside_builder import OutsideBuilder
from outside_fakes import (
    PASS_PAGE,
    Harness,
    approve,
    engine_for,
    oc_step,
    oc_success,
    oc_text,
    settings_for,
    stand_in,
    write_page,
)


def _page(version: str) -> list[list[Any]]:
    return [write_page(f"<h1>[c01] {version}</h1>"), oc_text("done"), oc_step()]


def test_one_rollback_does_not_stop(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [_page("A"), _page("B"), _page("A"), oc_success(PASS_PAGE)])
    engine = engine_for(settings_for(tmp_path, fake.program))
    try:
        run_id = engine.start("a shopping list")
        view = engine.answer(run_id, "spec", approve(), "t")
        assert view.waiting_for == "result"
        rows = engine.record.build_steps(run_id)
        assert [r["backward"] for r in rows] == [0, 0, 1, 0]
        assert all(r["guard"] is None for r in rows)
    finally:
        engine.close()


def _fact(message: str, changed: dict[str, str] | None = None, **kw: Any) -> dict[str, Any]:
    return {"message": message, "changed": changed or {}, "passing": [], "failed": [],
            "total": 8, **kw}  # fmt: skip


def test_a_change_between_identical_messages_does_not_stop(tmp_path: Path) -> None:
    fake = stand_in(tmp_path / "bin", [[oc_text("nothing"), oc_step()]])
    h = Harness(settings_for(tmp_path, fake.program))
    req = h.request(round=2)
    sha = hashlib.sha256(outside_builder.message(req).encode("utf-8")).hexdigest()
    earlier = [_fact(sha), _fact(sha, {"abc": "1" * 64})]
    builder = OutsideBuilder("opencode", fake.program.resolve(), h.settings, earlier=earlier)
    result = builder.build(req)
    assert result["status"] == "incomplete"  # refused twice; never a guard stop
    assert all(s["guard"] is None for s in h.steps)


def test_every_criterion_passing_never_stalls() -> None:
    names = [f"criterion:c0{i}" for i in (1, 2, 3)] + ["index-exists"]
    facts = [_fact(f"m{i}", {"p": f"{i}" * 64}, passing=names, total=4) for i in range(10)]
    trace = guard.Trace([outside_builder.step_of(f) for f in facts])
    assert guard.signals(trace, Caps()) == []


def test_probe_failures_never_make_loop_check() -> None:
    failed = [["criterion:c03", "expect 1 visible: not found"]]
    facts = [
        _fact(f"m{i}", {"p": f"{i}" * 64}, passing=[f"x{i}"], failed=failed, total=9)
        for i in range(10)
    ]
    trace = guard.Trace([outside_builder.step_of(f) for f in facts])
    assert "loop:check" not in guard.signals(trace, Caps())
    assert all(c.failed_check is None for s in trace.steps for c in s.calls)
