"""C1: one command, `factory run "<idea>" --auto-approve`, takes a run from the idea to
`deliver` with fixed replies, through every stage in order (the fix round included), and
the workspace ends as a git repository with one commit."""

import subprocess
from pathlib import Path

from app_factory.record import open_record
from proc import run_factory, run_id_of

EXPECTED = [
    "intake",
    "shape",
    "layouts",
    "approve_spec",
    "plan",
    "build",
    "checks",
    "review",
    "build",
    "checks",
    "review",
    "approve_result",
    "deliver",
]


def test_one_command_runs_idea_to_delivery(tmp_path: Path) -> None:
    data = tmp_path / "data"
    done = run_factory(["run", "a todo app", "--auto-approve"], data)
    assert done.returncode == 0, done.stderr
    lines = done.stdout.strip().splitlines()
    assert lines and all("[scripted]" in line for line in lines)
    run_id = run_id_of(done.stdout)
    assert "status delivered" in done.stdout

    rec = open_record(data / "factory.sqlite")
    try:
        events = rec.events_after(0, run_id)
        finished = [
            e.stage for e in events if e.type == "stage_finished" and e.data["outcome"] == "ok"
        ]
        assert finished == EXPECTED
        rounds = [
            e.data["round"]
            for e in events
            if e.type == "stage_finished" and e.stage in ("build", "review")
        ]
        assert rounds == [0, 0, 1, 1]
        assert events[-1].type == "run_finished"
        assert events[-1].data == {"outcome": "delivered"}
        summary = rec.run(run_id)
        assert summary is not None and summary.status == "delivered"
    finally:
        rec.close()

    ws = data / "workspaces" / run_id
    assert (ws / "index.html").is_file()
    count = subprocess.run(
        ["git", "rev-list", "--count", "HEAD"],
        cwd=ws,
        capture_output=True,
        text=True,
        check=True,
    )
    assert count.stdout.strip() == "1"
