"""L3 (ADR-015 section 4): adding entries.

A delivered run (new and follow-up) is added once, first without a call, with its spec,
corrections with reasons, `rule_id`, wireframe text and `git ls-tree` file names; its embed
is skipped when a vector exists (a repeated `_after` never pays twice); the start sweep adds
missed delivered runs and missing vectors (at most 20 each); a run that did not deliver is
not added; `FACTORY_PRECEDENTS=off` adds nothing and calls nothing. Offline: scripted model,
scripted embedder; the package's demo entries are left out (`demo_files` gives none).
"""

import dataclasses
import subprocess
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import Any

import pytest

from app_factory import library, models, nodes, runner, wireframe
from app_factory.config import Settings
from app_factory.errors import CapReachedError, ModelDeadlineError
from app_factory.library import Library
from app_factory.runner import Engine, auto_approve
from app_factory.scripted import ScriptedEmbedder
from apps_helpers import Harness, deliver_new, harness, join


@pytest.fixture(autouse=True)
def _no_demo(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(library, "demo_files", lambda: {})


@dataclasses.dataclass
class Recording:
    """The scripted embedder, recording each call and whether the entry it embeds for was
    already in the library when the call was made. `error` is raised for the library's
    calls only (plan's search still works)."""

    inner: ScriptedEmbedder = dataclasses.field(default_factory=ScriptedEmbedder)
    calls: list[tuple[str, tuple[str, ...]]] = dataclasses.field(default_factory=list)
    lib: Library | None = None
    present: list[bool] = dataclasses.field(default_factory=list)
    error: Exception | None = None

    @property
    def model(self) -> str:
        return self.inner.model

    def __call__(
        self, texts: Sequence[str], *, server: Any, role: str, sink: Any
    ) -> list[list[float]]:
        self.calls.append((role, tuple(texts)))
        if self.lib is not None and role == "library":
            self.present.append(self.lib.count() > 0)
        if self.error is not None and role == "library":
            raise self.error
        return self.inner(texts, server=server, role=role, sink=sink)

    def roles(self) -> list[str]:
        return [r for r, _ in self.calls]


def _on(settings: Settings) -> Settings:
    return dataclasses.replace(settings, precedents=True)


@dataclasses.dataclass
class On:
    h: Harness
    emb: Recording

    @property
    def engine(self) -> Engine:
        return self.h.engine

    @property
    def lib(self) -> Library:
        assert self.h.engine.library is not None
        return self.h.engine.library


@pytest.fixture
def on(tmp_settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Iterator[On]:
    emb = Recording()
    real_init = Engine.__init__

    def init(self: Engine, settings: Settings, **kw: Any) -> None:
        kw.setdefault("embedder", emb)
        real_init(self, settings, **kw)

    monkeypatch.setattr(Engine, "__init__", init)
    h = harness(_on(tmp_settings))
    emb.lib = h.engine.library
    yield On(h, emb)
    h.engine.close()


def _correct(engine: Engine, run_id: str) -> None:
    view = auto_approve_spec(engine, run_id)
    assert view.waiting_for == "result"
    answer = {"decision": "correct", "correction": "bigger buttons", "reason": "hard to tap"}
    view = engine.answer(run_id, "result", answer, "t")
    assert view.summary.status == "delivered"


def auto_approve_spec(engine: Engine, run_id: str) -> Any:
    view = engine.view(run_id)
    pending = view.pending or {}
    answer: dict[str, Any] = {
        "decision": "approve",
        "overrides": runner.proposed_overrides(pending),
        "criteria": runner.proposed_criteria(pending),
    }
    layouts = pending.get("layouts") or []
    if layouts:
        answer["layout"] = layouts[0]["name"]
    return engine.answer(run_id, "spec", answer, "t")


# --- a delivered run is added once ---


def test_a_delivered_run_is_added_first_without_a_call(on: On) -> None:
    run_id = on.engine.start("a todo app")
    _correct(on.engine, run_id)
    values = on.engine.state(run_id).values
    entry = on.lib.get(run_id)
    assert entry is not None
    spec = values["spec"]
    assert entry.source == "own" and entry.kind == "new"
    assert entry.app_id == on.engine.record.app_of(run_id)
    assert (entry.title, entry.request) == (spec["title"], "a todo app")
    assert entry.spec == spec["text"][: library.SPEC_CHARS]
    assert entry.said == spec["said"] and entry.implied == spec["implied"]
    assert entry.criteria == [c["says"] for c in values["plan"]["criteria"]]
    assert [c.model_dump() for c in entry.corrections] == [
        {"correction": "bigger buttons", "reason": "hard to tap"}
    ]
    assert entry.rule_id == values["proposed_rule"]["id"]
    layout = wireframe.parse(values["plan"]["wireframe"])
    assert layout is not None and entry.wireframe == wireframe.describe(layout)
    assert entry.files == ["README.md", "index.html"]  # M19: deliver writes the README
    assert entry.commit == values["delivered"]["commit"]
    assert entry.delivered_at
    # written before its one embedding call, which went to the run's sink
    assert on.emb.roles().count("library") == 1
    assert on.emb.present == [True]
    assert on.lib.has_vector(run_id, on.emb.model)
    calls = on.engine.record.usage(run_id)
    assert calls.unknown_calls == 0


def test_a_repeated_after_never_pays_twice(on: On) -> None:
    _app, run_id = deliver_new(on.engine)
    before = on.lib.get(run_id)
    on.engine._after(run_id)
    on.engine._after(run_id)
    assert on.emb.roles().count("library") == 1
    assert on.lib.count() == 1 and on.lib.get(run_id) == before


def test_the_embed_is_skipped_when_a_vector_exists(on: On) -> None:
    _app, run_id = deliver_new(on.engine)
    values = on.engine.state(run_id).values
    entry = on.lib.get(run_id)
    assert entry is not None
    on.emb.calls.clear()
    on.engine.add_to_library(run_id, values)
    assert on.emb.calls == []


def test_a_follow_up_is_added_too(on: On) -> None:
    app_id, first = deliver_new(on.engine)
    run_id = on.engine.start_follow_up(app_id, "add a dark mode", "feature")
    view = auto_approve(on.engine, run_id)
    assert view.summary.status == "delivered"
    entry = on.lib.get(run_id)
    assert entry is not None
    assert (entry.kind, entry.app_id, entry.request) == ("feature", app_id, "add a dark mode")
    assert entry.wireframe is None  # a follow-up has no layouts step
    assert entry.commit == on.engine.record.commit_of(run_id)
    assert on.lib.get(first) is not None
    assert on.lib.count() == 2


def test_file_names_come_from_the_delivered_commit(on: On) -> None:
    _app, run_id = deliver_new(on.engine)
    entry = on.lib.get(run_id)
    assert entry is not None and entry.commit
    ws = Path(on.engine.state(run_id).values["delivered"]["workspace"])
    (ws / "untracked.txt").write_text("later")  # not in the commit
    values = on.engine.state(run_id).values
    again = on.engine.entry_of(run_id, values)
    assert again.files == ["README.md", "index.html"]  # M19: deliver writes the README
    assert runner.clean_name("a\x00b\x1b[31m.html") == "ab[31m.html"


def test_a_file_name_with_a_control_character_is_cleaned(on: On) -> None:
    """Review finding 3: git quotes such a name (`"a\\001b.html"`) unless asked for raw
    names; the entry keeps the name with the control character removed."""
    _app, run_id = deliver_new(on.engine)
    ws = Path(on.engine.state(run_id).values["delivered"]["workspace"])
    (ws / "a\x01b.html").write_text("<p>odd</p>\n")
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
    subprocess.run([*git, "add", "--", "a\x01b.html"], cwd=ws, check=True)
    subprocess.run([*git, "commit", "-q", "-m", "odd name"], cwd=ws, check=True)
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ws, check=True, capture_output=True, text=True
    ).stdout.strip()
    # M19: deliver writes the README
    assert on.engine._files(str(ws), head) == ["README.md", "ab.html", "index.html"]


def test_a_failed_or_capped_embedding_keeps_a_keyword_only_entry(
    on: On,
) -> None:
    on.emb.error = ModelDeadlineError("embed gave no answer")
    _app, run_id = deliver_new(on.engine)
    assert on.lib.get(run_id) is not None
    assert not on.lib.has_vector(run_id, on.emb.model)
    # Review finding 1: that event means "earlier builds were found by keyword only" and
    # belongs to plan; the library's own failure is only logged (by class name).
    events = on.engine.record.events_after(0, run_id)
    assert [e for e in events if e.type == nodes.KEYWORD_ONLY] == []
    assert on.lib.embed_failures(run_id, on.emb.model) == 1
    assert on.lib.keyword_ranking("scripted") == [run_id]
    on.emb.error = CapReachedError("cap:cost")
    _app, second = deliver_new(on.engine, "another app")
    assert on.lib.get(second) is not None and not on.lib.has_vector(second, on.emb.model)
    assert on.engine.view(second).summary.status == "delivered"


# --- not delivered, or off ---


def test_a_run_that_did_not_deliver_is_not_added(on: On) -> None:
    run_id = on.engine.start("a todo app")
    view = on.engine.answer(run_id, "spec", {"decision": "reject"}, "t")
    assert view.summary.status == "stopped"
    assert on.lib.get(run_id) is None and on.lib.count() == 0
    assert on.engine.add_missed() == []
    assert "library" not in on.emb.roles()


def test_precedents_off_adds_nothing_and_calls_nothing(tmp_settings: Settings) -> None:
    emb = Recording()
    h = harness(tmp_settings)  # the tests' default: off
    try:
        assert h.engine.settings.precedents is False
        assert h.engine.library is None and h.engine.ctx.library is None
        _app, run_id = deliver_new(h.engine)
        assert not tmp_settings.library_path.exists()
        assert h.engine.state(run_id).values["plan"]["precedents"] == []
        assert h.engine.ctx.embedder is None
        assert all(c.role not in ("library", "precedents") for c in h.models.calls)
        roles = {r[0] for r in emb.calls}
        assert roles == set()
    finally:
        h.engine.close()


def test_the_setting_is_read_from_the_environment(tmp_path: Path) -> None:
    base = {"FACTORY_DATA_DIR": str(tmp_path / "d")}
    assert Settings.from_env({**base, "FACTORY_PRECEDENTS": "off"}).precedents is False
    assert Settings.from_env({**base, "FACTORY_PRECEDENTS": "on"}).precedents is True
    with pytest.raises(ValueError, match="FACTORY_PRECEDENTS"):
        Settings.from_env({**base, "FACTORY_PRECEDENTS": "maybe"})
    assert Settings.from_env(base).embedding_model == "openai/text-embedding-3-small"
    chosen = Settings.from_env({**base, "FACTORY_EMBEDDING_MODEL": "my/embedder"})
    assert chosen.embedding_model == "my/embedder"


# --- the start sweep ---


def test_the_start_sweep_adds_missed_runs_and_vectors_at_most_20(
    tmp_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert runner.SWEEP_MAX == 20
    monkeypatch.setattr(runner, "SWEEP_MAX", 2)
    off = harness(tmp_settings)  # delivered with precedents off: missed by the library
    ids = [deliver_new(off.engine, f"app {n}")[1] for n in range(3)]
    off.engine.close()

    emb = Recording()
    eng = Engine(_on(tmp_settings), plugs=off.engine.plugs, models=off.models, embedder=emb)
    try:
        join(eng)
        assert eng.library is not None
        assert eng.library.count() == 2  # at most SWEEP_MAX added per start
        assert [eng.library.get(i) is not None for i in ids] == [True, True, False]  # oldest
        assert emb.roles().count("library") == 2  # at most SWEEP_MAX embedded
        assert all(eng.library.has_vector(i, emb.model) for i in ids[:2])
    finally:
        eng.close()

    emb2 = Recording()
    eng = Engine(_on(tmp_settings), plugs=off.engine.plugs, models=off.models, embedder=emb2)
    try:
        join(eng)
        assert eng.library is not None
        assert eng.library.count() == 3
        assert eng.library.has_vector(ids[2], emb2.model)
        assert emb2.roles().count("library") == 1  # the others have their vectors
    finally:
        eng.close()


def test_the_sweep_embeds_demo_entries_in_one_call_without_a_run(
    tmp_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = {
        f"demo-00{n}.json": library.Entry(
            id=f"demo-00{n}", source="demo", title=f"Demo {n}", spec="a spec"
        ).model_dump_json()
        for n in (1, 2)
    }
    monkeypatch.setattr(library, "demo_files", lambda: files)
    emb = Recording()
    eng = Engine(_on(tmp_settings), embedder=emb)
    try:
        join(eng)
        assert eng.library is not None and eng.library.count() == 2
        assert emb.calls == [
            (
                "library",
                tuple(library.entry_text(e) for e in eng.library.without_vector("none")),
            )
        ]
        assert eng.library.without_vector(emb.model) == []
    finally:
        eng.close()
    # seeded once: a second start adds nothing and calls nothing
    emb2 = Recording()
    eng = Engine(_on(tmp_settings), embedder=emb2)
    try:
        join(eng)
        assert eng.library is not None and eng.library.count() == 2
        assert emb2.calls == []
    finally:
        eng.close()


# --- the sweep does not retry forever (review findings 1 and 2) ---


def _restart(settings: Settings, off: Harness, emb: Recording) -> list[str]:
    """One engine start with precedents on and `emb`; returns the library calls' roles."""
    eng = Engine(_on(settings), plugs=off.engine.plugs, models=off.models, embedder=emb)
    try:
        join(eng)
    finally:
        eng.close()
    return [r for r in emb.roles() if r == "library"]


def test_the_sweep_stops_retrying_an_entry_after_three_failed_attempts(
    tmp_settings: Settings,
) -> None:
    off = harness(tmp_settings)
    _app, run_id = deliver_new(off.engine)
    off.engine.close()
    tries = []
    for _ in range(4):
        emb = Recording(error=ModelDeadlineError("embed gave no answer"))
        tries.append(len(_restart(tmp_settings, off, emb)))
    assert tries == [1, 1, 1, 0]
    lib = Library(tmp_settings.library_path)
    try:
        assert lib.get(run_id) is not None
        assert lib.embed_failures(run_id, ScriptedEmbedder().model) == library.EMBED_TRIES
        assert lib.keyword_ranking("scripted") == [run_id]  # still found by keyword
    finally:
        lib.close()


def test_a_run_whose_server_cannot_embed_is_skipped_after_one_try(
    tmp_settings: Settings,
) -> None:
    off = harness(tmp_settings)
    _app, run_id = deliver_new(off.engine)
    off.engine.close()
    # what `LiveEmbedder` raises for a run stored on the `anthropic` kind, before any call
    emb = Recording(error=models.NoEmbeddingsError(models.NO_EMBEDDINGS))
    assert len(_restart(tmp_settings, off, emb)) == 1
    emb = Recording(error=models.NoEmbeddingsError(models.NO_EMBEDDINGS))
    assert _restart(tmp_settings, off, emb) == []
    eng = Engine(_on(tmp_settings), plugs=off.engine.plugs, models=off.models, embedder=emb)
    try:
        events = eng.record.events_after(0, run_id)
        assert [e for e in events if e.type == nodes.KEYWORD_ONLY] == []
    finally:
        eng.close()


@dataclasses.dataclass
class DemoFails(Recording):
    """The scripted embedder, failing every call that embeds a demo entry."""

    def __call__(
        self, texts: Sequence[str], *, server: Any, role: str, sink: Any
    ) -> list[list[float]]:
        self.calls.append((role, tuple(texts)))
        if any(t.startswith("Demo") for t in texts):
            raise ModelDeadlineError("embed gave no answer")
        return self.inner(texts, server=server, role=role, sink=sink)


def test_demo_entries_that_cannot_be_embedded_never_starve_own_entries(
    tmp_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(runner, "SWEEP_MAX", 2)
    off = harness(tmp_settings)
    _app, run_id = deliver_new(off.engine)
    off.engine.close()
    files = {
        f"demo-00{n}.json": library.Entry(
            id=f"demo-00{n}", source="demo", title=f"Demo {n}", spec="a spec"
        ).model_dump_json()
        for n in (1, 2, 3)
    }
    monkeypatch.setattr(library, "demo_files", lambda: files)
    emb = DemoFails()
    _restart(tmp_settings, off, emb)
    demo_calls = [texts for _r, texts in emb.calls if texts[0].startswith("Demo")]
    assert [len(t) for t in demo_calls] == [2]  # the demo limit holds on its own
    lib = Library(tmp_settings.library_path)
    try:
        assert lib.has_vector(run_id, emb.model)  # demo ids sort first, yet own came first
    finally:
        lib.close()
