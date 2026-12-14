"""X12: the result of an outside build (ADR-017 sections 6.1, 7). `builds[-1]["outside"]`
holds `builder`, `version`, one entry per invocation, the trace and `unseen` equal to
`UNSEEN[builder]`; the result approval's payload carries it; no raw output line, tool
call, file content or link target is in the state, the record or the events."""

import sqlite3
from pathlib import Path

from app_factory import outside_builder
from outside_fakes import (
    DONE_TEXT,
    approve,
    engine_for,
    oc_step,
    oc_text,
    oc_tool,
    settings_for,
    stand_in,
    write_page,
)

TOOL = "TOOL-MARKER-7f3a"
CONTENT = "CONTENT-MARKER-91c2"
TARGET = "LINK-MARKER-55d0"
ENTRY_KEYS = {
    "n", "exit", "killed", "seconds", "calls", "input_tokens", "output_tokens", "cost_usd",
    "cost_status", "removed", "odd_files", "over_limits", "escaped", "survivors",
}  # fmt: skip


def test_the_result_holds_totals_only(tmp_path: Path) -> None:
    page = f"<h1>Page</h1><p>[c01] [c02] [c03]</p><!-- {CONTENT} -->"
    plan = [[
        oc_text("thinking"),
        oc_tool(TOOL),
        ["raw", f"raw line {TOOL}"],
        write_page(page),
        ["symlink", "x.txt", f"/nowhere/{TARGET}"],
        oc_step(10, 2, 0.001),
        oc_text(DONE_TEXT),
        oc_step(20, 3, 0.001),
    ]]  # fmt: skip
    fake = stand_in(tmp_path / "bin", plan)
    settings = settings_for(tmp_path, fake.program)
    engine = engine_for(settings)
    try:
        run_id = engine.start("a shopping list")
        view = engine.answer(run_id, "spec", approve(), "t")
        assert view.waiting_for == "result"
        pending = view.pending
        assert pending is not None
        outside = pending["build"]["outside"]
        assert outside == engine.state(run_id).values["builds"][-1]["outside"]
        assert outside["builder"] == "opencode"
        assert outside["version"] == "9.9.9 (stand-in)"
        assert outside["unseen"] == list(outside_builder.UNSEEN["opencode"])
        (entry,) = outside["invocations"]
        assert set(entry) == ENTRY_KEYS
        assert entry["removed"]["links"] == 1 and entry["removed"]["links_out"] == 1
        (fact,) = outside["trace"]
        assert set(fact) == {"message", "changed", "passing", "failed", "total"}
        assert "index.html" not in str(fact)  # paths are hashed
        assert pending["build"]["summary"] == DONE_TEXT

        events = str([e.data for e in engine.record.events_after(0, run_id)])
        state = str(engine.state(run_id).values)
        for marker in (TOOL, CONTENT, TARGET):
            assert marker not in state, marker
            assert marker not in events, marker
            for db in (settings.record_path, settings.checkpoints_path):
                assert not _holds(db, marker), (db.name, marker)
    finally:
        engine.close()


def _holds(db: Path, marker: str) -> bool:
    conn = sqlite3.connect(db)
    try:
        for (table,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'"):
            for row in conn.execute(f'SELECT * FROM "{table}"'):
                for value in row:
                    if isinstance(value, bytes) and marker.encode() in value:
                        return True
                    if isinstance(value, str) and marker in value:
                        return True
    finally:
        conn.close()
    return False
