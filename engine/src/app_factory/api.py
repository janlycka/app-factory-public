"""The local API (ADR-002 section 10, hard rule 9): a FastAPI app over the engine, the token
check, the bind guard and the live event stream (SSE).

The token is checked by a pure-ASGI middleware before routing (so an unknown path, a wrong
method or a malformed body without the token answers 401, not 404/405/422). Both guards
are looked up through this module at call time (`_self.require_token`,
`_self.require_loopback_host`), so a switch-off plugin that patches the module attribute
turns them off (ADR-002 section 8).

SSE shape follows Spike B (`engine/spikes/b_events/server.py`): FastAPI's built-in
`fastapi.sse.EventSourceResponse`; each message has `id: <seq>`, `event: <type>` and
`data: <the event record as one line of JSON>`.

Test-only end of the stream: `GET /events?until_seq=N` closes the stream once an event with
`seq >= N` has been sent (at once if the resume point is already at or past N). Without it
the stream stays open and polls forever, as a client expects.
"""

from __future__ import annotations

import asyncio
import contextlib
import hmac
import logging
import os
import re
import secrets
import stat
from collections.abc import AsyncIterator
from datetime import UTC, datetime
from importlib.metadata import version as _version
from pathlib import Path
from typing import Annotated, Any, Literal, Protocol, cast

import uvicorn
from fastapi import FastAPI, Header, Query, Request
from fastapi import Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.sse import EventSourceResponse, ServerSentEvent
from pydantic import BaseModel, ConfigDict, Field
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Receive, Scope, Send

import app_factory.api as _self
from app_factory import board as board_mod
from app_factory import dashboard, errors, rulebook, setup_check, types

VERSION = _version("app-factory-engine")
"""The engine's package version, served by `GET /info`."""

EVENTS_LIMIT = 500
"""Events read from the record per poll."""

log = logging.getLogger(__name__)


class EventSource(Protocol):
    """Where the API reads events: `record.Record` implements it (ADR-002 section 5)."""

    def events_after(
        self, after: int, run_id: str | None = None, limit: int = 500
    ) -> list[types.Event]: ...


# --- ideas from the phone (ADR-007 section 4) ---


class IdeasApi(Protocol):
    """What the ideas routes and the poller need: `ideas.IdeasService` implements it.
    Errors: `PollBusyError`, `IdeasOffError`, `IdeaNotFoundError`, `IdeaNotStartableError`."""

    @property
    def enabled(self) -> bool: ...

    @property
    def poll_seconds(self) -> float: ...

    def status(self) -> dict[str, Any]: ...

    def poll(self) -> dict[str, Any]: ...

    def start(self, idea_id: str, *, by: str = "person", background: bool = True) -> str: ...

    def recover(self) -> list[str]: ...


IDEAS_OFF: dict[str, Any] = {
    "enabled": False,
    "autostart": False,
    "source": None,
    "last_poll_at": None,
    "last_error": None,
    "baseline": None,
    "ideas": [],
}
"""`GET /ideas` when the app has no ideas service."""

IdeaId = Annotated[str, PathParam(pattern=r"^[a-z]+-\d{1,9}$")]


async def poll_ideas_forever(ideas: IdeasApi, interval: float) -> None:
    """The lifespan poller: poll now and every `interval` seconds. Each poll runs in a
    thread; a busy or failing poll waits for the next (a failure is recorded by the poll
    itself). Cancelled on shutdown; the cancel waits for a poll in progress to finish
    (anyio does not abandon the thread)."""
    while True:
        try:
            await run_in_threadpool(ideas.poll)
        except errors.PollBusyError:
            pass
        except Exception as exc:  # the class name only: never a body or a token
            log.warning("ideas poll failed: %s", type(exc).__name__)
        await asyncio.sleep(interval)


# --- hard rule 9: token ---


class Unauthorized(Exception):
    """Missing or wrong token; the middleware answers 401
    `{"detail": {"error": "unauthorized"}}`."""


MIN_TOKEN_LENGTH = 32
"""Shortest token accepted from `FACTORY_API_TOKEN` or the token file (a generated one has 43)."""


def require_token(authorization: str | None, token: str) -> None:
    """Raise `Unauthorized` unless `authorization` is exactly `Bearer <token>`
    (constant-time compare)."""
    expected = f"Bearer {token}".encode()
    given = (authorization or "").encode()
    if not token or not hmac.compare_digest(given, expected):
        raise Unauthorized


_UNAUTHORIZED = JSONResponse(
    status_code=401,
    content={"detail": {"error": "unauthorized"}},
    headers={"WWW-Authenticate": "Bearer"},
)


class TokenMiddleware:
    """Pure ASGI: checks the token for every HTTP request before routing, body parsing or
    any handler, so an unknown path, a wrong method or a malformed body without the token
    answers 401 too. `api.require_token` is looked up through the module per request.
    WebSockets are refused (the API has none); lifespan passes through."""

    def __init__(self, app: ASGIApp, token: str) -> None:
        self.app = app
        self.token = token

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        if scope["type"] != "http":
            raise RuntimeError("unsupported ASGI scope")
        authorization = Headers(scope=scope).get("authorization")
        try:
            _self.require_token(authorization, self.token)
        except Unauthorized:
            await _UNAUTHORIZED(scope, receive, send)
            return
        await self.app(scope, receive, send)


def load_or_create_token(path: Path, env_value: str | None) -> str:
    """The API token: `env_value` if set, else the file's content, else a new token written
    to `path` with mode 0600 (created that way, then checked). An existing file must have
    mode 0600 (`PermissionError`); a token shorter than `MIN_TOKEN_LENGTH` is refused
    (`ValueError`). Errors name the variable or the file, never the token."""
    if env_value and env_value.strip():
        if len(env_value.strip()) < MIN_TOKEN_LENGTH:
            raise ValueError(f"FACTORY_API_TOKEN is shorter than {MIN_TOKEN_LENGTH} characters")
        return env_value.strip()
    if path.exists():
        mode = stat.S_IMODE(path.stat().st_mode)
        if mode != 0o600:
            raise PermissionError(f"token file {path} has mode {oct(mode)}, expected 0o600")
        existing = path.read_text(encoding="utf-8").strip()
        if existing:
            if len(existing) < MIN_TOKEN_LENGTH:
                raise ValueError(
                    f"token file {path} holds a token shorter than {MIN_TOKEN_LENGTH} characters"
                )
            return existing
        path.unlink()
    path.parent.mkdir(parents=True, exist_ok=True)
    token = secrets.token_urlsafe(32)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.fchmod(fd, 0o600)
        os.write(fd, token.encode())
    finally:
        os.close(fd)
    mode = stat.S_IMODE(path.stat().st_mode)
    if mode != 0o600:
        raise PermissionError(f"token file {path} has mode {oct(mode)}, expected 0o600")
    return token


# --- hard rule 9: host ---


def require_loopback_host(host: str) -> None:
    """Raise `HostNotAllowedError` unless `host` is exactly 127.0.0.1."""
    if host != "127.0.0.1":
        raise errors.HostNotAllowedError("the API may bind only to 127.0.0.1")


SHUTDOWN_SECONDS = 2
"""On SIGTERM/SIGINT, how long uvicorn waits for open requests before cancelling them. An
event stream never ends by itself; without a limit the process outlived its port."""


def serve(app: FastAPI, host: str = "127.0.0.1", port: int = 8765) -> None:
    """Check the bind address, then run uvicorn (blocks until stopped)."""
    _self.require_loopback_host(host)
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            host=host,
            port=port,
            log_level="warning",
            timeout_graceful_shutdown=SHUTDOWN_SECONDS,
        )
    )
    server.run()


# --- request bodies ---


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StartBody(_Body):
    idea: str = Field(min_length=1)


class ResumeBody(_Body):
    """`POST /runs/{id}/resume` (M60 B1): optional; `raise_cap` raises the cap that
    stopped the run before it restarts. Review F5: the confirmation names that cap (`cap`,
    the stop reason it showed) and the stop it saw (`stage_rows`, the run's stage rows
    then); a stale one is refused before any cap changes."""

    raise_cap: bool = False
    cap: str | None = Field(default=None, max_length=200)
    stage_rows: int | None = Field(default=None, ge=0)


class FollowUpBody(_Body):
    """`POST /apps/{id}/runs` (ADR-013 section 5). Plain strings: an empty or over-long
    request and a wrong kind are the engine's 409 with a reason, not a 422."""

    request: str
    kind: str


AppId = Annotated[str, PathParam(pattern=r"^a-\d{8}-[0-9a-f]{6}$")]
"""An app id in a path (`a-YYYYMMDD-<6 hex>`); anything else is 422 before any handler."""

RequestId = Annotated[int, PathParam(ge=1, le=2**62)]
"""A request id in a path: a positive whole number; anything else is 422."""

REQUESTS_BY = "person"
"""`started_by` of a request started through the API (auto-start uses "auto")."""


class AnswerBody(_Body):
    kind: Literal["spec", "result"]
    answer: dict[str, Any]


RuleId = Annotated[str, PathParam(pattern=rulebook.ID_PATTERN.pattern)]
"""A rule id in a path: one not matching the id pattern is 422 before any handler, so it
never becomes a file path (hard rules 2 and 6)."""

EditValue = str | dict[str, str] | None
"""An edited field's value: text or null; `example` may also be a mapping of strings."""


class DecisionBody(_Body):
    decision: Literal["approve", "edit", "reject", "retire"]
    reason: str | None = None
    fields: dict[str, EditValue] | None = None


class NewRuleBody(BaseModel):
    """`POST /rules` (M37 B3): the New rule form. Only these fields are read; any other key
    (a `status`, an `id`, a `source`) is dropped, never refused, so nothing in the request
    can set them (hard rule 8). Lengths and types here; the rest (one line, a known scope,
    the scope's group) in `rulebook.hand_written`."""

    model_config = ConfigDict(extra="ignore")

    principle: str = Field(max_length=300)
    reason: str = Field(max_length=2000)
    scope: str | None = Field(max_length=40)
    applies_when: str | None = Field(default=None, max_length=300)
    example: str | None = Field(default=None, max_length=2000)
    group: str | None = Field(default=None, max_length=20)
    checkable_from: str | None = Field(default=None, max_length=20)


class ModelSettingsBody(_Body):
    """`PUT /settings/models` (ADR-004 10.10): all four fields; any other field (a key) is
    422 "invalid request". Values are checked by `config.validate_model_server`."""

    server: str
    base_url: str
    builder_model: str
    light_model: str


TierName = Literal["cheap", "balanced", "best"]


class StageModelsBody(_Body):
    """`PUT /settings/stages` (ADR-018 section 3.4): exactly the four stages, each a tier;
    anything else is 422 naming the fields."""

    shape: TierName
    build: TierName
    review: TierName
    learn: TierName


class ConnectBody(_Body):
    """`POST /devices/connect` (ADR-021 section 1): the host and port are checked by
    `devices.connect_refusal` before `adb` runs."""

    host: str
    port: int


class MarkDoneBody(_Body):
    """`POST /runs/{id}/mark-done` (ADR-033): the answer to "Mark the idea done in the ideas
    repo"."""

    decision: Literal["approve", "decline"]


MARK_DONE_BY = "person"
"""`by` of a mark-done answer through the API."""


class InstallBody(_Body):
    """`POST /runs/{id}/install` (ADR-021 section 1): a serial from the last listing."""

    device: str
    replace: bool = False


class IconModelBody(_Body):
    """`PUT /settings/icon-model` (ADR-021 section 4): empty means the default."""

    model: str = Field(default="", max_length=200)


class IconBody(_Body):
    """`POST /runs/{id}/icon`: optionally another image model from the server's list."""

    model: str | None = Field(default=None, max_length=200)


class IconsApi(Protocol):
    """What the icon routes need: `runner.Engine` has it. Refusals are
    `IconRefusedError` (409 with its fixed reason) and `SettingsError` (422)."""

    def icon_models(self) -> dict[str, Any]: ...

    def put_icon_model(self, model: str) -> dict[str, Any]: ...

    def redraw_icon(self, run_id: str, model: str | None = None) -> dict[str, Any]: ...


def _icons_of(engine: object) -> IconsApi | None:
    """The engine when it has the icon methods; None for a test fake (404)."""
    if all(hasattr(engine, a) for a in ("icon_models", "put_icon_model", "redraw_icon")):
        return cast(IconsApi, engine)
    return None


class DevicesApi(Protocol):
    """What the device routes need: `devices.DeviceService` implements it. Refusals are
    `DeviceRefusedError` (409 with its fixed reason)."""

    def devices(self) -> dict[str, Any]: ...

    def connect(self, host: str, port: int) -> dict[str, Any]: ...

    def install(
        self, run_id: str, device_id: str, replace: bool = False, by: str = ...
    ) -> dict[str, Any]: ...


def _devices_of(engine: object) -> DevicesApi | None:
    """A `devices.DeviceService` over an engine with settings, a record and state (the
    real `runner.Engine`); None for a test fake (the device routes then answer 404)."""
    if not all(hasattr(engine, a) for a in ("settings", "record", "state", "view")):
        return None
    from app_factory import devices as devices_mod  # imports the runner: kept lazy

    return devices_mod.DeviceService(engine)


class PitchApi(Protocol):
    """What the pitch routes need: `pitch.PitchService` implements it (ADR-026 section 3).
    Refusals are `PitchRefusedError` (409 `{"detail": reason}`)."""

    def status(self, app_id: str) -> dict[str, Any]: ...

    def start(self, app_id: str) -> dict[str, Any]: ...

    def opened(self, app_id: str) -> dict[str, Any]: ...

    def read(self, app_id: str, name: str) -> bytes | None: ...


def _pitch_of(engine: object) -> PitchApi | None:
    """A `pitch.PitchService` over the real `runner.Engine`; None for a test fake (the
    pitch routes then answer 404)."""
    if not all(hasattr(engine, a) for a in ("settings", "record", "state", "ctx", "models")):
        return None
    from app_factory import pitch as pitch_mod  # imports nodes and the models: kept lazy

    return pitch_mod.PitchService(engine)


DECISION_BY = "api"
"""`by` passed to `EngineApi.decide_rule` for decisions given through the API."""

_KNOWN_FIELDS = frozenset(
    {
        *rulebook.Rule.model_fields,
        *(f.alias for f in rulebook.RuleSource.model_fields.values() if f.alias),
        *rulebook.RuleSource.model_fields,
        *StartBody.model_fields,
        *AnswerBody.model_fields,
        *DecisionBody.model_fields,
        *NewRuleBody.model_fields,
        *ModelSettingsBody.model_fields,
        *StageModelsBody.model_fields,
        *ConnectBody.model_fields,
        *InstallBody.model_fields,
        *IconBody.model_fields,
        "body",
        "query",
        "path",
        "header",
        "rule_id",
        "run_id",
        "after",
        "until_seq",
        "last-event-id",
        "rule",
        "idea_id",
        *FollowUpBody.model_fields,
        "app_id",
        "request_id",
    }
)
"""Names an error body may carry. Any other name (a key the client sent) is shown as
`fields`, so an error never echoes the input, keys included."""


def _name(part: object) -> str:
    if isinstance(part, int):
        return str(part)
    return str(part) if str(part) in _KNOWN_FIELDS else "fields"


IDEAS_BY = "person"
"""`started_by` of a run started from an idea through the API (auto-start uses "auto")."""

ANSWER_BY = "api"
"""`by` passed to `EngineApi.answer_background` for answers given through the API."""


def _error(status: int, error: str, **extra: Any) -> JSONResponse:
    return JSONResponse(status_code=status, content={"detail": {"error": error, **extra}})


# --- the screenshot (ADR-019 section 12) ---

SCREENSHOT_RUN_ID = re.compile(r"r-\d{8}-[0-9a-f]{6}")
"""A run id the screenshot route accepts (`runner.new_run_id`'s form); anything else is
404 before any path is made from it."""
SCREENSHOT_ROUND = re.compile(r"[0-9]")
"""A round the screenshot route accepts: one digit, 0 to 9."""
SCREENSHOT_MAX_BYTES = 10 * 1024 * 1024
"""The largest screenshot served (the checks write at most 10 MB, ADR-019 section 8.3)."""


def _artifacts_of(engine: object) -> Path | None:
    """The engine's artifacts folder (`runner.Engine.settings.artifacts_dir`), or None for an
    engine without settings (a test fake): every screenshot is then 404."""
    folder = getattr(getattr(engine, "settings", None), "artifacts_dir", None)
    return folder if isinstance(folder, Path) else None


def read_screenshot(artifacts: Path | None, run_id: str, round_: str | None) -> bytes | None:
    """The bytes of `<artifacts>/<run_id>/screenshot-r<round>.png`, or None: for a run id or
    round of the wrong form, a run folder that is a symlink (to a sibling run, a loop or
    anywhere) or not a folder, and a file that is missing, a symlink, hard-linked, not a
    regular file, or over 10 MB.

    Review F1/F6: the artifacts root is opened as a directory descriptor, the run folder
    relative to it and the screenshot relative to the run folder, each with `O_NOFOLLOW`,
    so a folder swapped for a link between a check and the open is never followed and no
    path is resolved (a loop raised `RuntimeError`, a 500)."""
    if artifacts is None or not SCREENSHOT_RUN_ID.fullmatch(run_id):
        return None
    if round_ is None or not SCREENSHOT_ROUND.fullmatch(round_):
        return None
    folder_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC
    held: list[int] = []
    try:
        # the root itself may be a link (a data folder on another disk); below it, nothing
        held.append(os.open(artifacts, folder_flags))
        held.append(os.open(run_id, folder_flags | os.O_NOFOLLOW, dir_fd=held[-1]))
        name = f"screenshot-r{round_}.png"
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
        held.append(os.open(name, flags, dir_fd=held[-1]))
        info = os.fstat(held[-1])
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            return None
        if info.st_size > SCREENSHOT_MAX_BYTES:
            return None
        with os.fdopen(held[-1], "rb", closefd=False) as handle:
            data = handle.read(SCREENSHOT_MAX_BYTES + 1)
    except (OSError, ValueError):
        return None
    finally:
        for fd in held:
            os.close(fd)
    return data if len(data) <= SCREENSHOT_MAX_BYTES else None


ICON_MAX_BYTES = 4 * 1024 * 1024
"""The largest icon served (`icons.PNG_MAX_BYTES`: a larger one is never kept)."""


def read_icon(artifacts: Path | None, run_id: str) -> bytes | None:
    """The bytes of `<artifacts>/<run_id>/icon/icon.png`, or None, by the screenshot
    route's rules (ADR-021 section 4): a run id of the wrong form, any part a link or not
    what it should be, a hard-linked file or one over 4 MB is None. Each part is opened
    relative to the one above with `O_NOFOLLOW`."""
    if artifacts is None or not SCREENSHOT_RUN_ID.fullmatch(run_id):
        return None
    folder_flags = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC
    held: list[int] = []
    try:
        held.append(os.open(artifacts, folder_flags))
        held.append(os.open(run_id, folder_flags | os.O_NOFOLLOW, dir_fd=held[-1]))
        held.append(os.open("icon", folder_flags | os.O_NOFOLLOW, dir_fd=held[-1]))
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
        held.append(os.open("icon.png", flags, dir_fd=held[-1]))
        info = os.fstat(held[-1])
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            return None
        if info.st_size > ICON_MAX_BYTES:
            return None
        with os.fdopen(held[-1], "rb", closefd=False) as handle:
            data = handle.read(ICON_MAX_BYTES + 1)
    except (OSError, ValueError):
        return None
    finally:
        for fd in held:
            os.close(fd)
    return data if len(data) <= ICON_MAX_BYTES else None


def _resume_point(after: int | None, last_event_id: str | None) -> int:
    """`after` wins; else a numeric `Last-Event-ID`; else 0."""
    if after is not None:
        return after
    if last_event_id is not None and last_event_id.strip().isdigit():
        return int(last_event_id.strip())
    return 0


def create_app(
    engine: types.EngineApi,
    events: EventSource,
    token: str,
    graph: types.GraphDescription,
    *,
    poll_seconds: float = 0.25,
    mode: str = "scripted",
    ideas: IdeasApi | None = None,
    ideas_interval: float | None = None,
    artifacts_dir: Path | None = None,
    devices: DevicesApi | None = None,
    setup: setup_check.SetupService | None = None,
    board: board_mod.Board | None = None,
) -> FastAPI:
    """The local API. Every route needs `Authorization: Bearer <token>`. `mode` is the
    engine's model mode (`scripted` or `live`), served by `GET /info` for the desktop's
    banner. `ideas` (ADR-007): the ideas service; when it is enabled the app's lifespan
    polls it every `ideas_interval` seconds (default its `poll_seconds`).
    `artifacts_dir`: where the screenshot route reads from; default the engine's own
    (`engine.settings.artifacts_dir`). `devices`: the device routes' service (ADR-021
    section 1); default one over the engine. `setup`: the setup checklist (ADR-023 section
    1); default one over the engine with the real probes, which the lifespan starts.
    `board`: the live board (M34, ADR-031); default one over the engine's
    `settings.board_script`."""
    artifacts = artifacts_dir if artifacts_dir is not None else _artifacts_of(engine)
    device_service = devices if devices is not None else _devices_of(engine)
    icon_service = _icons_of(engine)
    pitch_service = _pitch_of(engine)
    setup_service = setup if setup is not None else setup_check.service_for(engine)
    started_at = datetime.now(UTC)  # the `since` of the dashboard's setup items (M23)
    board_service = board if board is not None else board_mod.board_of(engine)

    @contextlib.asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        task: asyncio.Task[None] | None = None
        if setup_service is not None:  # the probes run in the background (ADR-023)
            setup_service.start()
        if ideas is not None and ideas.enabled:
            interval = ideas.poll_seconds if ideas_interval is None else ideas_interval
            try:  # at server start: runs whose process died before their first step
                await run_in_threadpool(ideas.recover)
            except Exception as exc:
                log.warning("ideas recovery failed: %s", type(exc).__name__)
            task = asyncio.create_task(poll_ideas_forever(ideas, interval))
        try:
            yield
        finally:
            if setup_service is not None:
                setup_service.stop()
            if task is not None:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task

    # No docs or openapi routes. The token is checked by `TokenMiddleware`, outermost,
    # before routing and before any body is read.
    app = FastAPI(
        title="App Factory", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan
    )
    app.add_middleware(TokenMiddleware, token=token)

    @app.exception_handler(RequestValidationError)
    async def _invalid_request(_request: Request, exc: RequestValidationError) -> JSONResponse:
        # Field locations and error types only; never the rejected input.
        fields = [
            {"loc": [_name(p) for p in err.get("loc", ())], "type": str(err.get("type", ""))}
            for err in exc.errors()
        ]
        return _error(422, "invalid request", fields=fields)

    @app.exception_handler(errors.RunNotFoundError)
    async def _not_found(_request: Request, _exc: errors.RunNotFoundError) -> JSONResponse:
        return _error(404, "run not found")

    @app.exception_handler(errors.RunNotWaitingError)
    async def _not_waiting(_request: Request, _exc: errors.RunNotWaitingError) -> JSONResponse:
        return _error(409, "run not waiting")

    @app.exception_handler(errors.RunNotResumableError)
    async def _not_resumable(_request: Request, exc: errors.RunNotResumableError) -> JSONResponse:
        return _error(409, "run not resumable", reason=exc.reason)

    @app.exception_handler(errors.RunBusyError)
    async def _busy(_request: Request, _exc: errors.RunBusyError) -> JSONResponse:
        return _error(409, "run busy")

    @app.exception_handler(errors.AdjustLimitError)
    async def _adjust_limit(_request: Request, _exc: errors.AdjustLimitError) -> JSONResponse:
        return _error(409, "adjust limit reached")

    @app.exception_handler(errors.InvalidAnswerError)
    async def _invalid_answer(_request: Request, exc: errors.InvalidAnswerError) -> JSONResponse:
        return _error(422, "invalid answer", fields=[str(f) for f in exc.fields])

    @app.exception_handler(errors.RuleNotFoundError)
    async def _rule_not_found(_request: Request, _exc: errors.RuleNotFoundError) -> JSONResponse:
        return _error(404, "rule not found")

    @app.exception_handler(errors.RuleStateError)
    async def _rule_state(_request: Request, _exc: errors.RuleStateError) -> JSONResponse:
        return _error(409, "rule state")

    @app.exception_handler(errors.InvalidRuleError)
    async def _invalid_rule(_request: Request, exc: errors.InvalidRuleError) -> JSONResponse:
        fields = sorted({_name(f) for f in exc.fields})
        return _error(422, "invalid rule", fields=fields)

    @app.exception_handler(errors.SettingsError)
    async def _invalid_settings(_request: Request, exc: errors.SettingsError) -> JSONResponse:
        # The fields are the engine's own names (API fields or variables), never values.
        return _error(422, "invalid settings", fields=[str(f) for f in exc.fields])

    @app.exception_handler(errors.ScriptedModeError)
    async def _scripted(_request: Request, _exc: errors.ScriptedModeError) -> JSONResponse:
        return _error(409, "scripted mode")

    @app.exception_handler(errors.DeviceRefusedError)
    async def _device_refused(_request: Request, exc: errors.DeviceRefusedError) -> JSONResponse:
        # One of `devices`' fixed reasons, never the request's values.
        return _error(409, exc.reason)

    @app.exception_handler(errors.IconRefusedError)
    async def _icon_refused(_request: Request, exc: errors.IconRefusedError) -> JSONResponse:
        # One of `icons`' fixed reasons or a cap reason, never the request's values.
        return _error(409, exc.reason)

    @app.exception_handler(errors.IconsOffError)
    async def _icons_off(_request: Request, _exc: errors.IconsOffError) -> JSONResponse:
        return _error(404, "icons off")

    @app.exception_handler(errors.TooSoonError)
    async def _too_soon(_request: Request, _exc: errors.TooSoonError) -> JSONResponse:
        return _error(429, "too soon")

    # --- ideas from the phone (ADR-007 section 4) ---

    @app.exception_handler(errors.PollBusyError)
    async def _poll_busy(_request: Request, _exc: errors.PollBusyError) -> JSONResponse:
        return _error(409, "poll busy")

    @app.exception_handler(errors.IdeasOffError)
    async def _ideas_off(_request: Request, _exc: errors.IdeasOffError) -> JSONResponse:
        return _error(409, "ideas off")

    @app.exception_handler(errors.IdeaNotFoundError)
    async def _idea_not_found(_request: Request, _exc: errors.IdeaNotFoundError) -> JSONResponse:
        return _error(404, "idea not found")

    @app.exception_handler(errors.IdeaNotStartableError)
    async def _idea_started(_request: Request, _exc: errors.IdeaNotStartableError) -> JSONResponse:
        return _error(409, "idea already started or not pulled")

    # --- apps (ADR-013 section 5): bodies `{"detail": <reason>}` ---

    @app.exception_handler(errors.AppNotFoundError)
    async def _app_not_found(_request: Request, _exc: errors.AppNotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": "app not found"})

    @app.exception_handler(errors.RequestNotFoundError)
    async def _request_not_found(
        _request: Request, _exc: errors.RequestNotFoundError
    ) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": "request not found"})

    @app.exception_handler(errors.FollowUpRefusedError)
    async def _refused(_request: Request, exc: errors.FollowUpRefusedError) -> JSONResponse:
        # The reason is one of the engine's fixed texts, never the request.
        return JSONResponse(status_code=409, content={"detail": exc.reason})

    @app.exception_handler(errors.MarkDoneRefusedError)
    async def _mark_done_refused(
        _request: Request, exc: errors.MarkDoneRefusedError
    ) -> JSONResponse:
        return _error(409, exc.reason)  # one of `mark_done`'s fixed reasons

    @app.exception_handler(errors.PitchRefusedError)
    async def _pitch_refused(_request: Request, exc: errors.PitchRefusedError) -> JSONResponse:
        # One of `pitch`'s fixed reasons, never the request.
        return JSONResponse(status_code=409, content={"detail": exc.reason})

    @app.get("/apps")
    def list_apps() -> list[dict[str, Any]]:
        return engine.apps()

    @app.get("/apps/{app_id}")
    def get_app(app_id: AppId) -> dict[str, Any]:
        return engine.app(app_id)

    @app.post("/apps/{app_id}/runs", status_code=202)
    def start_follow_up(app_id: AppId, body: FollowUpBody) -> dict[str, str]:
        run_id = engine.start_follow_up(app_id, body.request, body.kind, background=True)
        return {"run_id": run_id}

    # --- ADR-026 section 3: the app's pitch ---

    def _pitch() -> PitchApi:
        if pitch_service is None:
            raise errors.AppNotFoundError("pitch off")
        return pitch_service

    @app.post("/apps/{app_id}/pitch", status_code=202)
    def start_pitch(app_id: AppId) -> dict[str, Any]:
        return _pitch().start(app_id)

    @app.get("/apps/{app_id}/pitch")
    def get_pitch(app_id: AppId) -> dict[str, Any]:
        return _pitch().status(app_id)

    @app.post("/apps/{app_id}/pitch/opened")
    def pitch_opened(app_id: AppId) -> dict[str, Any]:
        return _pitch().opened(app_id)

    @app.get("/apps/{app_id}/pitch.pdf")
    def get_pitch_pdf(app_id: AppId) -> Response:
        # as the icon route: anything but the ready pitch's regular file is 404
        data = _pitch().read(app_id, "pitch.pdf")
        if data is None:
            return JSONResponse(status_code=404, content={"detail": "pitch not found"})
        return Response(content=data, media_type="application/pdf")

    @app.get("/apps/{app_id}/pitch/pages/{page}.png")
    def get_pitch_page(app_id: AppId, page: str) -> Response:
        data = _pitch().read(app_id, f"page{page}.png") if page in ("1", "2") else None
        if data is None:
            return JSONResponse(status_code=404, content={"detail": "pitch not found"})
        return Response(content=data, media_type="image/png")

    @app.post("/apps/{app_id}/requests/{request_id}/start", status_code=202)
    def start_request(app_id: AppId, request_id: RequestId) -> dict[str, str]:
        run_id = engine.start_request(app_id, request_id, by=REQUESTS_BY, background=True)
        return {"run_id": run_id}

    # --- M23 (ADR-026): the dashboard, from the record only ---

    @app.get("/outstanding")
    def get_outstanding() -> Response:
        if not dashboard.available(engine):  # a test fake
            return _error(404, "dashboard not found")
        return JSONResponse(
            dashboard.outstanding(engine, setup=setup_service, setup_since=started_at)
        )

    @app.get("/metrics")
    def get_metrics() -> Response:
        if not dashboard.available(engine):
            return _error(404, "dashboard not found")
        return JSONResponse(dashboard.metrics(engine))

    @app.get("/board")
    def get_board() -> Response:
        # M34 E2 (ADR-031): the script's JSON passed through as data (hard rule 6).
        try:
            return JSONResponse(board_service.read())
        except board_mod.BoardNotSetUp:
            return _error(404, board_mod.NOT_SET_UP)
        except board_mod.BoardFailed as exc:
            return _error(502, str(exc))

    @app.get("/ideas")
    def get_ideas() -> dict[str, Any]:
        return dict(IDEAS_OFF) if ideas is None else ideas.status()

    @app.post("/ideas/poll")
    def poll_ideas() -> dict[str, Any]:
        if ideas is None:
            raise errors.IdeasOffError("ideas off")
        return ideas.poll()

    @app.post("/ideas/{idea_id}/start", status_code=202)
    def start_idea(idea_id: IdeaId) -> dict[str, str]:
        if ideas is None:
            raise errors.IdeaNotFoundError(idea_id)
        return {"run_id": ideas.start(idea_id, by=IDEAS_BY)}

    # --- end of ideas ---

    @app.get("/info")
    def get_info() -> dict[str, Any]:
        return {
            "mode": mode,
            "version": VERSION,
            "rule_problems": engine.rule_problems(),
            **engine.server_info(),
        }

    @app.get("/setup")
    def get_setup() -> Response:
        # ADR-023 section 1: from the record, the settings and the cached probes; no model
        # call, no program. 404 for an engine without settings (a test fake).
        if setup_service is None:
            return _error(404, "setup not found")
        return JSONResponse(setup_service.answer())

    @app.get("/settings/models")
    def get_model_settings() -> dict[str, Any]:
        return engine.model_settings()

    @app.put("/settings/models")
    def put_model_settings(body: ModelSettingsBody) -> dict[str, Any]:
        return engine.put_model_settings(body.model_dump())

    @app.delete("/settings/models")
    def delete_model_settings() -> dict[str, Any]:
        return engine.delete_model_settings()

    @app.post("/settings/models/test")
    def test_model_settings() -> dict[str, Any]:
        return engine.test_model_settings()

    # --- ADR-018: a model per stage, the trust number, the trace ---

    @app.get("/settings/stages")
    def get_stage_models() -> dict[str, Any]:
        return engine.stage_models()

    @app.put("/settings/stages")
    def put_stage_models(body: StageModelsBody) -> dict[str, Any]:
        return engine.put_stage_models(body.model_dump())

    @app.get("/trust")
    def get_trust() -> dict[str, Any]:
        return engine.trust()

    @app.get("/runs/{run_id}/trace")
    def get_trace(run_id: str) -> dict[str, Any]:
        return engine.trace(run_id)

    @app.get("/runs/{run_id}/screenshot")
    def get_screenshot(run_id: str, round: Annotated[str | None, Query()] = None) -> Response:
        # ADR-019 section 12: anything but the named regular file is 404, never a 422.
        data = read_screenshot(artifacts, run_id, round)
        if data is None:
            return _error(404, "screenshot not found")
        return Response(content=data, media_type="image/png")

    # --- ADR-021 section 4: the app's icon ---

    def _icons() -> IconsApi:
        if icon_service is None:
            raise errors.IconsOffError()
        return icon_service

    @app.get("/settings/icon-models")
    def get_icon_models() -> dict[str, Any]:
        return _icons().icon_models()

    @app.put("/settings/icon-model")
    def put_icon_model(body: IconModelBody) -> dict[str, Any]:
        return _icons().put_icon_model(body.model)

    @app.post("/runs/{run_id}/icon")
    def redraw_icon(run_id: str, body: IconBody) -> dict[str, Any]:
        return _icons().redraw_icon(run_id, body.model)

    @app.get("/runs/{run_id}/icon")
    def get_icon(run_id: str) -> Response:
        # as the screenshot route: anything but the named regular file is 404
        data = read_icon(artifacts, run_id)
        if data is None:
            return _error(404, "icon not found")
        return Response(content=data, media_type="image/png")

    # --- ADR-021 section 1: try it on a device ---

    def _devices() -> DevicesApi:
        if device_service is None:
            raise errors.DeviceRefusedError("devices off")
        return device_service

    @app.get("/devices")
    def list_devices() -> dict[str, Any]:
        return _devices().devices()

    @app.post("/devices/connect")
    def connect_device(body: ConnectBody) -> dict[str, Any]:
        return _devices().connect(body.host, body.port)

    @app.post("/runs/{run_id}/install")
    def install_run(run_id: str, body: InstallBody) -> dict[str, Any]:
        # `by` is `devices.INSTALL_BY`
        return _devices().install(run_id, body.device, body.replace)

    # --- ADR-033: mark the idea done in the ideas repo, after its own approval ---

    def _mark_done_engine() -> Any:
        if not hasattr(engine, "answer_mark_done"):  # a test fake
            raise errors.RunNotFoundError("mark done off")
        return engine

    @app.get("/runs/{run_id}/mark-done")
    def get_mark_done(run_id: str) -> dict[str, Any]:
        return cast(dict[str, Any], _mark_done_engine().mark_done_status(run_id))

    @app.post("/runs/{run_id}/mark-done")
    def answer_mark_done(run_id: str, body: MarkDoneBody) -> dict[str, Any]:
        # synchronous: the write has its own deadline (`mark_done.SECONDS`)
        found = _mark_done_engine().answer_mark_done(run_id, body.decision, MARK_DONE_BY)
        return cast(dict[str, Any], found)

    @app.get("/graph")
    def get_graph() -> dict[str, Any]:
        return graph.model_dump(mode="json")

    @app.get("/runs")
    def list_runs(discarded: Annotated[bool, Query()] = False) -> list[dict[str, Any]]:
        # M60 B1: a deleted run is left out unless asked for (`?discarded=true`).
        return [
            r.model_dump(mode="json") for r in engine.runs() if discarded or r.status != "discarded"
        ]

    @app.post("/runs", status_code=202)
    def start_run(body: StartBody) -> dict[str, str]:
        return {"run_id": engine.start_background(body.idea)}

    @app.get("/runs/{run_id}")
    def get_run(run_id: str) -> dict[str, Any]:
        return engine.view(run_id).model_dump(mode="json")

    @app.post("/runs/{run_id}/answer", status_code=202)
    def answer_run(run_id: str, body: AnswerBody) -> dict[str, str]:
        engine.answer_background(run_id, body.kind, body.answer, ANSWER_BY)
        return {"run_id": run_id}

    @app.post("/runs/{run_id}/recheck")
    def recheck_run(run_id: str) -> dict[str, Any]:
        """Review F3: the pending spec approval's targets and builders asked again."""
        return engine.recheck(run_id).model_dump(mode="json")

    @app.post("/runs/{run_id}/resume", status_code=202)
    def resume_run(run_id: str, body: ResumeBody | None = None) -> dict[str, str]:
        # M60 B1: a stopped run restarts at its stopped stage; `raise_cap` raises the cap
        # that stopped it first (the person's choice, never a model's).
        b = body or ResumeBody()
        engine.resume_background(run_id, raise_cap=b.raise_cap, cap=b.cap, stage_rows=b.stage_rows)
        return {"run_id": run_id}

    @app.post("/runs/{run_id}/discard")
    def discard_run(run_id: str) -> dict[str, Any]:
        """M60 B1: the run becomes `discarded`; nothing is erased."""
        return engine.discard(run_id).model_dump(mode="json")

    # Search (M26, ADR-027 section 2): the query is data, cut to 200 characters by the
    # engine and split into plain words; read only but for the rule-vector cache.
    @app.get("/search/apps")
    def search_apps(q: Annotated[str, Query()] = "") -> dict[str, Any]:
        return engine.search_apps(q)

    @app.get("/search/rules")
    def search_rules(
        q: Annotated[str, Query()] = "", status: Annotated[str | None, Query()] = None
    ) -> dict[str, Any]:
        return engine.search_rules(q, status)

    @app.get("/rules")
    def list_rules(status: Annotated[str | None, Query()] = None) -> dict[str, Any]:
        return {"rules": engine.rules(status)}

    @app.get("/rules/{rule_id}")
    def get_rule(rule_id: RuleId) -> dict[str, Any]:
        return engine.rule(rule_id)

    @app.post("/rules", status_code=201)
    def create_rule(body: NewRuleBody) -> dict[str, Any]:
        # M37 B3: only the form's fields reach the engine; it sets the id, status and source.
        return engine.create_rule(body.model_dump(), by=DECISION_BY)

    @app.post("/rules/{rule_id}/decision")
    def decide_rule(rule_id: RuleId, body: DecisionBody) -> dict[str, Any]:
        return engine.decide_rule(
            rule_id, body.decision, by=DECISION_BY, reason=body.reason, fields=body.fields
        )

    @app.get("/events", response_class=EventSourceResponse)
    async def stream_events(
        after: Annotated[int | None, Query(ge=0)] = None,
        run_id: Annotated[str | None, Query()] = None,
        until_seq: Annotated[int | None, Query(ge=0)] = None,
        last_event_id: Annotated[str | None, Header()] = None,
    ) -> AsyncIterator[ServerSentEvent]:
        last = _resume_point(after, last_event_id)
        while until_seq is None or last < until_seq:
            batch = await run_in_threadpool(events.events_after, last, run_id, EVENTS_LIMIT)
            for ev in batch:
                if ev.seq <= last:
                    continue
                last = ev.seq
                yield ServerSentEvent(raw_data=ev.model_dump_json(), event=ev.type, id=str(ev.seq))
                if until_seq is not None and last >= until_seq:
                    return
            if len(batch) < EVENTS_LIMIT:
                await asyncio.sleep(poll_seconds)

    return app
