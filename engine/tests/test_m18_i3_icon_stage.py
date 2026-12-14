"""I3 (ADR-021 section 4, amends ADR-002): a node `icon` sits between `checks` and `review`,
entered only in round 0, on passing checks, for `flutter-android`, with retry and stop
edges. A resumed run whose `icon` finished does not draw again. Web runs and later rounds
skip it. With no image model, or `/models` failing, the run goes on with the fixed line.

I7: after writing, the stage builds once. A failing build removes the icon (the original
files restored), records the reason, and the run goes on with a green build. The APK kept
for the emulator comes from this build (the live kit on the stand-in machine).

Offline: a scripted phone engine (the outside builder a stand-in, the Flutter kit
scripted) with the live icon source on the fake model server.
"""

import dataclasses
import hashlib
from pathlib import Path
from typing import Any, cast

import httpx
import pytest

from apk_fake import fake_apk
from app_factory import devices, flutter_target, graph, icons, nodes
from app_factory.flutter_checks import LiveFlutterKit
from app_factory.state import RunState
from flutter_fakes import make_machine
from icon_fakes import (
    GPT,
    ICON,
    JPEG,
    FakeServer,
    IconKit,
    Phone,
    chat_reply,
    data_url,
    phone_with_icon,
)
from outside_fakes import (
    oc_phone_success,
    phone_approve,
)

XML = flutter_target.icon_xml("#123456")


class _Kill(BaseException):
    """Stands for the engine's process dying: no handler of the engine catches it."""


@pytest.fixture
def phone(tmp_path: Path) -> Any:
    p = phone_with_icon(tmp_path)
    yield p
    p.engine.close()


# --- the graph ---


def test_i3_the_node_and_its_edges() -> None:
    ids = [n.id for n in graph.GRAPH_NODES]
    assert ids.index("checks") < ids.index("icon") < ids.index("review")
    node = next(n for n in graph.GRAPH_NODES if n.id == "icon")
    assert (node.label, node.kind) == ("Icon", "stage")
    edges = {(e.source, e.target, e.label, e.kind) for e in graph.GRAPH_EDGES}
    assert ("checks", "icon", "phone app", "flow") in edges
    assert ("checks", "review", None, "flow") in edges
    assert ("icon", "review", None, "flow") in edges
    assert ("icon", "icon", "retry", "retry") in edges
    assert ("icon", "stopped", "cap", "stop") in edges
    assert "icon" in nodes.STAGES


# --- the stage in a run ---


def test_i3_a_phone_run_draws_its_icon_between_checks_and_review(phone: Phone) -> None:
    stages = phone.stages()
    at = stages.index(("icon", 0))
    assert stages[at - 1] == ("checks", 0) and stages[at + 1] == ("review", 0)
    assert stages.count(("icon", 0)) == 1
    assert phone.server.paths() == ["GET /v1/models", "POST /v1/chat/completions"]
    (body,) = phone.server.bodies("/chat/completions")
    assert body["model"] == GPT
    assert "<spec>" in body["messages"][0]["content"]
    fg, legacy, adaptive = flutter_target.ICON_FILES
    assert (phone.ws / fg).read_bytes() == ICON == (phone.ws / legacy).read_bytes()
    assert (phone.ws / adaptive).read_text() == XML
    icon = phone.values["icon"]
    assert icon["files"] == {
        fg: hashlib.sha256(ICON).hexdigest(),
        legacy: hashlib.sha256(ICON).hexdigest(),
        adaptive: hashlib.sha256(XML.encode()).hexdigest(),
    }
    assert (phone.artifacts / "icon" / "icon.png").read_bytes() == ICON
    (event,) = phone.icon_events()
    assert event["drawn"] is True and event["model"] == GPT
    pending = phone.engine.view(phone.run_id).pending or {}
    shown = pending["icon"]
    assert shown["drawn"] is True and shown["model"] == GPT and shown["line"] is None
    assert (shown["cost_usd"], shown["cost_status"]) == (0.0, "local")
    # the draw is booked on the run, in the icon stage
    calls = phone.engine.record._read(
        "SELECT stage, role, model_id FROM model_calls WHERE run_id = ? AND stage = 'icon'",
        (phone.run_id,),
    )
    assert [(c["stage"], c["role"], c["model_id"]) for c in calls] == [("icon", "icon", GPT)]


def test_i3_the_icon_is_delivered_with_the_app(phone: Phone) -> None:
    view = phone.engine.answer(phone.run_id, "result", {"decision": "accept"}, "t")
    assert view.summary.status == "delivered"
    files = nodes.git(phone.ws, "ls-files").stdout.split()
    for rel in flutter_target.ICON_FILES:
        assert rel in files


def test_i3_web_runs_later_rounds_and_failed_checks_skip_it(phone: Phone) -> None:
    ctx = phone.engine.ctx
    good = cast(RunState, {**phone.values, "checks": [{"round": 0, "passed": True, "items": []}]})
    good.pop("icon", None)
    assert nodes.after_checks(good, ctx, 0, True) == "icon"
    assert nodes.after_checks(good, ctx, 1, True) == "review"
    assert nodes.after_checks(good, ctx, 0, False) == "review"
    web = cast(RunState, {**good, "plan": {**good.get("plan", {}), "target": "web-small"}})
    assert nodes.after_checks(web, ctx, 0, True) == "review"
    # an engine without an icon source (a scripted engine) skips it too
    bare = dataclasses.replace(ctx, icons=None)
    assert nodes.after_checks(good, bare, 0, True) == "review"


def test_i3_round_0_failing_means_no_icon(tmp_path: Path) -> None:
    p = phone_with_icon(tmp_path, plan=[oc_phone_success(passes="c01")], approve=False)
    try:
        p.engine.answer(p.run_id, "spec", phone_approve(), "t")
        assert ("checks", 0) in p.stages()
        assert all(stage != "icon" for stage, _ in p.stages())
        assert p.server.seen == []
        assert "icon" not in p.values
    finally:
        p.engine.close()


@pytest.mark.parametrize("models", ["none", "failing"])
def test_i3_no_image_model_means_the_fixed_line_and_the_run_goes_on(
    tmp_path: Path, models: str
) -> None:
    srv = FakeServer()
    if models == "none":
        srv.models = [m for m in srv.models if "image" not in str(m)]
    else:
        srv.models_status = 500
    p = phone_with_icon(tmp_path, server=srv)
    try:
        assert ("icon", 0) in p.stages()
        assert p.server.paths() == ["GET /v1/models"]
        shown = (p.engine.view(p.run_id).pending or {})["icon"]
        assert shown["drawn"] is False and shown["line"] == icons.NO_IMAGE_MODEL
        for rel in flutter_target.ICON_FILES:
            assert not (p.ws / rel).exists()
        row = next(s for s in p.engine.record.stages(p.run_id) if s.stage == "icon")
        assert row.outcome == "ok"
    finally:
        p.engine.close()


def test_i3_an_unusable_image_means_the_fixed_line(tmp_path: Path) -> None:
    srv = FakeServer(
        chat=lambda r: httpx.Response(200, json=chat_reply(data_url(JPEG, "image/jpeg")))
    )
    p = phone_with_icon(tmp_path, server=srv)
    try:
        shown = (p.engine.view(p.run_id).pending or {})["icon"]
        assert shown["drawn"] is False
        assert shown["line"] == icons.line_for(icons.NO_USABLE, had_icon=False)
        (event,) = p.icon_events()
        assert event["jpeg"] is True and event["model"] == GPT
        assert not (p.ws / flutter_target.ICON_ADAPTIVE).exists()
    finally:
        p.engine.close()


def test_i3_a_failed_call_means_the_fixed_line_and_no_retry(tmp_path: Path) -> None:
    srv = FakeServer(chat=lambda r: httpx.Response(400, json={"error": "filtered"}))
    p = phone_with_icon(tmp_path, server=srv)
    try:
        assert p.draws() == 1
        shown = (p.engine.view(p.run_id).pending or {})["icon"]
        assert shown["drawn"] is False and "keeps Flutter's icon" in shown["line"]
        assert [s.outcome for s in p.engine.record.stages(p.run_id) if s.stage == "icon"] == ["ok"]
    finally:
        p.engine.close()


# --- hard rule 5: a resume never draws again ---


class _KillReview:
    def __init__(self, inner: Any) -> None:
        self.inner = inner
        self.killed = False

    def review(self, req: Any) -> Any:
        if not self.killed:
            self.killed = True
            raise _Kill()
        return self.inner.review(req)


def test_i3_a_resumed_run_whose_icon_finished_does_not_draw_again(tmp_path: Path) -> None:
    p = phone_with_icon(tmp_path, approve=False)
    p.engine.ctx.plugs.reviewer = _KillReview(p.engine.ctx.plugs.reviewer)
    with pytest.raises(_Kill):
        p.engine.answer(p.run_id, "spec", phone_approve(), "t")
    assert p.draws() == 1
    view = p.engine.resume(p.run_id)
    assert view.waiting_for == "result"
    assert p.draws() == 1
    assert p.stages().count(("icon", 0)) == 1
    p.engine.close()


class _KillIconBuild(IconKit):
    killed = False

    def icon_build(self, req: Any) -> dict[str, Any]:
        if not self.killed:
            self.killed = True
            raise _Kill()
        return super().icon_build(req)


def test_i3_killed_inside_the_stage_after_the_draw_the_rerun_does_not_pay_again(
    tmp_path: Path,
) -> None:
    p = phone_with_icon(tmp_path, kit=_KillIconBuild(), approve=False)
    with pytest.raises(_Kill):
        p.engine.answer(p.run_id, "spec", phone_approve(), "t")
    assert p.draws() == 1
    view = p.engine.resume(p.run_id)
    assert view.waiting_for == "result", view.summary.stop_reason
    assert p.draws() == 1
    assert (p.ws / flutter_target.ICON_FOREGROUND).read_bytes() == ICON
    assert p.values["icon"]["drawn"] is True
    p.engine.close()


def test_i3_a_follow_up_keeps_the_apps_icon(phone: Phone) -> None:
    engine = phone.engine
    engine.answer(phone.run_id, "result", {"decision": "accept"}, "t")
    app_id = engine.record.app_of(phone.run_id)
    assert app_id is not None
    follow = engine.start_follow_up(app_id, "a clear button for the log", "feature")
    pending = engine.view(follow).pending or {}
    ids = [c["id"] for c in pending["spec"]["criteria"]]
    view = engine.answer(follow, "spec", phone_approve(criteria_ids=tuple(ids)), "t")
    assert view.waiting_for == "result", view.summary.stop_reason
    assert phone.draws() == 1  # no second draw
    values = engine.state(follow).values
    assert values["icon"]["files"] == phone.values["icon"]["files"]
    assert (phone.ws / flutter_target.ICON_FOREGROUND).read_bytes() == ICON


# --- I7: built before it is kept ---


def test_i7_the_stage_builds_once_and_the_kept_apk_is_that_builds(phone: Phone) -> None:
    kit = phone.engine.ctx.plugs.flutter
    assert isinstance(kit, IconKit) and kit.icon_builds == 1
    kept = devices.kept_apk(phone.artifacts, "x86_64")
    assert kept is not None
    assert kept[1] == hashlib.sha256(b"ICON-APK-1").hexdigest()
    assert phone.values["icon"]["apk"]["sha256"] == kept[1]


def test_i7_a_failing_build_restores_the_originals_and_the_run_goes_on(tmp_path: Path) -> None:
    kit = IconKit()
    kit.icon_fails = True
    p = phone_with_icon(tmp_path, kit=kit, approve=False)
    ws = p.settings.workspaces_dir / p.run_id
    mdpi = flutter_target.ICON_REMOVED[0]
    original = b"flutter's own mdpi icon"

    real_prepare = kit.prepare

    def prepare(folder: Path, settings: Any, **kw: Any) -> None:
        real_prepare(folder, settings, **kw)
        flutter_target.write_bytes(folder, mdpi, original)

    kit.prepare = prepare  # type: ignore[method-assign]
    view = p.engine.answer(p.run_id, "spec", phone_approve(), "t")
    try:
        assert view.waiting_for == "result", view.summary.stop_reason
        for rel in flutter_target.ICON_FILES:
            assert not (ws / rel).exists(), rel
        assert (ws / mdpi).read_bytes() == original
        shown = (p.engine.view(p.run_id).pending or {})["icon"]
        assert shown["drawn"] is False
        assert shown["line"] == icons.line_for(icons.BUILD_FAILED, had_icon=False)
        (event,) = p.icon_events()
        assert event["drawn"] is False and event["reason"] == icons.BUILD_FAILED
        # the checks' APK is still the one to install, and the record knows it
        kept = devices.kept_apk(p.artifacts, "x86_64")
        own = nodes.application_id_of(cast(RunState, p.values))
        checks_apk = fake_apk(own, b"CHECKS-APK")
        assert kept is not None and kept[1] == hashlib.sha256(checks_apk).hexdigest()
        assert devices.checks_apk_sha(p.values) == kept[1]
    finally:
        p.engine.close()


def test_i7_the_live_kit_builds_once_and_keeps_that_apk(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = make_machine(tmp_path, monkeypatch, tool={"test:criteria": {"pass": "all"}})
    kit = LiveFlutterKit(m.settings)
    first = kit.check(m.request(only=None))
    assert first["passed"], first
    apk = "build/app/outputs/flutter-apk/app-debug.apk"
    m.set_tool({"build": {"ops": [["write", apk, "ICONAPK"]]}})
    out = kit.icon_build(m.request(only=None))
    assert out["passed"] is True and m.commands()[-2:] == ["pub get --offline", "build"]
    kept = devices.kept_apk(m.artifacts, "x86_64")
    assert kept is not None and kept[1] == hashlib.sha256(b"ICONAPK").hexdigest()
    assert out["apk"]["sha256"] == kept[1]
    # a failing build leaves the earlier copy in place
    m.set_tool({"build": {"rc": 1}})
    out = kit.icon_build(m.request(only=None))
    assert out["passed"] is False and out["apk"] is None
    again = devices.kept_apk(m.artifacts, "x86_64")
    assert again == kept


# --- review fixes 1, 3, 6: `dress` ---


@pytest.mark.parametrize("bad", ["corrupt", "palette"])
def test_i5_fix1_an_unreadable_png_gives_the_fixed_line_and_the_run_goes_on(
    tmp_path: Path, bad: str
) -> None:
    from test_m18_i5_icon_checks import corrupt_idat, palette_past_plte

    data = corrupt_idat() if bad == "corrupt" else palette_past_plte()
    srv = FakeServer(chat=lambda r: httpx.Response(200, json=chat_reply(data_url(data))))
    p = phone_with_icon(tmp_path, server=srv)
    try:
        shown = (p.engine.view(p.run_id).pending or {})["icon"]
        assert shown["drawn"] is False
        assert shown["line"] == icons.line_for(icons.NO_USABLE, had_icon=False)
        for rel in flutter_target.ICON_FILES:
            assert not (p.ws / rel).exists()
        assert [s.outcome for s in p.engine.record.stages(p.run_id) if s.stage == "icon"] == ["ok"]
    finally:
        p.engine.close()


def _job(tmp_path: Path, kit: Any, srv: FakeServer | None = None) -> icons.Job:
    from app_factory.config import Settings
    from icon_fakes import LOCAL, source

    settings = Settings.for_data_dir(tmp_path / "data", env_file=tmp_path / "k.env")
    ws = settings.workspaces_dir / "r-20261209-000001"
    ws.mkdir(parents=True)
    mdpi = flutter_target.ICON_REMOVED[0]
    flutter_target.write_bytes(ws, mdpi, b"flutter's icon")

    class _Sink:
        def budget(self) -> str | None:
            return None

        def book(self, call: Any) -> None:
            pass

    return icons.Job(
        ws=ws,
        artifacts=settings.artifacts_dir / "r-20261209-000001",
        settings=settings,
        server=LOCAL,
        source=source(srv or FakeServer(), tmp_path / "k.env"),
        sink=_Sink(),
        spec={"title": "t", "text": "x"},
        kit=kit,
        run_id="r-20261209-000001",
    )


def test_i5_fix1_a_failing_write_puts_the_files_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    job = _job(tmp_path, IconKit())

    def broken(ws: Path, png: bytes, store: Any = None) -> dict[str, str]:
        flutter_target.write_bytes(ws, flutter_target.ICON_FOREGROUND, png)
        flutter_target.remove_file(ws, flutter_target.ICON_REMOVED[0])
        raise OSError("disk full")

    monkeypatch.setattr(icons, "write_files", broken)
    entry = icons.dress(job)
    assert entry["drawn"] is False and entry["reason"] == icons.NO_USABLE
    assert not (job.ws / flutter_target.ICON_FOREGROUND).exists()
    assert (job.ws / flutter_target.ICON_REMOVED[0]).read_bytes() == b"flutter's icon"
    assert not (job.store / icons.PENDING).exists()


@pytest.mark.parametrize("error", ["cap", "meter"])
def test_i3_fix3_a_cap_or_meter_failure_in_the_build_is_raised(tmp_path: Path, error: str) -> None:
    from app_factory.errors import CapReachedError, MeterError

    class _Raising(IconKit):
        def icon_build(self, req: Any) -> dict[str, Any]:
            raise CapReachedError("cap:time") if error == "cap" else MeterError("meter")

    job = _job(tmp_path, _Raising())
    with pytest.raises(CapReachedError if error == "cap" else MeterError):
        icons.dress(job)
    # the files are put back before it is raised
    assert not (job.ws / flutter_target.ICON_FOREGROUND).exists()
    assert (job.ws / flutter_target.ICON_REMOVED[0]).read_bytes() == b"flutter's icon"


def test_i3_fix6_the_drawn_image_is_written_atomically(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    replaced: list[str] = []
    real = icons.os.replace

    def spy(src: Any, dst: Any) -> None:
        replaced.append(Path(dst).name)
        real(src, dst)

    monkeypatch.setattr(icons.os, "replace", spy)
    job = _job(tmp_path, IconKit())
    job.artifacts.mkdir(parents=True)
    (job.artifacts / "apk-x86_64.apk").write_bytes(b"x")
    (job.artifacts / "apk-x86_64.apk.sha256").write_text(hashlib.sha256(b"x").hexdigest() + "\n")
    icons.dress(job)
    assert icons.DRAWN_PNG in replaced
    assert replaced.index(icons.DRAWN_PNG) < replaced.index(icons.DRAWN_JSON)


def test_i7_fix4_a_failed_later_round_leaves_no_installable_icon_build_apk(phone: Phone) -> None:
    """Review item 4: the icon build's APK is installable only while it is the newest
    build. A later full check whose build never ran (a `pub get` failure keeps the old
    copy in place) clears it."""
    from app_factory import nodes as nodes_mod

    values = phone.values
    artifacts = phone.artifacts
    kept = devices.kept_apk(artifacts, "x86_64")
    assert kept is not None
    assert kept[1] in devices.installable_shas(values, artifacts)

    class _NoBuild(IconKit):
        def check(self, req: Any) -> dict[str, Any]:  # pub get failed: nothing built
            return {"passed": False, "items": [], "feedback": [], "screenshot": None,
                    "review_image": None, "protected_restored": []}  # fmt: skip

    ctx = dataclasses.replace(
        phone.engine.ctx, plugs=dataclasses.replace(phone.engine.ctx.plugs, flutter=_NoBuild())
    )
    later = {**values, "fix_round": 1, "reviews": [{"round": 0, "findings": []}]}
    update, _goto = nodes_mod.checks(cast(RunState, later), ctx)
    after = {**later, **update}
    assert devices.kept_apk(artifacts, "x86_64") == kept  # the old copy is still there
    assert kept[1] not in devices.installable_shas(after, artifacts)
    assert devices.installable_shas(after, artifacts) == set()
