"""M6e (ADR-010 metric table; maintainer notes section 3): a path hash per tool call.

P1: a `read_file` or `write_file` that ran reports `path` (12 hex digits of the sha256 of
the workspace-relative path, never the path) and, for a read, `chars`; other calls and
refused ones report neither. P2: evaluation C's run line counts reads, re-reads, their
characters and an estimated share of the builder's input tokens."""

import hashlib
from pathlib import Path
from typing import Any

import pytest

from app_factory import eval_metrics as m
from app_factory.builder import BuiltinBuilder
from app_factory.plugs import BuildRequest
from app_factory.scripted import ScriptedModels, call, calls, say

PAGE = "<!DOCTYPE html><html><body><h1>Hi</h1></body></html>"


class Sink:
    def budget(self) -> str | None:
        return None

    def book(self, call: Any) -> None:
        pass


def h(path: str) -> str:
    return hashlib.sha256(path.encode()).hexdigest()[:12]


def build(ws: Path, script: dict[str, Any]) -> list[tuple[str, str, dict[str, Any]]]:
    seen: list[tuple[str, str, dict[str, Any]]] = []
    req = BuildRequest(
        run_id="r-20261206-0a0b0c",
        workspace=ws,
        spec={"title": "Page", "text": "One page.", "questions": []},
        standards=[],
        findings=[],
        round=0,
        max_builder_calls=10,
        models=ScriptedModels(script),
        sink=Sink(),
        run_check=lambda name: {"passed": True, "items": []},
        on_tool=lambda tool, outcome, ms, facts=None: seen.append(
            (tool, outcome, dict(facts or {}))
        ),
    )
    BuiltinBuilder().build(req)
    return seen


@pytest.fixture
def ws(tmp_path: Path) -> Path:
    path = tmp_path / "ws"
    path.mkdir()
    return path


def test_reads_and_writes_report_a_path_hash_and_reads_their_size(ws: Path) -> None:
    seen = build(
        ws,
        {
            "builder:r0:s1": call("write_file", {"path": "app/index.html", "content": PAGE}),
            "builder:r0:s2": calls(
                ("read_file", {"path": "app/index.html"}),
                ("list_files", {}),
                ("run_check", {"name": "page-opens"}),
            ),
            "builder:r0:s3": say("Done."),
        },
    )
    assert seen[0] == ("write_file", "ok", {"path": h("app/index.html")})
    assert seen[1] == ("read_file", "ok", {"path": h("app/index.html"), "chars": len(PAGE)})
    assert seen[2] == ("list_files", "ok", {})
    assert seen[3][0] == "run_check" and seen[3][2] == {}
    assert all("index.html" not in str(facts) for _, _, facts in seen)


def test_a_refused_or_failed_call_reports_no_path(ws: Path) -> None:
    seen = build(
        ws,
        {
            "builder:r0:s1": calls(
                ("read_file", {"path": "missing.html"}),
                ("write_file", {"path": "../out.html", "content": PAGE}),
            ),
            "builder:r0:s2": say("Done."),
        },
    )
    assert [(t, f) for t, _, f in seen] == [("read_file", {}), ("write_file", {})]
    assert all(o != "ok" for _, o, _ in seen)


def test_both_writers_store_the_facts_in_the_event() -> None:
    import inspect

    from app_factory import eval_c, nodes

    for src in (inspect.getsource(nodes.build), inspect.getsource(eval_c)):
        assert '"duration_ms": ms, **(facts or {})' in src


def ev(tool: str, path: str | None = None, chars: int | None = None) -> dict[str, Any]:
    data: dict[str, Any] = {"tool": tool, "outcome": "ok", "duration_ms": 1}
    if path:
        data["path"] = h(path)
    if chars is not None:
        data["chars"] = chars
    return {"type": "tool_call", "stage": "build", "data": data}


def measure(events: list[dict[str, Any]], tokens: int | None) -> dict[str, Any]:
    calls_ = [] if tokens is None else [
        {"role": "builder:r0:s1", "input_tokens": tokens, "output_tokens": 10, "cost_usd": 0.0}
    ]  # fmt: skip
    return m.measure(
        arm="loop", criteria=[], rows=[], calls=calls_, events=events, end_items=[],
        end="done", seconds=1.0,
    )  # fmt: skip


def test_rereads_count_reads_of_a_path_already_read_or_written() -> None:
    out = measure(
        [
            ev("write_file", "a.html"),
            ev("read_file", "a.html", 400),  # written before: a re-read
            ev("read_file", "b.js", 200),  # first read
            ev("read_file", "b.js", 200),  # read before: a re-read
            ev("run_check"),
        ],
        tokens=1000,
    )
    assert (out["reads"], out["rereads"], out["reread_chars"]) == (3, 2, 600)
    assert out["reread_share"] == pytest.approx(600 / 4 / 1000)


def test_runs_recorded_before_the_hash_give_none() -> None:
    old = {"type": "tool_call", "stage": "build", "data": {"tool": "read_file", "outcome": "ok"}}
    out = measure([old], tokens=1000)
    assert out["reads"] == 1
    assert out["rereads"] is None and out["reread_chars"] is None and out["reread_share"] is None
    assert measure([ev("read_file", "a.html", 10)], tokens=None)["reread_share"] is None


def test_the_aggregate_is_the_mean_over_runs_that_have_it() -> None:
    assert "reread_share_mean" in m.AGG_KEYS
    assert any("M6e" in s for s in m.NOT_COMPUTABLE)
