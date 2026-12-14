"""L5 (ADR-004 10.11): a whole run in `live` mode against the stub as a local server, from
the CLI in new processes: `factory run` -> spec approval -> build, checks, review -> result
approval (a correction, so `learn` runs too) -> delivered. Every model call goes to the stub,
each is booked `custom` / `local` at $0 known. `--auto-approve` is still refused in live mode.
The plugs are the live ones (ADR-005 section 4): the built-in builder writes the stub's page,
the browser checks open it, and the reviewer gets the screenshot as an image part."""

import sqlite3
from pathlib import Path

import pytest

from proc import run_factory, run_id_of
from stub_openai import StubServer


def _live_env(url: str) -> dict[str, str]:
    return {
        "FACTORY_MODE": "live",
        "FACTORY_MODEL_SERVER": "custom",
        "FACTORY_MODEL_BASE_URL": url,
        "FACTORY_MODEL_BUILDER": "stub-big",
        "FACTORY_MODEL_LIGHT": "stub-small",
    }


@pytest.mark.browser
def test_a_live_run_against_a_local_server(tmp_path: Path) -> None:
    data = tmp_path / "data"
    with StubServer() as stub:
        env = _live_env(stub.url)
        first = run_factory(["run", "a todo app"], data, env)
        assert first.returncode == 0, first.stderr
        assert "[live]" in first.stdout
        assert "[scripted]" not in first.stdout
        run_id = run_id_of(first.stdout)
        assert "waiting for spec approval" in first.stdout

        second = run_factory(["answer", run_id, "spec", "--approve"], data, env)
        assert second.returncode == 0, second.stderr
        assert "waiting for result approval" in second.stdout

        third = run_factory(
            ["answer", run_id, "result", "--correct", "Add a heading", "--reason", "No title"],
            data,
            env,
        )
        assert third.returncode == 0, third.stderr
        assert "status delivered" in third.stdout

        show = run_factory(["show", run_id], data, env)
        assert show.returncode == 0, show.stderr
        assert "cost 0.0000 USD known, 0 unknown" in show.stdout
        seen = stub.seen

    with sqlite3.connect(data / "factory.sqlite") as conn:
        calls = conn.execute(
            "SELECT role, model_id, server, cost_usd, cost_status, outcome FROM model_calls"
            " WHERE run_id = ? ORDER BY id",
            (run_id,),
        ).fetchall()
    assert [c[0] for c in calls] == [
        "shape",
        "overview",
        "layouts",
        "builder:r0:s1",
        "builder:r0:s2",
        "reviewer:r0",
        "learner",
    ]
    assert {c[1:] for c in calls} >= {("stub-small", "custom", 0.0, "local", "ok")}
    assert {(c[2], c[3], c[4], c[5]) for c in calls} == {("custom", 0.0, "local", "ok")}
    assert calls[3][1] == "stub-big"  # the first builder call (overview 1, M22; layouts 2, M8)
    assert len(seen) == len(calls)
    review = seen[5].body["messages"][-1]["content"]
    assert [p["type"] for p in review] == ["text", "image_url"]
    assert review[1]["image_url"]["url"].startswith("data:image/jpeg;base64,")
    assert (data / "workspaces" / run_id / "index.html").is_file()
    assert {s.headers["authorization"] for s in seen} == {"Bearer not-needed"}


def test_auto_approve_is_refused_in_live_mode(tmp_path: Path) -> None:
    with StubServer() as stub:
        done = run_factory(
            ["run", "a todo app", "--auto-approve"], tmp_path / "data", _live_env(stub.url)
        )
        assert stub.seen == []
    assert done.returncode == 2
    assert "--auto-approve" in done.stderr
