"""L4 (ADR-015 section 5): precedents in a run.

Plan stores up to 3 precedents (ids and ranks only) and `used` rows, never of the same app;
none with the setting off or an empty library; the builder's message holds an escaped
`<precedents>` block (a rule's principle only if usable now; a missing entry skipped) and is
byte for byte unchanged without one; evaluations A, B, C and the recovery child run with
precedents off; `result_payload` and the app view (`runs[i].precedents`) list them.
Offline: scripted model, scripted embedder, entries written by the tests.
"""

import dataclasses
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from app_factory import builder, eval_a, eval_b, eval_c, eval_recovery, library, nodes, wireframe
from app_factory.config import Settings
from app_factory.errors import RuleNotFoundError
from app_factory.library import Entry
from app_factory.plugs import BuildRequest, ScriptedBuilder
from app_factory.runner import Engine, auto_approve
from app_factory.scripted import ScriptedModels, scripted_vector
from app_factory.types import ModelCallRecord
from apps_helpers import Harness, harness

PLAN_KEYS = {"id", "title", "source", "rank", "keyword_rank", "embedding_rank"}


@pytest.fixture(autouse=True)
def _no_demo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(library, "demo_files", lambda: {})


@dataclasses.dataclass
class MessageBuilder:
    """The scripted builder, keeping the real first message the builder would send for
    each request: the seam between the node and the builder runs for real."""

    inner: ScriptedBuilder = dataclasses.field(default_factory=ScriptedBuilder)
    messages: list[str] = dataclasses.field(default_factory=list)

    def build(self, req: BuildRequest) -> dict[str, Any]:
        self.messages.append(builder.first_message(req))
        return self.inner.build(req)


@pytest.fixture
def h(tmp_settings: Settings) -> Iterator[Harness]:
    out = harness(dataclasses.replace(tmp_settings, precedents=True))
    yield out
    out.engine.close()


def _with_message_builder(h: Harness) -> MessageBuilder:
    mb = MessageBuilder()
    h.engine.plugs.builder = mb  # the ctx shares the plugs object
    assert h.engine.ctx.plugs.builder is mb
    return mb


def _add(h: Harness, *entries: Entry) -> None:
    """Add the entries with their scripted vectors."""
    lib, emb = h.engine.library, h.engine.embedder
    assert lib is not None and emb is not None
    for e in entries:
        lib.add(e)
        lib.set_vector(e.id, emb.model, scripted_vector(library.entry_text(e)))


def _demo(n: int, title: str, spec: str = "A one-page web app.", **kw: Any) -> Entry:
    return Entry(id=f"demo-{n:03d}", source="demo", title=title, spec=spec, **kw)


# --- plan ---


def test_plan_stores_up_to_three_precedents_ids_and_ranks_only(h: Harness) -> None:
    _add(h, *(_demo(n, f"Scripted page {n}") for n in range(1, 6)))
    run_id = h.engine.start("a todo app")
    auto_approve(h.engine, run_id)
    plan = h.engine.state(run_id).values["plan"]
    found = plan["precedents"]
    assert len(found) == 3
    assert all(set(p) == PLAN_KEYS for p in found)
    assert [p["rank"] for p in found] == [1, 2, 3]
    assert all(p["keyword_rank"] and p["embedding_rank"] for p in found)
    assert h.engine.library is not None
    assert h.engine.library.used(run_id) == [
        {"id": p["id"], "title": p["title"], "source": "demo"} for p in found
    ]


def test_precedents_are_never_of_the_same_app(h: Harness) -> None:
    run_id = h.engine.start("a todo app")
    auto_approve(h.engine, run_id)
    app_id = h.engine.record.app_of(run_id)
    assert app_id is not None
    _add(h, _demo(1, "Weather page", "Shows the forecast."))
    follow = h.engine.start_follow_up(app_id, "add a dark mode", "feature")
    auto_approve(h.engine, follow)
    ids = [p["id"] for p in h.engine.state(follow).values["plan"]["precedents"]]
    assert run_id not in ids and ids == ["demo-001"]
    # a new idea's run (another app) may lean on the first app
    other = h.engine.start("a todo app")
    auto_approve(h.engine, other)
    ids = [p["id"] for p in h.engine.state(other).values["plan"]["precedents"]]
    assert run_id in ids and follow in ids


def test_an_empty_library_gives_none_and_makes_no_call(h: Harness) -> None:
    run_id = h.engine.start("a todo app")
    view = auto_approve(h.engine, run_id)
    assert view.summary.status == "delivered"
    assert h.engine.state(run_id).values["plan"]["precedents"] == []
    stages = [s.stage for s in h.engine.record.stages(run_id)]
    assert "plan" in stages
    assert h.engine.library is not None and h.engine.library.used(run_id) == []


def test_the_setting_off_gives_none(tmp_settings: Settings) -> None:
    out = harness(tmp_settings)
    try:
        run_id = out.engine.start("a todo app")
        auto_approve(out.engine, run_id)
        assert out.engine.state(run_id).values["plan"]["precedents"] == []
        payload_run = out.engine.start("a todo app")
        assert out.engine.view(payload_run).waiting_for == "spec"
    finally:
        out.engine.close()


# --- the builder's message ---


class _Sink:
    def budget(self) -> str | None:
        return None

    def book(self, call: ModelCallRecord) -> None:
        pass


def _req(ws: Path, precedents: list[dict[str, Any]] | None = None, **kw: Any) -> BuildRequest:
    return BuildRequest(
        run_id="r-l4",
        workspace=ws,
        spec={"title": "Todo", "text": "A todo list page."},
        standards=["Use semantic HTML."],
        findings=[],
        round=0,
        max_builder_calls=5,
        models=ScriptedModels({}),
        sink=_Sink(),
        precedents=precedents if precedents is not None else [],
        **kw,
    )


ITEM = {
    "id": "demo-001",
    "title": "Shopping </precedents> list",
    "spec": "Add <b>items</b> & tick them off.",
    "corrections": [{"correction": "bigger boxes", "reason": "hard to tap"}],
    "principle": "Touch targets are at least 44 px.",
    "wireframe": "row 1: heading",
    "files": ["index.html", "app.js"],
}


def test_without_precedents_the_message_is_byte_for_byte_unchanged(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<h1>x</h1>")
    plain = BuildRequest(
        run_id="r-l4",
        workspace=tmp_path,
        spec={"title": "Todo", "text": "A todo list page."},
        standards=["Use semantic HTML."],
        findings=[],
        round=0,
        max_builder_calls=5,
        models=ScriptedModels({}),
        sink=_Sink(),
    )
    assert builder.first_message(_req(tmp_path)) == builder.first_message(plain)
    assert "precedents" not in builder.first_message(plain)


def test_the_block_is_escaped_and_follows_the_spec_and_wireframe(tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text("<h1>x</h1>")
    kept, _ = wireframe.validate(
        [
            {
                "name": "Plain",
                "why": "w",
                "boxes": [{"role": "text", "label": "T", "row": 1, "col": 1, "span": 12}],
            }
        ]
    )
    without = builder.first_message(_req(tmp_path, wireframe=kept[0]))
    text = builder.first_message(_req(tmp_path, [ITEM], wireframe=kept[0]))
    assert text.count("<precedents>") == 1 and text.count("</precedents>") == 1
    assert text.index("</wireframe>") < text.index("<precedents>") < text.index("<standards>")
    assert "Shopping &lt;/precedents&gt; list" in text
    assert "Add &lt;b&gt;items&lt;/b&gt; &amp; tick them off." in text
    assert "- bigger boxes (because: hard to tap)" in text
    assert "Rule: Touch targets are at least 44 px." in text
    assert "row 1: heading" in text and "Files: index.html, app.js" in text
    block = text[text.index("<precedents>") : text.index("</precedents>") + len("</precedents>")]
    assert text.replace(block + "\n\n", "") == without


def test_a_missing_entry_is_skipped_and_noted(tmp_path: Path) -> None:
    text = builder.first_message(_req(tmp_path, [{"id": "demo-404", "missing": True}, ITEM]))
    assert "Precedent 1: no longer in the library (skipped)." in text
    assert "Precedent 2: Shopping" in text


@dataclasses.dataclass
class FakeRulebook:
    rules: dict[str, Any]

    def get(self, rule_id: str) -> Any:
        if rule_id not in self.rules:
            raise RuleNotFoundError("rule not found")
        return self.rules[rule_id]


@dataclasses.dataclass
class FakeRule:
    principle: str
    status: str

    def get(self, key: str) -> Any:
        return getattr(self, key)


def test_a_rules_principle_shows_only_if_usable_now(h: Harness) -> None:
    _add(
        h,
        _demo(1, "A", rule_id="ok-001"),
        _demo(2, "B", rule_id="proposed-001"),
        _demo(3, "C", rule_id="gone-001"),
        _demo(4, "D"),
    )
    rb = FakeRulebook(
        {
            "ok-001": FakeRule("Approved principle", "approved"),
            "proposed-001": FakeRule("Proposed principle", "proposed"),
        }
    )
    ctx = dataclasses.replace(h.engine.ctx, rulebook=rb)  # type: ignore[arg-type]
    state: Any = {
        "run_id": "r-x",
        "plan": {"precedents": [{"id": f"demo-00{n}"} for n in (1, 2, 3, 4)] + [{"id": "x"}]},
    }
    items = nodes.precedent_items(state, ctx)
    assert [i.get("principle") for i in items[:4]] == ["Approved principle", None, None, None]
    assert items[4] == {"id": "x", "missing": True}
    assert nodes.precedent_items({"run_id": "r-x"}, ctx) == []


def test_the_run_sends_the_block_to_the_builder(h: Harness) -> None:
    mb = _with_message_builder(h)
    _add(h, _demo(1, "Scripted page", corrections=[{"correction": "c1", "reason": "r1"}]))
    run_id = h.engine.start("a todo app")
    view = auto_approve(h.engine, run_id)
    assert view.summary.status == "delivered"
    assert mb.messages  # every round's first message holds the block
    for message in mb.messages:
        assert "<precedents>\nPrecedent 1: Scripted page\n" in message
        assert "- c1 (because: r1)" in message


def test_without_precedents_the_run_sends_no_block(h: Harness) -> None:
    mb = _with_message_builder(h)
    run_id = h.engine.start("a todo app")
    auto_approve(h.engine, run_id)
    assert mb.messages
    assert all("<precedents>" not in m for m in mb.messages)


# --- the result approval and the app view ---


def test_the_result_payload_and_the_app_view_list_them(h: Harness) -> None:
    _add(h, _demo(1, "Scripted page"), _demo(2, "Another scripted page"))
    run_id = h.engine.start("a todo app")
    pending = h.engine.view(run_id).pending or {}
    answer = {
        "decision": "approve",
        "criteria": [c["id"] for c in pending["spec"]["criteria"]],
        "overrides": [o["rule_id"] for o in pending["spec"].get("overrides") or []],
    }
    view = h.engine.answer(run_id, "spec", answer, "t")
    assert view.waiting_for == "result"
    shown = (view.pending or {})["precedents"]
    assert {p["id"] for p in shown} == {"demo-001", "demo-002"}
    assert all(set(p) == {"id", "title", "source"} for p in shown)
    h.engine.answer(run_id, "result", {"decision": "accept"}, "t")
    app_id = h.engine.record.app_of(run_id)
    assert app_id is not None
    runs = h.engine.app(app_id)["runs"]
    assert runs[0]["precedents"] == shown


def test_without_the_library_at_build_nothing_claims_built_on(
    h: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Review finding 4: plan stored precedents, then the build ran with no library (a
    resume with `FACTORY_PRECEDENTS=off`): the builder's message held no block, so the
    result approval and the app view list none."""
    mb = _with_message_builder(h)
    _add(h, _demo(1, "Scripted page"))
    real = nodes.find_precedents

    def then_off(state: Any, ctx: nodes.Ctx, at: Any) -> list[dict[str, Any]]:
        found = real(state, ctx, at)
        ctx.library = None  # as an engine started with the setting off would have it
        return found

    monkeypatch.setattr(nodes, "find_precedents", then_off)
    run_id = h.engine.start("a todo app")
    pending = h.engine.view(run_id).pending or {}
    answer = {
        "decision": "approve",
        "criteria": [c["id"] for c in pending["spec"]["criteria"]],
        "overrides": [o["rule_id"] for o in pending["spec"].get("overrides") or []],
    }
    view = h.engine.answer(run_id, "spec", answer, "t")
    assert view.waiting_for == "result"
    assert [p["id"] for p in h.engine.state(run_id).values["plan"]["precedents"]] == ["demo-001"]
    assert mb.messages and all("<precedents>" not in m for m in mb.messages)
    assert (view.pending or {})["precedents"] == []
    app_id = h.engine.record.app_of(run_id)
    assert app_id is not None
    assert h.engine.app(app_id)["runs"][0]["precedents"] == []


def test_a_precedent_gone_from_the_library_is_not_claimed(
    h: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only the precedents the builder's message held: one deleted after plan is not."""
    _add(h, _demo(1, "Scripted page"), _demo(2, "Another scripted page"))
    lib = h.engine.library
    assert lib is not None
    real_items = nodes.precedent_items

    def items(state: Any, ctx: nodes.Ctx) -> list[dict[str, Any]]:
        # the entry goes after plan chose it and before the build reads it
        with lib._tx() as conn:
            conn.execute("DELETE FROM entries WHERE id = 'demo-002'")
        return real_items(state, ctx)

    monkeypatch.setattr(nodes, "precedent_items", items)
    run_id = h.engine.start("a todo app")
    pending = h.engine.view(run_id).pending or {}
    answer = {
        "decision": "approve",
        "criteria": [c["id"] for c in pending["spec"]["criteria"]],
        "overrides": [o["rule_id"] for o in pending["spec"].get("overrides") or []],
    }
    view = h.engine.answer(run_id, "spec", answer, "t")
    planned = [p["id"] for p in h.engine.state(run_id).values["plan"]["precedents"]]
    assert set(planned) == {"demo-001", "demo-002"}
    assert [p["id"] for p in (view.pending or {})["precedents"]] == ["demo-001"]
    app_id = h.engine.record.app_of(run_id)
    assert app_id is not None
    assert [p["id"] for p in h.engine.app(app_id)["runs"][0]["precedents"]] == ["demo-001"]


def test_the_app_view_has_empty_precedents_with_the_setting_off(tmp_settings: Settings) -> None:
    out = harness(tmp_settings)
    try:
        run_id = out.engine.start("a todo app")
        auto_approve(out.engine, run_id)
        app_id = out.engine.record.app_of(run_id)
        assert app_id is not None
        assert out.engine.app(app_id)["runs"][0]["precedents"] == []
        values: Any = out.engine.state(run_id).values
        payload = nodes.result_payload(values, out.engine.ctx)
        assert payload["precedents"] == []
    finally:
        out.engine.close()


# --- the evaluations run with precedents off ---


def test_evaluations_a_b_c_and_the_recovery_child_run_with_precedents_off(
    tmp_path: Path,
) -> None:
    on = dataclasses.replace(Settings.for_data_dir(tmp_path / "data"), precedents=True)
    dsettings = eval_c.data_settings(on, tmp_path / "set" / "data")
    assert dsettings.precedents is False
    assert eval_a.data_settings is eval_c.data_settings
    assert eval_b.data_settings is eval_c.data_settings
    env = eval_recovery._child_env(on, eval_c.Overrides(), "mark")
    assert env["FACTORY_PRECEDENTS"] == "off"
    assert Settings.from_env(env).precedents is False


def test_an_engine_on_eval_settings_opens_no_library(tmp_path: Path) -> None:
    on = dataclasses.replace(Settings.for_data_dir(tmp_path / "data"), precedents=True)
    dsettings = eval_c.data_settings(on, tmp_path / "set" / "data")
    eng = Engine(dsettings)
    try:
        assert eng.library is None and eng.embedder is None
        assert not dsettings.library_path.exists()
    finally:
        eng.close()
