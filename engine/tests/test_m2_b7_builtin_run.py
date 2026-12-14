"""B7: the `builtin` scenario and the live wiring (ADR-005 sections 4, 10.11).

A whole scripted run with `BuiltinBuilder` + `WebChecker` writes a real page, passes the
checks with a screenshot and is delivered; the builder's `run_check` reaches the checker and
its tool calls are `tool_call` events; live mode chooses `live_plugs()` (no call made); the
reviewer gets an image part only when a screenshot exists, and `reviewable` / `keep_cited`
take `screenshot` rules then; a provider error with the image is retried once without it
and the review entry records `"image": false`.
"""

import base64
import dataclasses
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import httpx2
import openai
import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from app_factory import nodes, prompts, rulebook, scenarios
from app_factory.builder import BuiltinBuilder
from app_factory.checks_web import WebChecker
from app_factory.config import Settings
from app_factory.plugs import (
    FakePublisher,
    LiveLearner,
    LiveReviewer,
    Plugs,
    ReviewRequest,
    ScriptedBuilder,
    ScriptedChecker,
    ScriptedLearner,
    live_plugs,
)
from app_factory.runner import Engine
from app_factory.scripted import ScriptedModels, structured
from app_factory.state import ReviewReply
from proc import own_chrome_pids

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64


def _chrome_pids() -> set[int]:
    return own_chrome_pids()  # this test process's Chromium only (see `proc.MARK`)


def _image_parts(message: Any) -> list[dict[str, Any]]:
    content = message.content
    if isinstance(content, str):
        return []
    return [p for p in content if isinstance(p, dict) and p.get("type") == "image_url"]


def _human(call: Any) -> HumanMessage:
    (human,) = [m for m in call.messages if isinstance(m, HumanMessage)]
    return human


def _text(message: Any) -> str:
    content = message.content
    if isinstance(content, str):
        return content
    return "".join(str(p.get("text", "")) for p in content if isinstance(p, dict))


# --- the whole run ---


@pytest.mark.browser
def test_builtin_run_writes_a_real_page_and_is_delivered_with_a_screenshot(
    tmp_settings: Settings,
) -> None:
    before = _chrome_pids()
    settings = dataclasses.replace(tmp_settings, scenario="builtin")
    engine = Engine(settings)
    try:
        assert isinstance(engine.plugs.builder, BuiltinBuilder)
        assert isinstance(engine.plugs.checker, WebChecker)
        assert isinstance(engine.plugs.reviewer, LiveReviewer)
        run_id = engine.start("a tip calculator")
        view = engine.answer(
            run_id, "spec", {"decision": "approve", "criteria": ["c01", "c02"]}, "t"
        )
        assert view.waiting_for == "result"
        values = engine.state(run_id).values

        # The real checker's probe ran the criteria through the builder (ADR-009, review
        # finding 4): after the write, and at the done claim; everything passes.
        rows = engine.record.build_steps(run_id)
        probed = [r for r in rows if r["probed"]]
        assert len(probed) == 2, rows
        assert all(r["passed"] == r["total"] == 7 for r in probed)
        assert "criterion:c02" in probed[-1]["passing"]
        assert view.progress == {"passed": 7, "total": 7, "round": 0, "step": 3}
        assert not any(e.type == "done_refused" for e in engine.record.events_after(0, run_id))
        first = engine.models.calls_for("builder:r0:s1")[0]  # type: ignore[attr-defined]
        assert '#out contains "15.00"' in str(first.messages[1].content)

        (build,) = values["builds"]
        assert build["status"] == "done"
        assert build["files"] == ["index.html"]
        assert build["assumptions"] == ["one page is enough"]
        page = Path(values["workspace"]) / "index.html"
        assert "<h1>" in page.read_text()

        (checks,) = values["checks"]
        assert checks["passed"] is True, checks
        assert [i["name"] for i in checks["items"]][-2:] == ["criterion:c01", "criterion:c02"]
        assert checks["screenshot"] == f"artifacts/{run_id}/screenshot-r0.png"
        assert (settings.data_dir / checks["screenshot"]).read_bytes()[:4] == b"\x89PNG"
        assert checks["review_image"] == f"artifacts/{run_id}/review-r0.jpg"

        (review,) = values["reviews"]
        assert review["findings"] == [] and review["image"] is True

        assert isinstance(engine.models, ScriptedModels)
        # the builder's run_check reached the checker (`only`): the tool result says passed
        third = engine.models.calls_for("builder:r0:s3")[0]
        results = [str(m.content) for m in third.messages if isinstance(m, ToolMessage)]
        assert results[-1].startswith("page-opens: passed"), results
        (reviewer_call,) = engine.models.calls_for("reviewer:r0")
        (part,) = _image_parts(_human(reviewer_call))
        assert part["image_url"]["url"].startswith("data:image/jpeg;base64,/9j/")
        assert "demo-006" in _text(_human(reviewer_call))  # a screenshot rule, shown

        events = [e for e in engine.record.events_after(0, run_id) if e.type == "tool_call"]
        assert [e.data["tool"] for e in events] == ["write_file", "run_check"]
        for e in events:
            # M6e: a write carries a path hash, never the path itself
            extra = {"path"} if e.data["tool"] == "write_file" else set()
            assert set(e.data) == {"tool", "outcome", "duration_ms"} | extra
            assert "index.html" not in str(e.data)
            assert e.data["outcome"] == "ok" and e.stage == "build"

        done = engine.answer(run_id, "result", {"decision": "accept"}, "t")
        assert done.summary.status == "delivered"
        delivered = engine.state(run_id).values["delivered"]
        assert len(delivered["commit"]) == 40
    finally:
        engine.close()
    deadline = time.monotonic() + 5
    while _chrome_pids() - before and time.monotonic() < deadline:
        time.sleep(0.1)
    assert not (_chrome_pids() - before), "a Chromium process outlived the run"


# --- plug choice by mode ---


def test_live_mode_chooses_live_plugs_and_makes_no_call(tmp_settings: Settings) -> None:
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(500)

    settings = dataclasses.replace(tmp_settings, mode="live")
    engine = Engine(settings, http_transport=httpx.MockTransport(handle))
    try:
        plugs = engine.plugs
        assert isinstance(plugs.builder, BuiltinBuilder)
        assert plugs.builder.system_prompt == prompts.BUILDER_SYSTEM
        assert isinstance(plugs.checker, WebChecker)
        assert isinstance(plugs.reviewer, LiveReviewer)
        assert isinstance(plugs.learner, LiveLearner)
        assert isinstance(plugs.publisher, FakePublisher)
    finally:
        engine.close()
    assert seen == []


def test_live_plugs_are_new_each_time() -> None:
    a, b = live_plugs(), live_plugs()
    assert a.publisher is not b.publisher


def test_scripted_mode_keeps_the_scenarios_plugs(tmp_settings: Settings) -> None:
    engine = Engine(tmp_settings)
    try:
        assert isinstance(engine.plugs.builder, ScriptedBuilder)
        assert isinstance(engine.plugs.checker, ScriptedChecker)
        assert isinstance(engine.plugs.learner, ScriptedLearner)
    finally:
        engine.close()


# --- reviewable and keep_cited with a screenshot ---


def _snapshots(tmp_path: Path) -> list[dict[str, Any]]:
    folder = tmp_path / "rules"
    rulebook.seed_demo(folder, None)
    rules, _ = rulebook.Rulebook(folder).load()
    return [rulebook.snapshot(r) for r in rules if r.status == "approved"]


def test_reviewable_adds_screenshot_rules_only_with_a_screenshot(tmp_path: Path) -> None:
    rules = _snapshots(tmp_path)
    without = {r["id"] for r in rulebook.reviewable(rules)}
    with_image = {r["id"] for r in rulebook.reviewable(rules, screenshot=True)}
    assert "demo-006" not in without
    assert with_image == without | {"demo-006", "demo-012"}  # demo-012: M16, screenshot only
    assert "demo-007" not in with_image  # `neither` never


def test_keep_cited_keeps_a_screenshot_rule_only_with_a_screenshot(tmp_path: Path) -> None:
    rules = _snapshots(tmp_path)
    raw = [{"rule_id": "demo-006", "what": "pale text", "reason": "r"}]
    assert rulebook.keep_cited(raw, rules) == ([], 1)
    kept, dropped = rulebook.keep_cited(raw, rules, screenshot=True)
    assert dropped == 0
    assert [(f["rule_id"], f["scope"]) for f in kept] == [("demo-006", "visual-style")]


# --- the reviewer and the review node ---


class CapturingReviewer:
    def __init__(self) -> None:
        self.requests: list[ReviewRequest] = []

    def review(self, req: ReviewRequest) -> list[dict[str, Any]]:
        self.requests.append(req)
        return []


def _engine(settings: Settings, reviewer: Any, models: ScriptedModels | None = None) -> Engine:
    base = scenarios.load("happy", settings.data_dir)
    plugs = Plugs(
        builder=base.plugs.builder,
        checker=base.plugs.checker,
        reviewer=reviewer,
        learner=base.plugs.learner,
        publisher=base.plugs.publisher,
    )
    return Engine(settings, plugs=plugs, models=models or base.models)


@pytest.fixture
def started(tmp_settings: Settings) -> Iterator[tuple[Engine, str, CapturingReviewer]]:
    reviewer = CapturingReviewer()
    engine = _engine(tmp_settings, reviewer)
    run_id = engine.start("a todo app")
    yield engine, run_id, reviewer
    engine.close()


def _review_state(engine: Engine, run_id: str, review_image: str | None) -> dict[str, Any]:
    values = dict(engine.state(run_id).values)
    rules, _ = engine.rulebook.load()
    values["plan"] = {
        "target": "web-small",
        "standards": [],
        "rules": [rulebook.snapshot(r) for r in rules if rulebook.is_usable(r)],
    }
    values["builds"] = [{"round": 0, "status": "done", "summary": "built", "files": []}]
    values["checks"] = [
        {"round": 0, "passed": True, "items": [], "screenshot": None, "review_image": None},
        {"round": 0, "passed": True, "items": [], "screenshot": None, "review_image": review_image},
    ]
    return values


def test_the_review_node_passes_the_latest_review_image(
    started: tuple[Engine, str, CapturingReviewer],
) -> None:
    engine, run_id, reviewer = started
    rel = f"artifacts/{run_id}/review-r0.jpg"
    image = engine.settings.data_dir / rel
    image.parent.mkdir(parents=True, exist_ok=True)
    image.write_bytes(JPEG)
    nodes.review(_review_state(engine, run_id, rel), engine.ctx)  # type: ignore[arg-type]
    req = reviewer.requests[-1]
    assert req.screenshot is not None and req.screenshot.is_absolute()
    assert req.screenshot == image.resolve()
    assert "demo-006" in {r["id"] for r in req.rules}


@pytest.mark.parametrize(
    "rel", [None, "artifacts/x/missing.jpg", "../outside.jpg", "/etc/hostname"]
)
def test_no_screenshot_when_none_missing_or_outside_the_data_folder(
    started: tuple[Engine, str, CapturingReviewer], rel: str | None
) -> None:
    engine, run_id, reviewer = started
    (engine.settings.data_dir.parent / "outside.jpg").write_bytes(JPEG)
    nodes.review(_review_state(engine, run_id, rel), engine.ctx)  # type: ignore[arg-type]
    req = reviewer.requests[-1]
    assert req.screenshot is None
    assert "demo-006" not in {r["id"] for r in req.rules}


def _live_review(
    tmp_settings: Settings, reply: Any, *, with_image: bool
) -> tuple[Engine, str, dict[str, Any], ScriptedModels]:
    models = scenarios.load("happy", tmp_settings.data_dir).models
    assert isinstance(models, ScriptedModels)
    models._replies["reviewer:r0"] = reply  # this test's reviewer reply
    engine = _engine(tmp_settings, LiveReviewer(), models)
    run_id = engine.start("a todo app")
    rel = None
    if with_image:
        rel = f"artifacts/{run_id}/review-r0.jpg"
        path = engine.settings.data_dir / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(JPEG)
    ws = Path(engine.state(run_id).values["workspace"])
    (ws / "index.html").write_text("<h1>Todo</h1>")
    try:
        update, _ = nodes.review(_review_state(engine, run_id, rel), engine.ctx)  # type: ignore[arg-type]
    except BaseException:
        engine.close()
        raise
    return engine, run_id, update["reviews"][-1], models


def test_live_reviewer_adds_one_image_part_only_with_a_screenshot(tmp_settings: Settings) -> None:
    reply = structured(ReviewReply, {"findings": []})
    engine, _, entry, models = _live_review(tmp_settings, reply, with_image=True)
    engine.close()
    (call,) = models.calls_for("reviewer:r0")
    (part,) = _image_parts(_human(call))
    assert part["image_url"]["url"] == "data:image/jpeg;base64," + base64.b64encode(JPEG).decode()
    assert entry["image"] is True
    assert "<h1>" not in _text(_human(call))  # the file is in an escaped block
    assert "&lt;h1&gt;Todo" in _text(_human(call))


def test_live_reviewer_sends_no_image_without_a_screenshot(tmp_settings: Settings) -> None:
    reply = structured(ReviewReply, {"findings": []})
    engine, _, entry, models = _live_review(tmp_settings, reply, with_image=False)
    engine.close()
    (call,) = models.calls_for("reviewer:r0")
    assert _image_parts(_human(call)) == []
    assert "image" not in entry
    assert "demo-006" not in _text(_human(call))


def _provider_error() -> openai.APIStatusError:
    # openai builds its errors on httpx2 (its own copy of httpx)
    request = httpx2.Request("POST", "http://127.0.0.1:9/v1/chat/completions")
    return openai.BadRequestError(
        "image input is not supported", response=httpx2.Response(400, request=request), body=None
    )


def test_a_provider_error_with_the_image_is_retried_once_without_it(
    tmp_settings: Settings,
) -> None:
    answers = iter(
        [
            _provider_error(),
            structured(
                ReviewReply,
                {
                    "findings": [
                        {"rule_id": "demo-006", "what": "pale text", "reason": "r"},
                        {"rule_id": "demo-001", "what": "no heading", "reason": "r"},
                    ]
                },
            ),
        ]
    )

    def reply() -> AIMessage:
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    engine, run_id, entry, models = _live_review(tmp_settings, reply, with_image=True)
    try:
        first, second = models.calls_for("reviewer:r0")
        assert len(_image_parts(_human(first))) == 1
        assert _image_parts(_human(second)) == []
        assert "demo-006" not in _text(_human(second))  # no screenshot rule without the image
        assert entry["image"] is False
        # without the image a screenshot rule cannot be cited: that finding is dropped
        assert [f["rule_id"] for f in entry["findings"]] == ["demo-001"]
        assert entry["dropped"] == 1
        booked = [
            e.data["outcome"]
            for e in engine.record.events_after(0, run_id)
            if e.type == "model_call" and e.data["role"] == "reviewer:r0"
        ]
        assert booked == ["error", "ok"]
    finally:
        engine.close()


def test_a_provider_error_without_an_image_is_not_retried(tmp_settings: Settings) -> None:
    def reply() -> AIMessage:
        raise _provider_error()

    with pytest.raises(openai.BadRequestError):
        _live_review(tmp_settings, reply, with_image=False)


def test_a_server_error_with_the_image_is_retried_once_without_it(
    tmp_settings: Settings,
) -> None:
    # M2 fix 1: a 503 is a `ModelTransientError` now; with the image it is still a provider
    # error, so the reviewer retries once without the image (at most 2 calls per attempt).
    request = httpx2.Request("POST", "http://127.0.0.1:9/v1/chat/completions")
    unavailable = openai.InternalServerError(
        "busy", response=httpx2.Response(503, request=request), body=None
    )
    answers = iter([unavailable, structured(ReviewReply, {"findings": []})])

    def reply() -> AIMessage:
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    engine, _, entry, models = _live_review(tmp_settings, reply, with_image=True)
    try:
        first, second = models.calls_for("reviewer:r0")
        assert len(_image_parts(_human(first))) == 1
        assert _image_parts(_human(second)) == []
        assert entry["image"] is False
    finally:
        engine.close()
