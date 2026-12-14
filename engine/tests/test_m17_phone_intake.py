"""M17 C12: the engine reads the phone's output (ADR-020 section 5).

The phone's golden test (`phone/test/intake_golden_test.dart`) writes the files of the
ideas repository after each of four steps: set up, an idea, a feature, a fix. Here one
temporary folder takes each state in turn, copied over it (a file from an earlier state
stays, as in the repository), with `ideas.db` built from `ideas.sql`. One engine, so one
`LocalIdeasSource` and one `IdeasService`, polls it after each state, so the baselines
persist as they would in use. Offline: the scripted model; Flutter never runs.
"""

import dataclasses
import shutil
import sqlite3
from pathlib import Path

from app_factory import ideas
from app_factory.config import IdeasSettings, Settings
from app_factory.runner import Engine
from requests_fixtures import requests_in

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "phone" / "test" / "golden" / "intake"
STATES = ("1-setup", "2-idea", "3-feature", "4-fix")
SPEC = "throwaway/tea-counter.md"
WAIT = 30.0


def _copy_state(state: str, folder: Path) -> None:
    """The state's files over `folder`; `ideas.db` built from `ideas.sql`, which goes."""
    source = GOLDEN / state
    assert source.is_dir(), f"no golden {state}: run the phone's intake_golden_test"
    for f in sorted(source.rglob("*")):
        if f.is_file():
            target = folder / f.relative_to(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(f, target)
    db = folder / "ideas.db"
    db.unlink(missing_ok=True)
    sql = folder / "ideas.sql"
    conn = sqlite3.connect(db)
    try:
        conn.executescript(sql.read_text(encoding="utf-8"))
        conn.commit()
    finally:
        conn.close()
    sql.unlink()


def _poll(engine: Engine) -> dict:
    status = engine.ideas.poll()
    assert status["last_error"] is None
    return status


def test_the_engine_reads_every_state_the_phone_writes(
    tmp_settings: Settings, tmp_path: Path
) -> None:
    folder = tmp_path / "ideas"
    folder.mkdir()
    engine = Engine(dataclasses.replace(tmp_settings, ideas=IdeasSettings(folder=folder)))
    try:
        assert isinstance(engine.ideas.source, ideas.LocalIdeasSource)
        key = engine.ideas.source.key

        # 1. Set up: both baselines at 0, nothing pulled.
        _copy_state("1-setup", folder)
        assert sorted(p.name for p in folder.iterdir()) == ["README.md", "ideas.db"]
        status = _poll(engine)
        assert status["baseline"] == "idea-000"
        assert engine.record.request_baseline(key) == 0
        assert status["ideas"] == []

        # 2. An idea: idea-001 pulled, its text the spec file.
        _copy_state("2-idea", folder)
        status = _poll(engine)
        (item,) = status["ideas"]
        assert item["idea_id"] == "idea-001"
        assert item["title"] == "Tea Counter"
        assert item["state"] == "pulled"
        assert item["skipped_reason"] is None
        spec = (folder / SPEC).read_text(encoding="utf-8")
        assert spec == (GOLDEN / "2-idea" / SPEC).read_text(encoding="utf-8")
        assert engine.record.idea_text(key, "idea-001") == spec
        (row,) = ideas.read_ideas_db((folder / "ideas.db").read_bytes())
        assert ideas.path_problem(row) is None
        assert row.path == SPEC

        # A person's start: the run waits at the spec approval, and so has an app.
        run_id = engine.ideas.start("idea-001", background=False)
        for t in engine.threads:
            t.join(timeout=WAIT)
        assert engine.view(run_id).waiting_for == "spec"
        app_id = engine.record.app_of(run_id)
        assert app_id is not None

        # 3. A feature for that idea's app.
        _copy_state("3-feature", folder)
        _poll(engine)
        rows = requests_in(engine.record.path)
        assert [(r["bug_id"], r["kind"], r["app_id"]) for r in rows] == [(1, "feature", app_id)]
        assert rows[0]["idea_id"] == "idea-001"
        assert rows[0]["title"] == "Chart of the last seven days"
        assert rows[0]["text"].startswith("Chart of the last seven days\n\n")
        assert rows[0]["reported_on"] == "2026-12-09"

        # 4. A fix.
        _copy_state("4-fix", folder)
        assert (folder / SPEC).read_text(encoding="utf-8") != spec
        _poll(engine)
        rows = requests_in(engine.record.path)
        assert [(r["bug_id"], r["kind"], r["app_id"]) for r in rows] == [
            (1, "feature", app_id),
            (2, "fix", app_id),
        ]
        assert rows[1]["title"] == "Count resets when the app closes"

        # No poll recorded an error; still one pulled idea.
        status = engine.ideas.status()
        assert status["last_error"] is None
        assert [i["idea_id"] for i in status["ideas"]] == ["idea-001"]
    finally:
        engine.close()
