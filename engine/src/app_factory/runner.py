"""The engine (ADR-002 sections 4, 8, 9): starts, answers and resumes runs on the graph.

`DURABILITY` is read at every `invoke` (through this module), so a switch-off plugin can
change it. Checkpoints are in `<data>/checkpoints.sqlite` (`SqliteSaver`, WAL),
`thread_id = run_id`.

Ownership: every call that runs the graph takes the in-process lock of the run and its
claim in the record (`RunBusyError` when either is taken), and releases both when `invoke`
returns, at an interrupt or the end, so another process can answer next.

After each `invoke` the runner reads the checkpoint and records the outcome: `waiting` and
a `waiting_for_approval` event (deduped by interrupt id), or `stopped` with `run_stopped`,
or `delivered`, each followed by `run_finished`.

A stage that raises `NotApprovedError` (hard rule 1) stops the run with reason
`refused:not-approved`, and the error propagates to the caller. Any other unexpected
error leaves the run `interrupted` (resumable), writes a `run_interrupted` event (the error
class name only) and propagates.
"""

import logging
import os
import secrets
import sqlite3
import threading
import time
import unicodedata
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, cast

import httpx
from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.types import Command, Durability, StateSnapshot
from pydantic import ValidationError

from app_factory import (
    caps,
    config,
    dashboard,
    graph,
    icons,
    ideas,
    mark_done,
    models,
    nodes,
    outside_builder,
    pitch,
    rule_cards,
    rulebook,
    scenarios,
    stage_models,
    step_summary,
    trace,
    trust,
    wireframe,
)
from app_factory import criteria as criteria_mod
from app_factory import library as library_mod
from app_factory import search as search_mod
from app_factory.config import Settings
from app_factory.errors import (
    AdjustLimitError,
    AppNotFoundError,
    CapReachedError,
    FollowUpRefusedError,
    IconRefusedError,
    InvalidAnswerError,
    InvalidRuleError,
    MeterError,
    NotApprovedError,
    RequestNotFoundError,
    RunBusyError,
    RunNotFoundError,
    RunNotResumableError,
    RunNotWaitingError,
    ScriptedModeError,
    SettingsError,
    TooSoonError,
)
from app_factory.icons import LiveIconSource
from app_factory.library import Entry, Library
from app_factory.models import Embedder, LiveEmbedder, LiveModels, ModelProvider, invoke_model
from app_factory.nodes import Ctx
from app_factory.plugs import Plugs, live_plugs
from app_factory.record import (
    SETTINGS_TEST,
    TASTE_CAP_REASON,
    TASTE_STAGES,
    Clock,
    Record,
    SettingsTestSink,
    open_record,
    utc_now,
)
from app_factory.rulebook import Rule, Rulebook
from app_factory.scripted import ScriptedEmbedder
from app_factory.state import ANSWER_MODELS, RunState
from app_factory.types import ModelCallRecord, RunSummary, RunView, StageRow

log = logging.getLogger(__name__)

SETTINGS_TEST_SECONDS = 30.0
"""The connection test's wall-clock deadline (ADR-004 section 5)."""
SETTINGS_TEST_INTERVAL = 10.0
"""At most one connection test per this many seconds (ADR-004 10.5)."""
SETTINGS_TEST_PROMPT = "Reply with OK."

SETTLE_SECONDS = 2.0
"""How long taking a run waits for another thread or process to let go of it."""

DURABILITY: Literal["sync", "async", "exit"] = "sync"
"""Hard rule 5: `sync` saves each finished step before the next starts (Spike A)."""

LIBRARY = "library"
SEARCH = "search"
"""The run id, stage and role a search's embedding call is booked under (M26)."""
"""The stage name (and run id, for the demo entries) of the library's embedding calls."""
SWEEP_MAX = 20
"""At most this many entries added, and this many embedded, by one start sweep."""

AnswerKind = Literal["spec", "result"]
RULE_STATUSES = ("proposed", "approved", "retired")
NOT_APPROVED = "refused:not-approved"


def _error_name(exc: BaseException) -> str:
    """The class name of the openai SDK's error under langchain-openai's subclass
    (`AuthenticationError`, not `OpenAIAuthenticationError`), also under a
    `ModelTransientError`; else the class's own name."""
    return models.provider_error_name(exc)


def new_run_id() -> str:
    return f"r-{datetime.now(UTC):%Y%m%d}-{secrets.token_hex(3)}"


def free_run_id(record: Record) -> str:
    """A new run id that the record does not hold yet. Six hex digits collide about once
    in 150 runs at 470 runs a day in one record (evaluation B's baseline did); an
    evaluation set creates hundreds of runs in one record."""
    while True:
        run_id = new_run_id()
        if record.run(run_id) is None:
            return run_id


def require_publish_approval(record: Record, run_id: str, commit: str) -> None:
    """Hard rule 1: nothing leaves the machine without its own approval, given for the
    delivered `commit`. Called through this module by `Engine.publish`, so a switch-off
    plugin can patch it."""
    if commit not in record.approval_commits(run_id, "publish", "approve"):
        raise NotApprovedError("publish: no publish approval for the delivered commit")


def install_key(device_hash: str, apk_sha256: str) -> str:
    """What an `install` approval is given for: one device (its sha256, never its serial)
    and one APK, stored in the approval's `commit_sha` column (ADR-021 section 1)."""
    return f"{device_hash}:{apk_sha256}"


def record_install_approval(
    record: Record, run_id: str, by: str, device_hash: str, apk_sha256: str
) -> None:
    """Jan pressed Install: an approval of kind `install` for this device and this APK,
    and its `approval_given` event (ADR-021 section 1)."""
    key = install_key(device_hash, apk_sha256)
    record.record_approval(run_id, "install", "approve", by, None, commit=key)
    record.append_event(
        run_id, "approval_given", None, {"kind": "install", "decision": "approve", "by": by}
    )


def require_install_approval(
    record: Record, run_id: str, device_hash: str, apk_sha256: str
) -> None:
    """Hard rule 1: an app leaves the factory's sandbox for a device only with its own
    approval, given for that device and that APK. Called through this module by
    `devices.install`, so a switch-off plugin can patch it."""
    if install_key(device_hash, apk_sha256) not in record.approval_commits(
        run_id, "install", "approve"
    ):
        raise NotApprovedError("install: no install approval for this device and APK")


def validate_answer(kind: str, answer: dict[str, Any]) -> dict[str, Any]:
    """The answer checked against its model; `InvalidAnswerError` names the fields only."""
    model = ANSWER_MODELS[kind]
    try:
        return model.model_validate(answer).model_dump()
    except ValidationError as exc:
        fields: list[str] = []
        for err in exc.errors():
            loc = [str(p) for p in err["loc"]]
            if loc:
                fields.append(".".join(loc))
            else:  # a model validator: its message names the fields
                msg = str(err.get("msg", ""))
                names = msg.split(":", 1)[1] if ":" in msg else ""
                fields += [n.strip() for n in names.split(",") if n.strip()] or ["answer"]
        raise InvalidAnswerError(sorted(set(fields)) or ["answer"]) from None


def proposed_overrides(payload: dict[str, Any]) -> list[str]:
    """The override ids a pending spec payload proposes; none in an old payload."""
    spec = payload.get("spec") or {}
    return [str(o.get("rule_id")) for o in spec.get("overrides") or []]


def check_overrides(payload: dict[str, Any], answer: dict[str, Any]) -> None:
    """ADR-006 section 1.2: on approve, `overrides` is required while some are proposed,
    and holds only proposed ids, each once. Reject ignores it. Checked before the answer
    reaches the graph, so a bad list is a 422, never a crashed run."""
    if answer.get("decision") != "approve":
        return
    proposed = proposed_overrides(payload)
    chosen = answer.get("overrides")
    if chosen is None:
        if proposed:
            raise InvalidAnswerError(["overrides"])
        return
    if len(set(chosen)) != len(chosen) or not set(chosen) <= set(proposed):
        raise InvalidAnswerError(["overrides"])


def proposed_criteria(payload: dict[str, Any]) -> list[str]:
    """The criterion ids a pending spec payload proposes; none in an old payload."""
    spec = payload.get("spec") or {}
    return [str(c.get("id")) for c in spec.get("criteria") or []]


def check_criteria(payload: dict[str, Any], answer: dict[str, Any]) -> None:
    """ADR-009 section 2: on approve, `criteria` is required while some are proposed (an
    old client cannot accept criteria the user never saw), and holds only proposed ids,
    each once. Reject ignores it. A bad list is a 422, never a crashed run."""
    if answer.get("decision") != "approve":
        return
    proposed = proposed_criteria(payload)
    chosen = answer.get("criteria")
    if chosen is None:
        if proposed:
            raise InvalidAnswerError(["criteria"])
        return
    if len(set(chosen)) != len(chosen) or not set(chosen) <= set(proposed):
        raise InvalidAnswerError(["criteria"])


def check_layout(payload: dict[str, Any], answer: dict[str, Any]) -> None:
    """ADR-014 section 3: a `layout` names one of the pending payload's layouts (422
    otherwise); an adjust when `adjusts_left` is 0 is `AdjustLimitError` (409). Checked
    before the answer reaches the graph, so nothing runs."""
    if answer.get("decision") == "adjust" and int(payload.get("adjusts_left") or 0) <= 0:
        raise AdjustLimitError("adjust limit reached")
    name = answer.get("layout")
    if name is None:
        return
    names = {str(x.get("name")) for x in payload.get("layouts") or []}
    if name not in names:
        raise InvalidAnswerError(["layout"])


def check_builder(payload: dict[str, Any], answer: dict[str, Any], settings: Settings) -> None:
    """ADR-017 section 2.3: an outside builder must be offered as available in the pending
    payload's `builders` (computed for the spec's target, ADR-019 section 2.1) and its
    program must be found again now. Each failure is 422 `["builder"]`, checked before the
    answer reaches the graph. The built-in builder (or none named) passes here;
    `check_target` refuses it for a phone app. Reject and adjust carry no builder (the
    `SpecAnswer` validator). Since M16 the spec's text no longer decides the target:
    `edited_text` never changes it."""
    if answer.get("decision") != "approve":
        return
    name = answer.get("builder")
    if name in (None, "native"):
        return
    offered = {str(b.get("name")): b for b in payload.get("builders") or []}
    if offered.get(str(name), {}).get("available") is not True:
        raise InvalidAnswerError(["builder"])
    if outside_builder.find(str(name), settings) is None:
        raise InvalidAnswerError(["builder"])


def payload_target(payload: dict[str, Any]) -> str:
    """The target a pending spec payload was shaped for: its `target`, else (a payload
    from before M16) its spec's (`nodes.spec_target`)."""
    target = payload.get("target")
    if target in criteria_mod.TARGETS:
        return str(target)
    return nodes.spec_target(cast(Any, {"spec": payload.get("spec") or {}}))


def check_target(payload: dict[str, Any], answer: dict[str, Any]) -> None:
    """ADR-019 section 2.2, on approve: `target` is None or the payload's (another is 422
    `["target"]`: the criteria were written for the shaped target, so "start a new idea
    with the other target"); a phone app needs its target available (else 422
    `["target"]`) and an outside builder (else 422 `["builder"]`). An old client sends no
    target and cannot pick an outside builder without the flag, so it cannot approve a
    phone app. Reject and adjust carry no target (the `SpecAnswer` validator)."""
    if answer.get("decision") != "approve":
        return
    shaped = payload_target(payload)
    chosen = answer.get("target") or shaped
    if chosen != shaped:
        raise InvalidAnswerError(["target"], nodes.OTHER_TARGET)
    if chosen != nodes.FLUTTER:
        return
    entry = next((t for t in payload.get("targets") or [] if t.get("name") == chosen), None)
    if not isinstance(entry, dict) or entry.get("available") is not True:
        raise InvalidAnswerError(["target"])
    if answer.get("builder") not in outside_builder.OUTSIDE:
        raise InvalidAnswerError(["builder"])


class LibrarySink:
    """A `types.CallSink` for embedding the demo entries, which belong to no run: one
    `model_calls` row with `run_id` and `stage` "library" and no event. No run budget; the
    start sweep embeds at most `SWEEP_MAX` entries per start. Search (M26) books its one
    call per query the same way under `SEARCH`."""

    def __init__(self, record: Record, name: str = "library") -> None:
        self.record = record
        self.name = name

    def budget(self) -> str | None:
        return None

    def book(self, call: ModelCallRecord) -> None:
        self.record._book(self.name, self.name, 0, 0, call, write_event=False)


def clean_name(name: str) -> str:
    """A file name for the library: control and format characters removed."""
    return "".join(ch for ch in name if unicodedata.category(ch)[0] != "C")


def _pending(snapshot: StateSnapshot) -> tuple[str, dict[str, Any]] | None:
    """The one pending interrupt: its id and payload."""
    for task in snapshot.tasks:
        for intr in task.interrupts:
            return intr.id, cast(dict[str, Any], intr.value)
    return None


RECOVERABLE = ("running", "interrupted")
"""The statuses of a run with no checkpoint that `recover_idea_run` starts (M60 review F7:
re-read under the lock, so a run deleted after it was listed stays deleted)."""

REPAYS_ON_RESTART = frozenset({"build"})
"""M60 review F4: the stages a restart may run again after a finished model call of the
stopped attempt: the builder's finished calls left their work in the workspace (a
follow-up's is in a stash, and then it is not restarted). Any other stage's finished call
would be paid again for nothing (hard rule 5), so such a run is not restarted."""


GUARD_STOP_REFUSAL = "stopped by the loop guard; start a new fix instead"
"""M60 (Jan, via the planner): a run the hard-rule-11 guard stopped is not restarted; it can
be deleted."""


def _guard_stop(reason: str) -> bool:
    """A stop reason of the hard-rule-11 guard (`guard.reason`: `loop: …`, `stall: …`, and
    `nodes.TESTS_CHANGED_TWICE`, also a `GuardStopError`)."""
    return reason.startswith(("loop:", "stall:")) or reason == nodes.TESTS_CHANGED_TWICE


class Engine:
    """Implements `types.EngineApi`."""

    def __init__(
        self,
        settings: Settings,
        *,
        plugs: Plugs | None = None,
        models: ModelProvider | None = None,
        http_transport: httpx.BaseTransport | None = None,
        ideas_source: ideas.IdeasSource | None = None,
        ideas_clock: ideas.Clock = utc_now,
        embedder: Embedder | None = None,
        icons: icons.IconSource | None = None,
        clock: Clock = utc_now,
        wait: Callable[[float], bool] | None = None,
        ideas_writer: mark_done.IdeasWriter | None = None,
    ) -> None:
        """In live mode (ADR-004) the models are `LiveModels` (each run on the server it
        stored when it started) and the plugs `plugs.live_plugs()` (ADR-005 section 4);
        in scripted mode both come from the scenario. `http_transport` is for tests (a
        mock transport). Ideas from the phone (ADR-007): `ideas_source` replaces the one
        the settings name (tests), `ideas_clock` dates pulls and the ideas daily cap.
        `clock` dates the record and sets the local day for the taste cap (ADR-024).

        The library (ADR-015), only with `FACTORY_PRECEDENTS` on: `<data>/library.sqlite`,
        seeded with the demo entries once; `embedder` replaces the default one (live:
        `LiveEmbedder` on each run's server; scripted: the blake2b `ScriptedEmbedder`).

        App icons (ADR-021 section 4): `icons` is where they come from; in live mode by
        default the `LiveIconSource` on each run's server, in scripted mode none (the icon
        stage is skipped).

        `wait` is the pause before a stage's retry after a busy or failing server (M24 B1):
        it takes the seconds and returns False when cut short; by default the engine waits
        on an event that `close` sets. Tests pass a fake clock's.

        `ideas_writer` (ADR-033): what marks a delivered idea done in the ideas repo, after
        its own approval; by default the GitHub writer for `FACTORY_IDEAS_REPO`, none
        without one. Tests pass a fake."""
        config.check_layout(settings)
        self.settings = settings
        self.clock = clock
        self.ideas_writer = (
            ideas_writer
            if ideas_writer is not None
            else mark_done.writer_from_settings(settings, transport=http_transport)
        )
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        settings.workspaces_dir.mkdir(parents=True, exist_ok=True)
        self.record = open_record(
            settings.record_path, clock=clock, taste_daily_cap=settings.taste_daily_cap
        )
        self.rulebook = Rulebook.open(settings.rulebook_dir, self.record)
        self._live = LiveModels(
            settings.env_file, transport=http_transport, model_local=settings.model_local
        )
        if settings.mode == "live":
            models = models or self._live
            plugs = plugs or live_plugs()
        if plugs is None or models is None:
            scenario = scenarios.load(settings.scenario, settings.data_dir)
            plugs = plugs or scenario.plugs
            models = models or scenario.models
        self.plugs = plugs
        self.models = models
        self.library: Library | None = None
        self.embedder: Embedder | None = None
        if settings.precedents:
            self.library = Library(settings.library_path)
            self.library.seed_demo()
            if embedder is None:
                if settings.mode == "live":
                    embedder = LiveEmbedder(
                        settings.env_file,
                        settings.embedding_model,
                        transport=http_transport,
                        model_set=settings.embedding_model_set,
                        model_local=settings.model_local,
                    )
                else:
                    embedder = ScriptedEmbedder()
            self.embedder = embedder
        if icons is None and settings.mode == "live":
            icons = LiveIconSource(
                settings.env_file, transport=http_transport, model_local=settings.model_local
            )
        self.icons = icons
        conn = sqlite3.connect(settings.checkpoints_path, check_same_thread=False, timeout=10)
        self._saver = SqliteSaver(conn)
        self._saver.setup()
        self.ctx = Ctx(
            settings=settings,
            record=self.record,
            plugs=plugs,
            models=models,
            rulebook=self.rulebook,
            library=self.library,
            embedder=self.embedder,
            icons=self.icons,
            wait=wait,
        )
        self.graph = graph.build_graph(self.ctx, checkpointer=self._saver)
        self._test_lock = threading.Lock()
        self._last_test: float | None = None
        self._locks: dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()
        self.threads: list[threading.Thread] = []
        self._spec_texts: dict[str, tuple[str, str]] = {}
        """Search (M26): run id -> (its record row's `updated_at`, its spec's text)."""
        self._app_index: tuple[Any, list[str], list[search_mod.Doc]] | None = None
        """Search (M26): (the record's `search_marker`, app ids in `apps()`'s order, their
        tokenized texts), rebuilt when the marker moves."""
        self._app_index_lock = threading.Lock()
        self._rule_embed_lock = threading.Lock()
        """Search (M26): one query at a time embeds uncached rule texts, so overlapping
        queries never pay for the same rule twice."""
        self._rechecked: dict[str, tuple[str, dict[str, Any]]] = {}
        """Review F3: per run, the spec approval interrupt's id and its options asked again
        by `recheck`; laid over the saved payload by `view` and answer validation while
        that interrupt is pending. Kept in memory: after a restart the saved payload
        shows until the next recheck."""
        if ideas_source is None:
            ideas_source = ideas.source_from_settings(settings)
        self.ideas = ideas.IdeasService(
            self.record,
            settings.ideas,
            ideas_source,
            self,
            clock=ideas_clock,
            stage_models_path=settings.stage_models_path,
        )
        self._backfill()
        if self.library is not None:
            self.add_missed()
            self._background_sweep()
        self.recover_follow_ups()
        try:  # M23 review fix 7: a pitch left `drawing` by a dead process
            pitch.recover(self)
        except Exception as exc:  # the class name only; the engine starts anyway
            log.warning("pitch recovery failed: %s", type(exc).__name__)

    def recover_follow_ups(self) -> list[str]:
        """Start every follow-up that has no checkpoint and no live owner (its process died
        between the row and the first step), in the background; at engine start, whatever
        the ideas source, so a typed follow-up never blocks its app for good (ADR-013
        section 2). Returns their ids. Best-effort: a failure is logged by class name."""
        out: list[str] = []
        for run_id in self.record.open_follow_ups():
            try:
                if self.recover_idea_run(run_id):
                    out.append(run_id)
            except Exception as exc:
                log.warning("recovery of a follow-up failed: %s", type(exc).__name__)
        return out

    def _backfill(self) -> None:
        """Best-effort, for delivered runs from before schema 7 (ADR-013 section 1): the
        delivered commit from each one's checkpoint, and for a `new` run its app's title
        from the spec. A run whose checkpoint cannot be read keeps no commit (its app then
        refuses follow-ups); a filled run is not looked at again."""
        for run_id in self.record.uncommitted_delivered_runs():
            try:
                values = cast(dict[str, Any], self.state(run_id).values or {})
                title = (values.get("spec") or {}).get("title")
                if title and self.record.kind(run_id) == "new":
                    self.record.set_app_title(run_id, str(title))
                commit = (values.get("delivered") or {}).get("commit")
                if commit:
                    self.record.set_commit(run_id, str(commit))
            except Exception as exc:  # best-effort: the class name only
                log.warning("backfill of a run failed: %s", type(exc).__name__)

    def close(self, timeout: float | None = 30.0) -> None:
        """Wait for the background threads (`timeout` seconds in all; None: no limit), then
        close the record and the checkpoints. A thread still alive after the wait would
        write into a closed database, so then nothing is closed: a warning is logged and
        the connections stay open (call `close` again later)."""
        self.ctx.stopping.set()  # a wait before a retry ends now (M24 B1)
        deadline = None if timeout is None else time.monotonic() + timeout
        for t in self.threads:
            t.join(None if deadline is None else max(0.0, deadline - time.monotonic()))
        alive = [t.name for t in self.threads if t.is_alive()]
        if alive:
            log.warning("engine not closed: %d run thread(s) still running", len(alive))
            return
        self._saver.conn.close()
        if self.library is not None:
            self.library.close()
        self.record.close()

    # --- ownership ---

    def _lock(self, run_id: str) -> threading.Lock:
        with self._locks_guard:
            return self._locks.setdefault(run_id, threading.Lock())

    def _acquire(self, run_id: str) -> None:
        if self.record.run(run_id) is None:
            raise RunNotFoundError(f"run {run_id}")
        # A run that has just reached a question is still held for a moment while its
        # status is written and its claim released; wait that long before saying busy.
        lock = self._lock(run_id)
        if not lock.acquire(timeout=SETTLE_SECONDS):
            raise RunBusyError(f"run {run_id} is busy")
        try:
            deadline = time.monotonic() + SETTLE_SECONDS
            while not self.record.claim(run_id):
                if time.monotonic() >= deadline:
                    raise RunBusyError(f"run {run_id} is owned by another process")
                time.sleep(0.02)
        except BaseException:
            lock.release()
            raise

    def _release(self, run_id: str) -> None:
        try:
            self.record.release(run_id)
        finally:
            self._lock(run_id).release()

    def _background(self, run_id: str, fn: Callable[[], object]) -> None:
        """Run `fn` in a thread that releases the run when done (the caller holds it)."""

        def work() -> None:
            try:
                fn()
            except Exception:  # recorded in the run's status; nobody waits for the thread
                pass
            finally:
                self._release(run_id)

        t = threading.Thread(target=work, name=f"run {run_id}", daemon=True)
        self.threads.append(t)
        t.start()

    # --- the graph ---

    def _config(self, run_id: str, **extra: Any) -> RunnableConfig:
        configurable: dict[str, Any] = {"thread_id": run_id, **extra}
        limit = self.record.caps(run_id).max_steps * 2 + 20
        return {"configurable": configurable, "recursion_limit": limit}

    def state(self, run_id: str) -> StateSnapshot:
        return self.graph.get_state({"configurable": {"thread_id": run_id}})

    def _invoke(self, run_id: str, inp: Any, **extra: Any) -> None:
        self.record.set_status(run_id, "running")
        try:
            self.graph.invoke(
                inp, self._config(run_id, **extra), durability=cast(Durability, DURABILITY)
            )
        except NotApprovedError:
            self._stopped(run_id, NOT_APPROVED)
            raise
        except BaseException as exc:
            self.record.set_status(run_id, "interrupted")
            self.record.append_event(run_id, "run_interrupted", None, {"error": type(exc).__name__})
            raise
        self._after(run_id)

    def _taste_cap_stop(self, run_id: str) -> StageRow:
        return next(
            row
            for row in reversed(self.record.stages(run_id))
            if row.stage in TASTE_STAGES and row.outcome == "capped"
        )

    def _occurrence(self, run_id: str) -> str:
        """M60 review F2: the dedupe key's stem for the run's stop or delivery: the run id,
        and after a resume the number of resumes, so a run restarted after a stop records
        its next stop (with its stash) or its delivery as events of their own."""
        n = len(self.record.events_of(run_id, "run_resumed"))
        return run_id if n == 0 else f"{run_id}:r{n}"

    def _stopped(self, run_id: str, reason: str) -> None:
        key = self._occurrence(run_id)
        stash = None
        if reason == TASTE_CAP_REASON:
            # Keep the built files for resume. Deduplicate this stop by stage attempt
            # so it can be followed by a later stop or delivery.
            row = self._taste_cap_stop(run_id)
            key = f"{run_id}:{row.stage}:{row.round}:{row.attempt}:taste-cap"
        else:
            stash = self._stash(run_id, reason)
        self.record.set_status(run_id, "stopped", reason)
        data: dict[str, object] = {"reason": reason}
        if stash is not None:
            data["stash"] = stash
        self.record.append_event(run_id, "run_stopped", None, data, dedupe_key=f"{key}:stopped")
        self.record.append_event(
            run_id,
            "run_finished",
            None,
            {"outcome": "stopped"},
            dedupe_key=f"{key}:finished",
        )

    def _stash(self, run_id: str, reason: str) -> str | None:
        """A stopped follow-up leaves its app's folder at the head (ADR-013 section 2): when
        its build ran and the tree has changes, `git stash push -u` with a message naming
        the run. Returns that message, or None (a new idea's run, a stop before build, a
        clean tree, or a run stopped because the folder had changed outside the factory:
        then nothing in it is touched)."""
        if reason == nodes.WORKSPACE_CHANGED or not self.record.build_ran(run_id):
            return None
        first = self.record.first_input(run_id)
        if not first or not first.get("workspace"):
            return None
        ws = nodes.workspace_of({"run_id": run_id, "workspace": first["workspace"]}, self.ctx)
        if not (ws / ".git").exists():
            return None
        status = nodes.git(ws, "status", "--porcelain")
        if status.returncode != 0 or not status.stdout.strip():
            return None
        name = f"App Factory run {run_id} stopped"
        if nodes.git(ws, "stash", "push", "-u", "-m", name).returncode != 0:
            log.warning("stash of a stopped follow-up failed")
            return None
        return name

    def _after(self, run_id: str) -> None:
        snap = self.state(run_id)
        pending = _pending(snap)
        if pending is not None:
            iid, payload = pending
            kind = str(payload.get("kind"))
            if kind == "spec":  # only a `new` run's spec names its app (record checks)
                title = (payload.get("spec") or {}).get("title")
                if title:
                    self.record.set_app_title(run_id, str(title))
            self.record.set_status(run_id, "waiting")
            self.record.append_event(
                run_id,
                "waiting_for_approval",
                "approve_spec" if kind == "spec" else "approve_result",
                {"kind": kind},
                dedupe_key=f"{run_id}:{kind}:wait:{iid}",
            )
            return
        if snap.next:
            return  # not finished and not waiting: left as is (resumable)
        values = cast(dict[str, Any], snap.values)
        reason = values.get("stop_reason")
        if reason:
            self._stopped(run_id, str(reason))
        else:
            commit = (values.get("delivered") or {}).get("commit")
            if commit:
                self.record.set_commit(run_id, str(commit))
            self.record.set_status(run_id, "delivered")
            self.record.append_event(
                run_id,
                "run_finished",
                None,
                {"outcome": "delivered"},
                dedupe_key=f"{self._occurrence(run_id)}:finished",
            )
            mark_done.ask(self, run_id)  # ADR-033: its own question, after delivery
            self.add_to_library(run_id, values)

    # --- the library (ADR-015 section 4) ---

    def entry_of(self, run_id: str, values: dict[str, Any]) -> Entry:
        """The library entry of a delivered run, from its state and the record: no model
        call. File names from `git ls-tree` of the delivered commit."""
        spec = values.get("spec") or {}
        plan = values.get("plan") or {}
        decision = values.get("result_decision") or {}
        corrections = []
        if decision.get("decision") == "correct":
            corrections = [
                {
                    "correction": str(decision.get("correction") or ""),
                    "reason": str(decision.get("reason") or ""),
                }
            ]
        layout = wireframe.parse(plan.get("wireframe"))
        delivered = values.get("delivered") or {}
        commit = delivered.get("commit")
        rule_id = (values.get("proposed_rule") or {}).get("id")
        return Entry.model_validate(
            {
                "id": run_id,
                "app_id": self.record.app_of(run_id),
                "kind": self.record.kind(run_id),
                "source": "own",
                "title": str(spec.get("title", "")),
                "request": str(values.get("idea", "")),
                "spec": str(spec.get("text", ""))[: library_mod.SPEC_CHARS],
                "said": [str(x) for x in spec.get("said") or []],
                "implied": [str(x) for x in spec.get("implied") or []],
                "criteria": [str(c.get("says", "")) for c in plan.get("criteria") or []],
                "corrections": corrections,
                "rule_id": str(rule_id) if rule_id else None,
                "wireframe": wireframe.describe(layout) if layout is not None else None,
                "files": self._files(delivered.get("workspace"), commit),
                "commit": str(commit) if commit else None,
                "delivered_at": utc_now().isoformat(),
            }
        )

    def _files(self, workspace: Any, commit: Any) -> list[str]:
        """The delivered commit's file names (`git ls-tree -r -z --name-only`, `GIT_SAFE`),
        control characters stripped, at most `library.FILES_MAX`; [] when unreadable.
        `-z` gives the raw names: without it git quotes a name holding a control character
        (`"a\\001b.html"`)."""
        if not workspace or not commit:
            return []
        try:
            ws = nodes.workspace_of({"run_id": "", "workspace": str(workspace)}, self.ctx)
            out = nodes.git(ws, "ls-tree", "-r", "-z", "--name-only", str(commit))
        except Exception as exc:  # best-effort: the entry keeps no file names
            log.warning("file names for the library failed: %s", type(exc).__name__)
            return []
        if out.returncode != 0:
            return []
        names = [clean_name(n) for n in out.stdout.split("\0")]
        return [n for n in names if n][: library_mod.FILES_MAX]

    def add_to_library(self, run_id: str, values: dict[str, Any]) -> None:
        """A delivered run's entry: written first, with no model call (idempotent by id),
        then embedded with the run's sink, server and budget unless it has a vector for the
        current model (a repeated call never pays twice, hard rule 5). An embedding that
        fails or meets the cap leaves a keyword-only entry. Best-effort: the run is
        delivered whatever happens here; a failure is logged by class name."""
        if self.library is None or not self.settings.precedents:
            return
        if not (values.get("delivered") or {}).get("commit"):
            return
        try:
            entry = self.library.get(run_id)
            if entry is None:
                entry = self.entry_of(run_id, values)
                self.library.add(entry)
            self._embed_own(entry)
        except Exception as exc:
            log.warning("adding a run to the library failed: %s", type(exc).__name__)

    def _embed_own(self, entry: Entry) -> None:
        """Embed an own entry with its run's sink, server and budget. Not through
        `nodes.embed_or_none`: its `precedents_keyword_only` event means plan found earlier
        builds by keyword only, so a failure here is only logged by class name. Each
        failure is counted; after `library.EMBED_TRIES` the entry is no longer tried, and a
        run whose stored server has no embeddings route (`NoEmbeddingsError`, no call made)
        is given up at once."""
        assert self.library is not None and self.embedder is not None
        model = self.embedder.model
        if self.library.has_vector(entry.id, model):
            return
        if self.library.embed_failures(entry.id, model) >= library_mod.EMBED_TRIES:
            return
        sink = self.record.sink(entry.id, LIBRARY, 0, 0)
        try:
            vectors = self.embedder(
                [library_mod.entry_text(entry)],
                server=self.record.model_server(entry.id),
                role=LIBRARY,
                sink=sink,
            )
        except models.NoEmbeddingsError:
            self.library.give_up(entry.id, model)
            log.warning("a library entry stays keyword-only: NoEmbeddingsError")
            return
        except Exception as exc:
            self.library.embed_failed(entry.id, model)
            if isinstance(exc, CapReachedError) or models.keyword_only_reason(exc) is not None:
                # over its cap, or the call failed: the entry stays keyword-only
                log.warning("a library entry stays keyword-only: %s", type(exc).__name__)
                return
            raise
        self.library.set_vector(entry.id, model, vectors[0])

    def add_missed(self) -> list[str]:
        """Start sweep, part 1 (no model call): delivered runs missing from the library (a
        crash between the deliver checkpoint and `_after`), at most `SWEEP_MAX`, oldest
        first. Returns their ids."""
        if self.library is None:
            return []
        added: list[str] = []
        for summary in reversed(self.record.runs()):
            if len(added) >= SWEEP_MAX:
                break
            if summary.status != "delivered" or self.library.get(summary.run_id) is not None:
                continue
            try:
                values = cast(dict[str, Any], self.state(summary.run_id).values or {})
                if not (values.get("delivered") or {}).get("commit"):
                    continue
                self.library.add(self.entry_of(summary.run_id, values))
                added.append(summary.run_id)
            except Exception as exc:  # best-effort: the class name only
                log.warning("the library sweep could not add a run: %s", type(exc).__name__)
        return added

    def embed_missing(self) -> int:
        """Start sweep, part 2: embed entries with no vector for the current model. Own
        entries first, at most `SWEEP_MAX`, each with its run's sink and server; then the
        demo entries, at most `SWEEP_MAX` on their own limit (so demo entries that cannot be
        embedded never starve own ones), together in one call on the current server,
        booked with `LibrarySink`. An entry with `library.EMBED_TRIES` failed attempts is
        left out. Returns how many got a vector. Best-effort: a failure is logged by class
        name."""
        if self.library is None or self.embedder is None:
            return 0
        done = 0
        model, tries = self.embedder.model, library_mod.EMBED_TRIES
        own_missing = self.library.without_vector(
            model, SWEEP_MAX, source="own", max_failures=tries
        )
        own = [e for e in own_missing if self.record.run(e.id) is not None]
        orphans = [e for e in own_missing if self.record.run(e.id) is None]
        demo_missing = self.library.without_vector(
            model, SWEEP_MAX, source="demo", max_failures=tries
        )
        demo = (orphans + demo_missing)[:SWEEP_MAX]
        for entry in own:
            try:
                self._embed_own(entry)
                done += int(self.library.has_vector(entry.id, self.embedder.model))
            except Exception as exc:
                log.warning("the library sweep could not embed: %s", type(exc).__name__)
        if demo:
            try:
                done += self._embed_demo(demo)
            except Exception as exc:
                log.warning("the library sweep could not embed: %s", type(exc).__name__)
        return done

    def _embed_demo(self, entries: list[Entry]) -> int:
        assert self.library is not None and self.embedder is not None
        server = None
        if self.settings.mode == "live":
            server = config.current_model_server(self.settings)[0].to_dict()
        try:
            vectors = self.embedder(
                [library_mod.entry_text(e) for e in entries],
                server=server,
                role=LIBRARY,
                sink=LibrarySink(self.record),
            )
        except models.NoEmbeddingsError:
            # the current server has no embeddings route and no call was made: not counted,
            # since the current server may change
            log.warning("the library's entries stay keyword-only: NoEmbeddingsError")
            return 0
        except Exception as exc:
            for entry in entries:
                self.library.embed_failed(entry.id, self.embedder.model)
            if models.keyword_only_reason(exc) is None:
                raise
            log.warning("the library's entries stay keyword-only: %s", type(exc).__name__)
            return 0
        for entry, vector in zip(entries, vectors, strict=True):
            self.library.set_vector(entry.id, self.embedder.model, vector)
        return len(entries)

    def _background_sweep(self) -> None:
        t = threading.Thread(target=self.embed_missing, name="library sweep", daemon=True)
        self.threads.append(t)
        t.start()

    # --- start ---

    def _tiers(self) -> dict[str, str] | None:
        """The stage tiers a run started now stores (ADR-018 section 3.3): None when every
        stage is `balanced`; `SettingsError` for a bad file (the start is refused)."""
        return stage_models.stored(stage_models.read(self.settings))

    def _create(self, idea: str, source: str) -> str:
        tiers = self._tiers()
        server = None
        if self.settings.mode == "live":
            server = config.current_model_server(self.settings)[0].to_dict()
        run_id = free_run_id(self.record)
        app_id = self.record.create_run(
            run_id, idea, self.settings.caps, model_server=server, stage_tiers=tiers
        )
        self.record.append_event(run_id, "run_started", None, {"source": source})
        self.record.app_changed(app_id)
        return run_id

    def _first_input(self, run_id: str, idea: str, source: str) -> dict[str, Any]:
        """The graph's first input. A follow-up's frozen part (workspace, app head, app
        spec, carried criteria, kind) is read from the record, where it was stored when the
        run was created, so a recovery never recomputes it (hard rule 5)."""
        return {
            "run_id": run_id,
            "idea": idea,
            "idea_source": source,
            "fix_round": 0,
            "builds": [],
            "checks": [],
            "reviews": [],
            **(self.record.first_input(run_id) or {}),
        }

    def start(self, idea: str, *, source: str = "typed", criteria: list[Any] | None = None) -> str:
        """Create a run and run it until an interrupt or the end. Returns its id.

        `criteria`: fixed for this run (evaluation C, CLI `--criteria-file`; ADR-009
        section 2), validated before the run is created (ValueError naming the field) with
        the rules of the idea's target (ADR-019 section 3), and they replace shape's
        proposals."""
        fixed = (
            criteria_mod.validate_fixed(criteria, target=nodes.target_of(idea))
            if criteria is not None
            else None
        )
        run_id = self._create(idea, source)
        self._acquire(run_id)
        try:
            first = self._first_input(run_id, idea, source)
            if fixed is not None:
                first["fixed_criteria"] = fixed
            self._invoke(run_id, first)
        finally:
            self._release(run_id)
        return run_id

    def start_background(self, idea: str, *, source: str = "typed") -> str:
        run_id = self._create(idea, source)
        self._launch(run_id, idea, source, background=True)
        return run_id

    def _launch(self, run_id: str, idea: str, source: str, *, background: bool) -> None:
        """Hold the run and invoke the graph with its first input, in a background thread
        or here."""
        self._acquire(run_id)
        first = self._first_input(run_id, idea, source)
        if background:
            self._background(run_id, lambda: self._invoke(run_id, first))
            return
        try:
            self._invoke(run_id, first)
        finally:
            self._release(run_id)

    # --- ideas from the phone (ADR-007 section 3; `ideas.EngineHooks`) ---

    def start_idea_run(
        self,
        source: str,
        idea_id: str,
        path: str,
        *,
        by: str,
        at: datetime,
        background: bool,
        daily_cap: tuple[int, datetime] | None = None,
    ) -> str | None:
        """The run row (claimed by this thread) and the idea's run id in one transaction,
        then the start path every run takes. None when the idea is not startable;
        `DailyCapReachedError` when `daily_cap` is reached (`Record.create_idea_run`)."""
        tiers = self._tiers()
        server = None
        if self.settings.mode == "live":
            server = config.current_model_server(self.settings)[0].to_dict()
        run_id = free_run_id(self.record)
        created = self.record.create_idea_run(
            run_id,
            source,
            idea_id,
            path,
            self.settings.caps,
            at=at,
            by=by,
            model_server=server,
            daily_cap=daily_cap,
            stage_tiers=tiers,
        )
        if not created:
            return None
        try:
            self._phone_started(run_id)
            self._launch(run_id, self.record.idea(run_id), "phone", background=background)
        except BaseException:
            # the row's claim was taken by `create_idea_run`: give it up, so a later poll
            # can recover the run (it has no checkpoint)
            self.record.release(run_id)
            raise
        return run_id

    def _phone_started(self, run_id: str) -> None:
        self.record.append_event(
            run_id, "run_started", None, {"source": "phone"}, dedupe_key=f"{run_id}:started"
        )

    # --- apps and follow-up runs (ADR-013) ---

    def _source_kind(self, run_id: str) -> str:
        summary = self.record.run(run_id)
        return str((summary.source if summary else {}).get("kind") or "typed")

    def _follow_up_started(self, run_id: str) -> None:
        self.record.append_event(
            run_id,
            "run_started",
            None,
            {"source": self._source_kind(run_id), "kind": self.record.kind(run_id)},
            dedupe_key=f"{run_id}:started",
        )

    def _follow_up_input(self, basis: dict[str, Any], kind: str) -> dict[str, Any]:
        """The frozen part of a follow-up's first input, from the app's latest delivered
        run: its folder, its head, its spec's title and text, and its criteria that passed
        their final checks (ADR-013 section 2)."""
        values = cast(dict[str, Any], self.state(str(basis["run_id"])).values or {})
        spec = values.get("spec") or {}
        ws = (self.settings.workspaces_dir / str(basis["workspace"])).resolve()
        return {
            "workspace": str(ws),
            # M23 P5: the engine's own recorded pitch commits on the head are its head
            "app_head": pitch.follow_up_head(
                ws,
                str(basis["head"]),
                pitch.pitch_commits(self.record, str(self.record.app_of(str(basis["run_id"])))),
            ),
            "app_spec": {"title": str(spec.get("title", "")), "text": str(spec.get("text", ""))},
            # M19 (ADR-022 section 1): the README's paragraph is the app's `new` run's spec
            "new_spec_text": nodes.new_spec_text(cast(RunState, values)),
            "carried": nodes.carried_from(values),
            "kind": kind,
        }

    def start_follow_up(
        self,
        app_id: str,
        request: str,
        kind: str,
        *,
        source: dict[str, Any] | None = None,
        background: bool = False,
    ) -> str:
        """A follow-up run on a delivered app (ADR-013 section 2), checked and created in one
        record transaction (`Record.create_follow_up`: `AppNotFoundError`, or
        `FollowUpRefusedError` with its reason and nothing created), then started like
        any run: here until an interrupt or the end, or in a background thread. `source`:
        the run's `runs.source` (None: typed on the desktop)."""
        return self._follow_up(app_id, request, kind, source=source, background=background)

    def _follow_up(
        self,
        app_id: str,
        request: str,
        kind: str,
        *,
        source: dict[str, Any] | None,
        background: bool,
        request_id: int | None = None,
        by: str = "person",
        at: datetime | None = None,
        daily_cap: tuple[int, datetime] | None = None,
    ) -> str:
        """`start_follow_up`, optionally starting a waiting request (`request_id`, marked
        started in the same transaction; `Record.create_follow_up`)."""
        tiers = self._tiers()
        basis = self.record.follow_up_basis(app_id)
        first: dict[str, Any] | None = None
        if basis["run_id"] is not None and basis["head"]:
            first = self._follow_up_input(basis, kind)
        server = None
        if self.settings.mode == "live":
            server = config.current_model_server(self.settings)[0].to_dict()
        run_id = free_run_id(self.record)
        self.record.create_follow_up(
            run_id,
            app_id,
            request,
            kind,
            self.settings.caps,
            basis_run=basis["run_id"],
            first_input=first,
            model_server=server,
            source=source,
            request_id=request_id,
            by=by,
            at=at,
            daily_cap=daily_cap,
            stage_tiers=tiers,
        )
        try:
            self._follow_up_started(run_id)
            self._launch(run_id, request, self._source_kind(run_id), background=background)
        except BaseException:
            self.record.release(run_id)  # so a recovery can take it (it has no checkpoint)
            raise
        return run_id

    def start_request(
        self,
        app_id: str,
        request_id: int,
        *,
        by: str = "person",
        background: bool = True,
        at: datetime | None = None,
        daily_cap: tuple[int, datetime] | None = None,
    ) -> str:
        """Start a waiting request from the phone as a follow-up of its app (ADR-013
        section 4): request = its text, kind = its kind, `runs.source` the phone's.
        `AppNotFoundError`, `RequestNotFoundError` (not a request of this app),
        `FollowUpRefusedError` (`"request already started"` or a section 2 reason) and
        `DailyCapReachedError` leave everything as it was."""
        queued = self.record.request(request_id)
        if queued is None or queued["app_id"] != app_id:
            if self.record.app(app_id) is None:
                raise AppNotFoundError(app_id)
            raise RequestNotFoundError(request_id)
        source = {"kind": "phone", "idea_id": queued["idea_id"], "title": queued["title"]}
        return self._follow_up(
            app_id,
            str(queued["text"]),
            str(queued["kind"]),
            source=source,
            background=background,
            request_id=request_id,
            by=by,
            at=at,
            daily_cap=daily_cap,
        )

    def start_request_run(
        self, request_id: int, *, at: datetime, daily_cap: tuple[int, datetime] | None = None
    ) -> str | None:
        """`ideas.EngineHooks`: auto-start a waiting request in the background, `started_by`
        `auto`. None when it is refused (its app busy or not delivered, the request started
        already); `DailyCapReachedError` propagates."""
        queued = self.record.request(request_id)
        if queued is None or queued["app_id"] is None:
            return None
        try:
            return self.start_request(
                str(queued["app_id"]),
                request_id,
                by="auto",
                background=True,
                at=at,
                daily_cap=daily_cap,
            )
        except FollowUpRefusedError:
            return None

    def apps(self) -> list[dict[str, Any]]:
        """`GET /apps`: each app with its count of waiting requests, its own outstanding
        items (M23, ADR-026) and `icon_run`, its newest run with a drawn icon."""
        waiting = self.record.waiting_counts()
        items = dashboard.app_items(self)
        out: list[dict[str, Any]] = []
        for a in self.record.apps():
            app_id = str(a["app_id"])
            run_ids = [r.run_id for r in self.record.app_runs(app_id)]
            out.append(
                {
                    **a,
                    "waiting": waiting.get(app_id, 0),
                    "outstanding": items.get(app_id, []),
                    "icon_run": dashboard.icon_run(self.settings.artifacts_dir, run_ids),
                }
            )
        return out

    def app(self, app_id: str) -> dict[str, Any]:
        found = self.record.app(app_id)
        if found is None:
            raise AppNotFoundError(app_id)
        runs = self.record.app_runs(app_id)  # newest first by `created_at`
        run_ids = [r.run_id for r in runs]
        # A follow-up can leave its icon artifact behind when stopped. The delivered
        # run is the one whose icon files are still in the app.
        delivered_run = found["delivered_run"]
        icon_runs = [delivered_run] if delivered_run is not None else run_ids
        return {
            "app_id": found["app_id"],
            "title": found["title"],
            "state": found["state"],
            "head": found["head"],
            "delivered_run": found["delivered_run"],
            "target": found["target"],
            "runs": [
                {**r.model_dump(mode="json"), "precedents": self._used(r.run_id)} for r in runs
            ],
            "waiting": self.record.requests_of(app_id),
            # M23 (ADR-026)
            "outstanding": dashboard.items_of_app(self, app_id, str(found["title"])),
            "icon_run": dashboard.icon_run(self.settings.artifacts_dir, icon_runs),
            "overview": dashboard.overview(self, run_ids),
            "pitch": pitch.pitch_status(self, app_id),
            "run": dashboard.run_entry(self.settings, found),
        }

    def _used(self, run_id: str) -> list[dict[str, Any]]:
        """The precedents the run leaned on: its plan's `used` rows (`id`, `title`,
        `source`), only those a build round's message held when the run's builds recorded
        it (review finding 4: a build with no library, or an entry gone, held fewer)."""
        if self.library is None:
            return []
        rows = self.library.used(run_id)
        if not rows:
            return []
        values = cast(dict[str, Any], self.state(run_id).values or {})
        held = nodes.held_ids(list(values.get("builds") or []))
        return rows if held is None else [r for r in rows if r["id"] in held]

    def has_checkpoint(self, run_id: str) -> bool:
        return self.state(run_id).created_at is not None

    def recover_idea_run(self, run_id: str) -> bool:
        """A run from an idea with no checkpoint and no live owner (its process died
        between the row and the graph's first step) starts from its first input, in the
        background. False when it has a checkpoint or someone holds it, this process
        included (a Start of this process between its row and its first step)."""
        if self.record.owned_here(run_id) or self.has_checkpoint(run_id):
            return False
        try:
            self._acquire(run_id)
        except RunBusyError:
            return False
        try:
            run = self.record.run(run_id)
            # M60 review F7: listed before the lock; deleted (or otherwise moved on) since
            if self.has_checkpoint(run_id) or run is None or run.status not in RECOVERABLE:
                self._release(run_id)
                return False
            self.record.close_killed(run_id)
            if self.record.kind(run_id) == "new":
                self._phone_started(run_id)
                source = "phone"
            else:  # a follow-up (ADR-013 section 2)
                self._follow_up_started(run_id)
                source = self._source_kind(run_id)
            first = self._first_input(run_id, self.record.idea(run_id), source)
        except BaseException:
            self._release(run_id)
            raise
        self._background(run_id, lambda: self._invoke(run_id, first))
        return True

    # --- answer ---

    def _prepare_answer(
        self, run_id: str, kind: AnswerKind, answer: dict[str, Any]
    ) -> tuple[str, dict[str, Any]]:
        """With the run held: the pending interrupt's id and the validated answer."""
        if kind not in ANSWER_MODELS:
            raise RunNotWaitingError(f"run {run_id}: unknown approval kind")
        self._refuse_discarded(run_id)
        snap = self.state(run_id)
        pending = _pending(snap)
        if not snap.next or pending is None or pending[1].get("kind") != kind:
            raise RunNotWaitingError(f"run {run_id} is not waiting for a {kind} approval")
        valid = validate_answer(kind, answer)
        if kind == "spec":
            payload = self._with_recheck(run_id, pending)
            check_overrides(payload, valid)
            check_criteria(payload, valid)
            check_layout(payload, valid)
            check_builder(payload, valid, self.settings)
            check_target(payload, valid)
        return pending[0], valid

    def _with_recheck(self, run_id: str, pending: tuple[str, dict[str, Any]]) -> dict[str, Any]:
        """The pending payload with the options of the last `recheck` of this interrupt
        laid over it (review F3); the saved payload when there was none."""
        iid, payload = pending
        rechecked = self._rechecked.get(run_id)
        if payload.get("kind") != "spec" or rechecked is None or rechecked[0] != iid:
            return payload
        return {**payload, **rechecked[1]}

    def recheck(self, run_id: str) -> RunView:
        """Review F3 (ADR-019 sections 2.1, 4.3): ask the Flutter kit and the outside
        builders again for the pending spec approval, so a setup finished or a builder
        installed while it waits can unblock it. Only `targets`, `builders` and
        `builder_default` change; the shaped spec, its target and everything else stay.
        `RunNotFoundError` for an unknown run, `RunNotWaitingError` when no spec approval
        is pending, `RunBusyError` while the run is held."""
        if self.record.run(run_id) is None:
            raise RunNotFoundError(f"run {run_id}")
        self._acquire(run_id)
        try:
            self._refuse_discarded(run_id)
            pending = _pending(self.state(run_id))
            if pending is None or pending[1].get("kind") != "spec":
                raise RunNotWaitingError(f"run {run_id} is not waiting for a spec approval")
            options = nodes.rechecked_options(payload_target(pending[1]), self.ctx)
            self._rechecked[run_id] = (pending[0], options)
        finally:
            self._release(run_id)
        return self.view(run_id)

    def _refuse_discarded(self, run_id: str) -> None:
        """M60: a deleted run takes no answer (it would come back to life)."""
        run = self.record.run(run_id)
        if run is not None and run.status == "discarded":
            raise RunNotWaitingError(f"run {run_id} was deleted")

    def _resume_with(self, run_id: str, iid: str, answer: dict[str, Any], by: str) -> None:
        self._invoke(run_id, Command(resume={iid: answer}), answered_by=by, interrupt_id=iid)

    def answer(self, run_id: str, kind: AnswerKind, answer: dict[str, Any], by: str) -> RunView:
        self._acquire(run_id)
        try:
            iid, valid = self._prepare_answer(run_id, kind, answer)
            self._resume_with(run_id, iid, valid, by)
        finally:
            self._release(run_id)
        return self.view(run_id)

    def answer_background(
        self, run_id: str, kind: AnswerKind, answer: dict[str, Any], by: str
    ) -> None:
        self._acquire(run_id)
        try:
            iid, valid = self._prepare_answer(run_id, kind, answer)
        except BaseException:
            self._release(run_id)
            raise
        self._background(run_id, lambda: self._resume_with(run_id, iid, valid, by))

    # --- resume ---

    def _stopped_at(self, run_id: str) -> str | None:
        """M60 B1: the stage that sent the run to `stopped`, from its checkpoints (newest
        first, durability `sync`): the one just before the newest checkpoint whose next
        node is `stopped`. None when there is none."""
        after_stop = False
        for snap in self.graph.get_state_history({"configurable": {"thread_id": run_id}}):
            if after_stop:
                return str(snap.next[0]) if snap.next else None
            after_stop = tuple(snap.next) == ("stopped",)
        return None

    def _stashed(self, run_id: str) -> bool:
        """M60: a stopped follow-up whose build's changes went into a git stash at any of
        its stops (`_stash`; review F2: every stop, not only the newest); resuming it would
        check or deliver the app's folder without them."""
        return any(e.data.get("stash") for e in self.record.events_of(run_id, "run_stopped"))

    def _repays(self, run_id: str, stage: str) -> bool:
        """M60 review F4: the stopped attempt of `stage` (its newest stage row) booked a
        finished model call, and running the stage again would pay for it again."""
        if stage in REPAYS_ON_RESTART:
            return False
        rows = self.record.stages(run_id)
        if not rows or rows[-1].stage != stage:
            return False  # an approval, or a stage stopped before its row
        last = rows[-1]
        return any(
            (c["stage"], c["round"], c["attempt"], c["outcome"])
            == (stage, last.round, last.attempt, "ok")
            for c in self.record.model_calls(run_id)
        )

    def _folder_moved(self, run_id: str) -> bool:
        """M60 review F1: a follow-up's app folder is no longer at the head the run was
        started on, or holds changes (another run's delivery, a person's edit)."""
        first = self.record.first_input(run_id) or {}
        head = first.get("app_head")
        if not head or not first.get("workspace"):
            return False  # a new idea's run: its own folder
        ws = nodes.workspace_of({"run_id": run_id, "workspace": first["workspace"]}, self.ctx)
        return not nodes.tree_at(ws, str(head))

    def _raised_caps(
        self, run_id: str, reason: str, cap: str | None, stage_rows: int | None
    ) -> caps.Caps:
        """M60 B1, review F5, F9: the caps with the one that stopped the run raised, for a
        confirmation that names that cap (`cap`) and the stop it saw (`stage_rows`: the
        run's stage rows then; a later stop has more); refused otherwise."""
        if cap is None:
            raise RunNotResumableError("say which limit to raise")
        if cap != reason:
            raise RunNotResumableError("the run stopped for another reason; look again")
        if stage_rows is not None and stage_rows != len(self.record.stages(run_id)):
            raise RunNotResumableError("the run has stopped again since; look again")
        before = self.record.caps(run_id)
        if reason not in (caps.CAP_STEPS, caps.CAP_TIME, caps.CAP_COST, caps.CAP_RETRIES):
            raise RunNotResumableError("no cap stopped this run")
        after = caps.raised(before, self.record.usage(run_id), reason)
        if after is None:
            raise RunNotResumableError("that limit cannot go higher")
        return after

    def _restart_stopped(
        self,
        run_id: str,
        reason: str,
        raise_cap: bool,
        cap: str | None = None,
        stage_rows: int | None = None,
    ) -> None:
        """M60 B1: a stopped run goes back to the stage that stopped it, with its stop
        reason cleared; the caller then invokes the graph with no input. That stage never
        finished `ok` (or is the spec approval a reject ended), so no finished, paid step
        runs again (hard rule 5). `raise_cap`: the cap that stopped it is raised first (the
        person's choice; `caps.raised`). The goto is written as a checkpoint with
        `update_state`, not given as the invoke's input as the taste cap's resume does: an
        approval reached from an input goto asks its question, but the checkpoint does not
        keep it, so the answer could never arrive.

        Refused (`RunNotResumableError`, nothing changed) after a meter failure (review
        F3: a call may have been paid and not booked), when the build's changes are in a
        stash (F2), when the stopped attempt finished a paid call (F4), for a stale or
        impossible raise (F5, F9), while another run of its app is busy (F1, checked and
        the run set `running` in one transaction), or when a follow-up's folder moved (F1).
        """
        stage = self._stopped_at(run_id)
        if stage is None:
            raise RunNotResumableError("no stage to restart")
        if _guard_stop(reason):
            raise RunNotResumableError(GUARD_STOP_REFUSAL)
        if reason == nodes.METER_REFUSED:
            raise RunNotResumableError("the cost meter failed: a call may be paid but not booked")
        if self._stashed(run_id):
            raise RunNotResumableError("the build's changes are in a git stash")
        if self._repays(run_id, stage):
            raise RunNotResumableError(f"a restart would pay again for a finished call of {stage}")
        after = self._raised_caps(run_id, reason, cap, stage_rows) if raise_cap else None
        self.record.reserve_restart(run_id)
        try:
            if self._folder_moved(run_id):
                raise RunNotResumableError("the app's folder has changed since the run stopped")
            if after is not None:
                old, new = self.record.caps(run_id).to_dict(), after.to_dict()
                self.record.set_caps(run_id, after)
                changed = {k: {"from": old[k], "to": new[k]} for k in old if old[k] != new[k]}
                self.record.append_event(run_id, "caps_raised", stage, {"cap": reason, **changed})
            self.graph.update_state(
                self._config(run_id), Command(goto=stage, update={"stop_reason": ""})
            )
        except BaseException:
            self.record.set_status(run_id, "stopped", reason)
            raise

    def _reconcile(self, run_id: str) -> None:
        """M60 review F8: with the run held (so its owner, if any, is gone), a row still
        `running` is brought in line with its checkpoint: a finished or waiting graph is
        recorded as `_after` would have (stopped, delivered, waiting); one cut off between
        stages becomes `interrupted`. A run with no checkpoint is left as it is (it may be
        just created, or is recovered at engine start)."""
        run = self.record.run(run_id)
        if run is None or run.status != "running":
            return
        snap = self.state(run_id)
        if snap.created_at is None:
            return
        if snap.next and _pending(snap) is None:
            self.record.set_status(run_id, "interrupted")
            return
        self._after(run_id)

    def _prepare_resume(
        self,
        run_id: str,
        raise_cap: bool = False,
        cap: str | None = None,
        stage_rows: int | None = None,
    ) -> Callable[[], None] | None:
        """With the run held, prepare the next invocation if there is work to do."""
        self._reconcile(run_id)
        run = self.record.run(run_id)
        if run is not None and run.status == "discarded":
            raise RunNotResumableError("the run was deleted")
        snap = self.state(run_id)
        inp = None
        reason = snap.values.get("stop_reason") if not snap.next else None
        if not snap.next and reason != TASTE_CAP_REASON:
            if run is None or run.status != "stopped" or not reason:
                raise RunNotWaitingError(f"run {run_id} has finished")
            self._restart_stopped(run_id, str(reason), raise_cap, cap, stage_rows)
        elif not snap.next:
            if self.record.taste_cap_reached():
                run = self.record.run(run_id)
                if run is not None and run.status != "stopped":
                    self._after(run_id)
                return None
            # The stop checkpoint still has the approval and all completed stages.
            # Schedule only the capped stage and clear its reason in the same command.
            inp = Command(goto=self._taste_cap_stop(run_id).stage, update={"stop_reason": ""})
        self.record.close_killed(run_id)
        self.record.append_event(run_id, "run_resumed", None, {"pid": os.getpid()})
        if _pending(snap) is not None:
            self._after(run_id)  # waiting: just report (and make sure it is recorded)
            return None
        return lambda: self._invoke(run_id, inp)

    def resume(
        self,
        run_id: str,
        *,
        raise_cap: bool = False,
        cap: str | None = None,
        stage_rows: int | None = None,
    ) -> RunView:
        self._acquire(run_id)
        try:
            work = self._prepare_resume(run_id, raise_cap, cap, stage_rows)
            if work is not None:
                work()
        finally:
            self._release(run_id)
        return self.view(run_id)

    def resume_background(
        self,
        run_id: str,
        *,
        raise_cap: bool = False,
        cap: str | None = None,
        stage_rows: int | None = None,
    ) -> None:
        self._acquire(run_id)
        try:
            work = self._prepare_resume(run_id, raise_cap, cap, stage_rows)
        except BaseException:
            self._release(run_id)
            raise
        if work is not None:
            self._background(run_id, work)
        else:
            self._release(run_id)

    # --- discard (M60 B1) ---

    DISCARDABLE = ("stopped", "interrupted", "waiting")
    """A run in one of these can be deleted; a running one is busy, a delivered one is
    part of its app."""

    def discard(self, run_id: str) -> RunView:
        """The run becomes `discarded`: off the line, `GET /runs` and the counts. Its
        record, trace, checkpoints, artifacts and app stay; nothing is erased. Its stop
        reason is kept. `RunBusyError` while it runs, `RunNotResumableError` when it is
        delivered or already discarded."""
        self._acquire(run_id)
        try:
            self._reconcile(run_id)  # review F8
            run = self.record.run(run_id)
            if run is None:
                raise RunNotFoundError(f"run {run_id}")
            if run.status == "running":
                raise RunBusyError(f"run {run_id} is running")
            if run.status not in self.DISCARDABLE:
                raise RunNotResumableError(f"a {run.status} run cannot be deleted")
            data: dict[str, object] = {"was": run.status}
            stash = self._put_aside(run_id, run)
            if stash is not None:
                data["stash"] = stash
            self.record.set_status(run_id, "discarded", run.stop_reason)
            self.record.append_event(run_id, "run_discarded", None, data)
        finally:
            self._release(run_id)
        return self.view(run_id)

    def _put_aside(self, run_id: str, run: RunSummary) -> str | None:
        """M60 review F6: a follow-up that holds its app (waiting, interrupted, or stopped
        at the taste cap; `record.BUSY_STATUSES`) and whose build ran may have left changes
        in the app's folder, which would stop the app's next follow-up. They go into a git
        stash named for the run (recoverable: `git stash list`); its message is returned.
        None when there is nothing of the run's to put aside. A failed stash refuses the
        deletion (`RunNotResumableError`), so nothing is lost."""
        holds = run.status in ("waiting", "interrupted") or run.stop_reason == TASTE_CAP_REASON
        if not holds or not self.record.build_ran(run_id):
            return None
        first = self.record.first_input(run_id) or {}
        if not first.get("app_head") or not first.get("workspace"):
            return None  # a new idea's run: its folder is its own
        ws = nodes.workspace_of({"run_id": run_id, "workspace": first["workspace"]}, self.ctx)
        if not (ws / ".git").exists():
            return None
        status = nodes.git(ws, "status", "--porcelain")
        if status.returncode == 0 and not status.stdout.strip():
            return None
        name = f"App Factory run {run_id} discarded"
        if status.returncode != 0 or nodes.git(ws, "stash", "push", "-u", "-m", name).returncode:
            raise RunNotResumableError("the app's folder could not be put aside")
        return name

    # --- reading ---

    def view(self, run_id: str) -> RunView:
        summary = self.record.run(run_id)
        if summary is None:
            raise RunNotFoundError(f"run {run_id}")
        snap = self.state(run_id)
        pending = _pending(snap)
        waiting_for: AnswerKind | None = None
        payload: dict[str, Any] | None = None
        if pending is not None:
            payload = self._with_recheck(run_id, pending)
            kind = payload.get("kind")
            if kind in ("spec", "result"):
                waiting_for = cast(AnswerKind, kind)
            if kind == "spec":
                # ADR-025: a payload saved before M22 has no overview; it is shown as null.
                spec = payload.get("spec") or {}
                payload = {**payload, "spec": {**spec, "overview": spec.get("overview")}}
            if kind == "result":
                # ADR-021 section 4: a new icon drawn while it waits shows at once
                entry = icons.entry_of(self.settings.artifacts_dir / run_id / icons.ICON_DIR)
                if entry is not None:
                    payload = {**payload, "icon": icons.shown(entry)}
        return RunView(
            summary=summary,
            stages=step_summary.with_summaries(
                self.record.stages(run_id), snap.values, request=summary.request
            ),
            waiting_for=waiting_for,
            pending=payload,
            progress=self.record.progress(run_id),
        )

    def runs(self) -> list[RunSummary]:
        return self.record.runs()

    def trace(self, run_id: str) -> dict[str, Any]:
        """ADR-018 section 1.3: every model and tool call of the run, from the record."""
        if self.record.run(run_id) is None:
            raise RunNotFoundError(f"run {run_id}")
        return trace.run_trace(self.record, run_id)

    def trust(self) -> dict[str, Any]:
        """ADR-018 section 4: shown only; nothing in the engine reads it."""
        return trust.trust(self.record)

    # --- a model per stage (ADR-018 section 3) ---

    def stage_models(self) -> dict[str, Any]:
        return stage_models.view(self.settings)

    def put_stage_models(self, tiers: dict[str, Any]) -> dict[str, Any]:
        """Validate and write the four tiers; they apply to runs started after."""
        stage_models.write(self.settings, tiers)
        return self.stage_models()

    # --- rules (ADR-003 section 7) ---

    @staticmethod
    def _nearest(rule: Rule, rules: list[Rule]) -> list[dict[str, Any]]:
        return [
            {"id": r.id, "principle": r.principle, "status": r.status}
            for r in rulebook.nearest(rule, rules)
        ]

    def rules(self, status: str | None = None) -> list[dict[str, Any]]:
        if status is not None and status not in RULE_STATUSES:
            raise InvalidRuleError(["status"])
        rules, _ = self.rulebook.load()
        shown = [r for r in rules if status is None or r.status == status]
        cards = rule_cards.cards(self.record, shown)
        out: list[dict[str, Any]] = []
        for r in shown:
            item = {**rulebook.rule_json(r), "card": cards[r.id]}
            if r.status == "proposed":
                item["nearest"] = self._nearest(r, rules)
            out.append(item)
        return out

    # --- search (M26, ADR-027 section 2) ---

    def _search_embeddings_on(self) -> bool:
        """Whether a search may embed: precedents on (a library and an embedder), and in
        live mode a current server that has an embeddings route for the model (not
        `anthropic`, not `custom` without `FACTORY_EMBEDDING_MODEL`, M24 C2)."""
        if self.library is None or self.embedder is None:
            return False
        if self.settings.mode != "live":
            return True
        try:
            server = config.current_model_server(self.settings)[0]
            models.embedding_model_id(
                server.server, self.embedder.model, model_set=self.settings.embedding_model_set
            )
        except Exception:  # no embeddings route, or no valid server: keywords only
            return False
        return True

    def _search_vectors(self, texts: list[str]) -> list[list[float]] | None:
        """One embedding call for `texts` on the current server, booked under `SEARCH`;
        None when it failed in a way that allows keywords only (ADR-015 section 3)."""
        assert self.embedder is not None
        server = None
        if self.settings.mode == "live":
            server = config.current_model_server(self.settings)[0].to_dict()
        try:
            return self.embedder(
                texts, server=server, role=SEARCH, sink=LibrarySink(self.record, SEARCH)
            )
        except models.NoEmbeddingsError:
            return None
        except Exception as exc:
            if models.keyword_only_reason(exc) is None:
                raise
            log.warning("search fell back to keywords: %s", type(exc).__name__)
            return None

    def _spec_text(self, run_id: str, stamp: str) -> str:
        """The run's spec title and text from its checkpoint, cached per run until its
        record row's `updated_at` (`stamp`) changes; "" when it has none."""
        hit = self._spec_texts.get(run_id)
        if hit is not None and hit[0] == stamp:
            return hit[1]
        text = ""
        try:
            spec = (self.state(run_id).values or {}).get("spec") or {}
            text = f"{spec.get('title', '')}\n{spec.get('text', '')}"
        except Exception as exc:  # best-effort: the class name only
            log.warning("search could not read a spec: %s", type(exc).__name__)
        self._spec_texts[run_id] = (stamp, text)
        return text

    def _apps_index(self) -> tuple[list[str], list[search_mod.Doc]]:
        """The app ids in `apps()`'s order and their tokenized texts (title; every run's
        idea and request; the newest run's spec), rebuilt only when the record's
        `search_marker` moved."""
        with self._app_index_lock:
            marker = self.record.search_marker()
            if self._app_index is not None and self._app_index[0] == marker:
                return self._app_index[1], self._app_index[2]
            apps = self.record.apps()
            order = [str(a["app_id"]) for a in apps]
            titles = {str(a["app_id"]): str(a["title"]) for a in apps}
            texts: dict[str, list[str]] = {a: [] for a in order}
            newest: dict[str, tuple[str, str]] = {}
            for app_id, run_id, text, stamp in self.record.app_search_texts():
                texts.setdefault(app_id, []).append(text)
                newest.setdefault(app_id, (run_id, stamp))
            docs = [
                search_mod.tokenize(
                    a,
                    [
                        titles.get(a, ""),
                        *texts.get(a, []),
                        self._spec_text(*newest[a]) if a in newest else "",
                    ],
                )
                for a in order
            ]
            self._app_index = (marker, order, docs)
            return order, docs

    def search_apps(self, q: str | None) -> dict[str, Any]:
        """`GET /search/apps`: app ids best first. The library's hybrid ranking over
        delivered apps' entries fused (RRF) with a keyword match over every app's title,
        its runs' ideas and requests and its newest run's spec (an index reused until the
        record changes). Empty query: every app in `apps()`'s order, no call."""
        query = search_mod.clean_query(q)
        on = self._search_embeddings_on()
        order, docs = self._apps_index()
        if not query:
            return {"mode": "hybrid" if on else "keyword", "ids": list(order)}
        vector: list[float] | None = None
        model: str | None = None
        if on and self.embedder is not None:
            got = self._search_vectors([query])
            if got is not None:
                vector, model = got[0], self.embedder.model
        library_rank: list[str] = []
        if self.library is not None:
            library_rank = search_mod.library_app_ranking(self.library, query, vector, model)
        known = set(order)
        fused = search_mod.fuse([library_rank, search_mod.rank(query, docs)])
        return {
            "mode": "hybrid" if vector is not None else "keyword",
            "ids": [a for a in fused if a in known],
        }

    def search_rules(self, q: str | None, status: str | None = None) -> dict[str, Any]:
        """`GET /search/rules`: rule ids best first, only of `status` when given. A keyword
        match over id, principle, applies-when and reason fused (RRF) with a cosine
        ranking over rule vectors, cached in the library per rule text and model: the one
        embedding call holds the query and the rule texts not yet cached. Empty query:
        every rule in `rules()`'s order, no call."""
        if status is not None and status not in RULE_STATUSES:
            raise InvalidRuleError(["status"])
        rules, _ = self.rulebook.load_cached()
        shown = [r for r in rules if status is None or r.status == status]
        query = search_mod.clean_query(q)
        on = self._search_embeddings_on()
        if not query:
            return {"mode": "hybrid" if on else "keyword", "ids": [r.id for r in shown]}
        docs = [(r.id, [f"{r.id} {r.principle}", r.applies_when or "", r.reason]) for r in shown]
        keyword = search_mod.keyword_ranking(query, docs)
        nearest: list[str] = []
        mode = "keyword"
        if on and self.library is not None and self.embedder is not None:
            model = self.embedder.model
            text_of = {
                r.id: search_mod.rule_text(r.id, r.principle, r.applies_when, r.reason)
                for r in shown
            }
            hash_of = {rid: search_mod.text_hash(t) for rid, t in text_of.items()}
            cached = self.library.rule_vectors(list(hash_of.values()), model)
            by_hash = {hash_of[rid]: text_of[rid] for rid in text_of}
            got: list[list[float]] | None
            if all(h in cached for h in by_hash):
                got = self._search_vectors([query])
            else:
                # One query at a time embeds uncached rules; the cache is read again
                # inside, so a query that waited sends only its own text.
                with self._rule_embed_lock:
                    late = [h for h in by_hash if h not in cached]
                    cached.update(self.library.rule_vectors(late, model))
                    missing = [h for h in by_hash if h not in cached][: search_mod.RULE_EMBED_MAX]
                    got = self._search_vectors([query, *(by_hash[h] for h in missing)])
                    if got is not None:
                        fresh = dict(zip(missing, got[1:], strict=True))
                        if fresh:
                            self.library.set_rule_vectors(model, fresh)
                        cached.update(fresh)
            if got is not None:
                mode = "hybrid"
                vectors = {rid: cached[h] for rid, h in hash_of.items() if h in cached}
                nearest = search_mod.cosine_ranking(got[0], vectors, search_mod.floor_for(model))
        return {"mode": mode, "ids": search_mod.fuse([keyword, nearest])}

    def rule(self, rule_id: str) -> dict[str, Any]:
        rule = self.rulebook.get(rule_id)
        rules, _ = self.rulebook.load()
        history = [
            {k: h[k] for k in ("at", "status", "decision", "by", "reason")}
            for h in self.record.rule_history(rule.id)
        ]
        return {
            **rulebook.rule_json(rule),
            "card": rule_cards.card(self.record, rule),
            "history": history,
            "nearest": self._nearest(rule, rules),
        }

    def decide_rule(
        self,
        rule_id: str,
        decision: str,
        *,
        by: str,
        reason: str | None = None,
        fields: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        rule = self.rulebook.decide(rule_id, decision, by=by, reason=reason, fields=fields)
        return rulebook.rule_json(rule)

    def create_rule(self, fields: dict[str, Any], *, by: str) -> dict[str, Any]:
        rule = self.rulebook.write_hand(fields, by=by)
        return self.rule(rule.id)

    def rule_problems(self) -> int:
        return len(self.rulebook.load()[1])

    # --- the model server (ADR-004 section 5; 10.5, 10.10) ---

    # --- app icons (ADR-021 section 4) ---

    def _icon_server(self) -> config.ModelServer | None:
        """The server a run started now would use (live mode); None in scripted mode or
        with invalid settings."""
        if self.settings.mode != "live":
            return None
        try:
            return config.current_model_server(self.settings)[0]
        except SettingsError:
            return None

    def _image_models(self) -> list[str] | None:
        return None if self.icons is None else self.icons.image_models(self._icon_server())

    def icon_models(self) -> dict[str, Any]:
        """`GET /settings/icon-models`: the model server's image models and the choice."""
        return icons.models_view(
            self._image_models(),
            icons.read_choice(self.settings),
            self.record.icon_jpeg_models(),
            env_model=self.settings.image_model,
        )

    def put_icon_model(self, model: str) -> dict[str, Any]:
        """`PUT /settings/icon-model`: empty means the default; a model the server does not
        list is refused (`SettingsError(["model"])`), any value when it does not answer
        (`IconRefusedError`)."""
        if model:
            listed = self._image_models()
            if listed is None:
                raise IconRefusedError(icons.NO_ANSWER)
            if model not in listed:
                raise SettingsError(["model"])
        icons.write_choice(self.settings, model or None)
        return self.icon_models()

    def redraw_icon(self, run_id: str, model: str | None = None) -> dict[str, Any]:
        """`POST /runs/{id}/icon`: a new icon for a phone app waiting at the result
        approval, through `icons.dress` as the stage does (the same checks, the same
        build). Its call is booked on the run, in an `icon` stage row, so its cost and
        step count against the run's caps; a cap already reached refuses before anything
        is sent. Returns what the result approval shows."""
        if self.icons is None:
            raise IconRefusedError(icons.NO_ANSWER)
        self._acquire(run_id)
        try:
            pending = _pending(self.state(run_id))
            if pending is None or pending[1].get("kind") != "result":
                raise IconRefusedError(icons.NOT_AT_RESULT)
            values = cast(RunState, self.state(run_id).values)
            if nodes.plan_target(values) != nodes.FLUTTER:
                raise IconRefusedError(icons.NOT_PHONE)
            reason = caps.check_caps(self.record.caps(run_id), self.record.usage(run_id), "icon", 0)
            if reason is not None:
                raise IconRefusedError(reason)
            listed = self.icons.image_models(self.record.model_server(run_id))
            env_model = self.settings.image_model
            if env_model:  # M24 C3: usable whether or not the server lists it
                listed = [env_model, *(m for m in listed or [] if m != env_model)]
            if listed is None:
                raise IconRefusedError(icons.NO_ANSWER)
            if not listed:
                raise IconRefusedError(icons.NO_MODELS)
            if model is not None and model not in listed:
                raise SettingsError(["model"])
            attempt = nodes._begin(self.ctx, run_id, "icon", 0)
            started = time.monotonic()
            sink = self.record.sink(run_id, "icon", 0, attempt)
            job = nodes.icon_job(values, self.ctx, sink, model=model, redraw=True)
            job.listed = listed
            try:
                entry = icons.dress(job)
            except CapReachedError as exc:
                nodes._finish(self.ctx, run_id, "icon", 0, attempt, "capped", started)
                raise IconRefusedError(exc.reason) from None
            except MeterError:
                nodes._finish(self.ctx, run_id, "icon", 0, attempt, "failed", started)
                raise IconRefusedError(nodes.METER_REFUSED) from None
            except BaseException as exc:
                nodes._finish(
                    self.ctx, run_id, "icon", 0, attempt, "failed", started, type(exc).__name__
                )
                raise
            nodes._finish(self.ctx, run_id, "icon", 0, attempt, "ok", started)
            self.record.append_event(run_id, "icon", "icon", icons.event_of(entry, redraw=True))
            return icons.shown(entry) or {}
        finally:
            self._release(run_id)

    def server_info(self) -> dict[str, Any]:
        """For `GET /info`: `server` (`scripted`, `openrouter`, `custom`, `anthropic`,
        `openai`) and `local`, of the server a run started now would use. Invalid settings
        still answer: the kind the environment names, not local."""
        if self.settings.mode != "live":
            return {"server": "scripted", "local": False}
        try:
            server, _ = config.current_model_server(self.settings)
        except SettingsError:
            kind = self.settings.model_env.get(config.ENV_NAMES["server"])
            known = kind in config.SERVER_KINDS
            return {"server": kind if known else "openrouter", "local": False}
        return {"server": server.server, "local": server.local}

    def model_settings(self) -> dict[str, Any]:
        return config.model_settings_view(self.settings)

    def put_model_settings(self, values: dict[str, Any]) -> dict[str, Any]:
        """Validate all four fields (`SettingsError` names the bad ones) and write the
        settings file; it applies to the next run."""
        server = config.validate_model_server(*(values.get(f) for f in config.FIELDS))
        config.write_model_settings(self.settings, server)
        return self.model_settings()

    def delete_model_settings(self) -> dict[str, Any]:
        config.clear_model_settings(self.settings)
        return self.model_settings()

    def test_model_settings(self) -> dict[str, Any]:
        """One tiny call to the current server's light model, booked with
        `SettingsTestSink` (no run, no event, no budget). `ScriptedModeError` in scripted
        mode; `SettingsError` for invalid settings or a missing OpenRouter key; then
        `TooSoonError` within `SETTINGS_TEST_INTERVAL` of the last test that called."""
        if self.settings.mode != "live":
            raise ScriptedModeError("scripted mode")
        server, _ = config.current_model_server(self.settings)
        chat = self._live.for_server(server)(SETTINGS_TEST, "light")
        with self._test_lock:
            now = time.monotonic()
            if self._last_test is not None and now - self._last_test < SETTINGS_TEST_INTERVAL:
                raise TooSoonError("too soon")
            self._last_test = now
        started = time.monotonic()
        error: str | None = None
        try:
            invoke_model(
                chat,
                [HumanMessage(SETTINGS_TEST_PROMPT)],
                seconds=SETTINGS_TEST_SECONDS,
                what=SETTINGS_TEST,
                role=SETTINGS_TEST,
                sink=SettingsTestSink(self.record),
            )
        except Exception as exc:  # reachable or not, the answer is a result
            error = _error_name(exc)
        return {
            "ok": error is None,
            "model_id": server.light_model,
            "duration_ms": max(0, round((time.monotonic() - started) * 1000)),
            "error": error,
        }

    # --- marking the idea done in the ideas repo (ADR-033, outside the graph) ---

    def mark_done_status(self, run_id: str) -> dict[str, Any]:
        return mark_done.status(self, run_id)

    def answer_mark_done(self, run_id: str, decision: str, by: str) -> dict[str, Any]:
        return mark_done.answer(self, run_id, decision, by)

    # --- publishing (outside the graph) ---

    def _delivered(self, run_id: str) -> dict[str, Any]:
        """The delivered workspace and commit; `RunNotWaitingError` before delivery."""
        summary = self.record.run(run_id)
        if summary is None:
            raise RunNotFoundError(f"run {run_id}")
        values = cast(dict[str, Any], self.state(run_id).values)
        delivered = values.get("delivered")
        if summary.status != "delivered" or not delivered or not delivered.get("commit"):
            raise RunNotWaitingError(f"run {run_id} is not delivered")
        return cast(dict[str, Any], delivered)

    def approve_publish(self, run_id: str, by: str) -> None:
        """Approve publishing the delivered commit. Refused before delivery."""
        commit = str(self._delivered(run_id)["commit"])
        self.record.record_approval(run_id, "publish", "approve", by, None, commit=commit)
        self.record.append_event(
            run_id, "approval_given", None, {"kind": "publish", "decision": "approve", "by": by}
        )

    def publish(self, run_id: str) -> None:
        """Hand the delivered workspace to the publisher, only with a `publish` approval
        given for the delivered commit, and only while the workspace is exactly at that
        commit: an app's folder is shared by its runs (ADR-013), so a later follow-up's
        commit or a dirty tree is refused (`NotApprovedError`, nothing handed over)."""
        delivered = self._delivered(run_id)
        commit = str(delivered["commit"])
        require_publish_approval(self.record, run_id, commit)
        ws = Path(delivered["workspace"])
        # M23 review fix 2: the engine's own recorded pitch commits on top are allowed
        if not pitch.at_delivered(ws, commit, self.record, self.record.app_of(run_id)):
            raise NotApprovedError("publish: the workspace is not at the run's delivered commit")
        self.plugs.publisher.publish(run_id, ws)


def auto_approve(engine: Engine, run_id: str, by: str = "cli-auto") -> RunView:
    """Answer every approval of a scripted run with approve / accept until it ends. The
    spec approval keeps every proposed override and criterion, sent explicitly (ADR-006
    section 2, ADR-009 section 2), and picks the first offered layout when there is one
    (`layouts[0]`, origin_rank 1; ADR-014 section 3, M8 review fix 4)."""
    view = engine.view(run_id)
    while view.waiting_for is not None:
        answer: dict[str, Any] = {"decision": "accept"}
        if view.waiting_for == "spec":
            pending = view.pending or {}
            answer = {
                "decision": "approve",
                "overrides": proposed_overrides(pending),
                "criteria": proposed_criteria(pending),
            }
            offered = pending.get("layouts") or []
            if offered and isinstance(offered[0], dict) and offered[0].get("name"):
                answer["layout"] = str(offered[0]["name"])
        view = engine.answer(run_id, view.waiting_for, answer, by)
    return view
