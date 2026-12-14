"""M18 task 4 (ADR-021 section 4): a fake model server for the icon (`/models`, the chat
shape and `/images/generations`), PNG makers and a phone engine with an icon source.

The server is an `httpx.MockTransport` behind the pinned client: nothing reaches the
network. Every request is noted; a request to any path the server does not know (a `url`
in a reply being fetched, say) fails the test.
"""

import base64
import dataclasses
import json
import struct
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from app_factory import icons
from app_factory.config import ModelServer, Settings, validate_model_server
from app_factory.plugs import CheckRequest, ScriptedFlutterKit
from app_factory.runner import Engine
from outside_fakes import PHONE_IDEA, oc_phone_success, phone_approve, settings_for, stand_in

LOCAL = validate_model_server("custom", "http://127.0.0.1:8099/v1", "m-build", "m-light")
REMOTE = validate_model_server("custom", "https://models.example.net/v1", "m-build", "m-light")
OPENROUTER = validate_model_server(
    "openrouter", "https://openrouter.ai/api/v1", "m-build", "m-light"
)

GPT = "openai/gpt-image-2"
GROK = "x-ai/grok-imagine-image"
MODELS: list[dict[str, Any]] = [
    {"id": "anthropic/claude-haiku-5.5", "architecture": {"output_modalities": ["text"]}},
    {"id": GROK, "architecture": {"output_modalities": ["image"]}},
    {"id": "qwen/qwen3-coder", "architecture": {"output_modalities": ["text"]}},
    {"id": GPT, "architecture": {"output_modalities": ["image", "text"]}},
    {"id": "flux/one", "output_modalities": ["image"]},
]
"""Like Jan's server on 8 December: two image models among text ones, plus one that names
its modalities at the top level."""


# --- PNGs ---


def _chunk(kind: bytes, data: bytes) -> bytes:
    body = kind + data
    return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))


def png(
    size: int = 1024,
    *,
    height: int | None = None,
    corner: tuple[int, ...] = (18, 52, 86),
    fill: tuple[int, ...] | None = None,
    ctype: int = 2,
    depth: int = 8,
    interlace: int = 0,
    palette: bool = True,
    extra: bytes = b"",
) -> bytes:
    """A PNG `size` wide (and `height` high, default square). The top-left pixel is
    `corner`, every other pixel `fill` (default a grey). `ctype` 2 (RGB), 6 (RGBA) or 3
    (palette: index 1 for the corner, 0 elsewhere, with a `PLTE` unless `palette` is
    False). Filter type 1 on the first row, so the reader must unfilter it."""
    h = size if height is None else height
    width = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[ctype]
    if ctype == 3:
        first, rest = bytes([1]), bytes([0])
    else:
        rest = bytes(fill or (200, 200, 200, 255)[:width])
        first = bytes(corner[:width])
    rows = bytearray()
    # first row with the Sub filter: each byte minus the byte one pixel to the left
    line = first + rest * (size - 1)
    sub = bytearray(line)
    for i in range(len(line) - 1, width - 1, -1):
        sub[i] = (line[i] - line[i - width]) & 255
    rows += b"\x01" + sub
    other = b"\x00" + rest * size
    rows += other * (h - 1)
    header = struct.pack(">IIBBBBB", size, h, depth, ctype, 0, 0, interlace)
    out = b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", header)
    if ctype == 3 and palette:
        out += _chunk(b"PLTE", bytes((200, 200, 200)) + bytes(corner[:3]))
    out += extra
    out += _chunk(b"IDAT", zlib.compress(bytes(rows), 1))
    return out + _chunk(b"IEND", b"")


ICON = png(1024)
"""A good icon: 1024 px RGB, top-left #123456."""
JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 2000


def data_url(data: bytes, mime: str = "image/png") -> str:
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


# --- the server ---


def chat_reply(
    url: str | None = None, *, cost: float | None = None, images: bool = True
) -> dict[str, Any]:
    usage: dict[str, Any] = {"prompt_tokens": 120, "completion_tokens": 4000}
    if cost is not None:
        usage["cost"] = cost
    message: dict[str, Any] = {"role": "assistant", "content": ""}
    if images:
        message["images"] = [
            {"type": "image_url", "image_url": {"url": url if url is not None else data_url(ICON)}}
        ]
    return {"id": "gen-1", "choices": [{"message": message}], "usage": usage}


def images_reply(data: bytes | None = None, *, url: str | None = None) -> dict[str, Any]:
    item: dict[str, Any] = {}
    if url is not None:
        item["url"] = url
    else:
        item["b64_json"] = base64.b64encode(ICON if data is None else data).decode()
    return {"created": 1, "data": [item]}


Handler = Callable[[httpx.Request], httpx.Response]


@dataclasses.dataclass
class FakeServer:
    """A model server: `models` for `GET /models` (a status instead with `models_status`),
    `chat` and `images` answer the two image routes. Unknown paths fail the test."""

    models: list[dict[str, Any]] = dataclasses.field(default_factory=lambda: list(MODELS))
    models_status: int = 200
    chat: Handler | None = None
    images: Handler | None = None
    seen: list[httpx.Request] = dataclasses.field(default_factory=list)
    unexpected: list[str] = dataclasses.field(default_factory=list)

    def __post_init__(self) -> None:
        if self.chat is None:
            self.chat = lambda r: httpx.Response(200, json=chat_reply())
        if self.images is None:
            self.images = lambda r: httpx.Response(200, json=images_reply())

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        path = request.url.path
        if request.method == "GET" and path.endswith("/models"):
            if self.models_status != 200:
                return httpx.Response(self.models_status, json={"error": "no"})
            return httpx.Response(200, json={"data": self.models})
        if request.method == "POST" and path.endswith("/chat/completions"):
            assert self.chat is not None
            return self.chat(request)
        if request.method == "POST" and path.endswith("/images/generations"):
            assert self.images is not None
            return self.images(request)
        self.unexpected.append(f"{request.method} {request.url}")
        raise AssertionError(f"unexpected request: {request.method} {path}")

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def paths(self) -> list[str]:
        return [f"{r.method} {r.url.path}" for r in self.seen]

    def bodies(self, path_end: str) -> list[dict[str, Any]]:
        return [json.loads(r.content) for r in self.seen if r.url.path.endswith(path_end)]


def source(
    server: FakeServer, env_file: Path, model_server: ModelServer = LOCAL
) -> icons.LiveIconSource:
    """The live icon source on the fake server, for every run whatever it stored."""
    return icons.LiveIconSource(env_file, transport=server.transport(), server=model_server)


# --- a phone engine with an icon source ---


class IconKit(ScriptedFlutterKit):
    """The scripted kit whose full check and icon build keep an APK (as the live kit's
    build does), with the icon build's bytes its own. `icon_fails` fails the icon build."""

    icon_fails: bool = False
    icon_builds: int = 0

    def check(self, req: CheckRequest) -> dict[str, Any]:
        from apk_fake import LEGACY, fake_apk
        from app_factory import devices

        result = super().check(req)
        if req.only is None:
            built = req.artifacts / "built.apk"
            built.parent.mkdir(parents=True, exist_ok=True)
            built.write_bytes(fake_apk(req.application_id or LEGACY, b"CHECKS-APK"))
            sha = devices.keep_apk(built, req.artifacts, "x86_64")
            built.unlink()
            result["apk"] = {"sha256": sha, "bytes": 10}
        return result

    def icon_build(self, req: CheckRequest) -> dict[str, Any]:
        from app_factory import devices

        self.icon_builds += 1
        self.calls.append(("icon_build", req.workspace))
        before = devices.kept_apk(req.artifacts, "x86_64")
        if self.icon_fails:
            return {"passed": False, "detail": "failed", "apk": None}
        built = req.artifacts / "built.apk"
        built.write_bytes(b"ICON-APK-%d" % self.icon_builds)
        sha = devices.keep_apk(built, req.artifacts, "x86_64")
        built.unlink()
        assert before is not None
        return {"passed": True, "detail": "", "apk": {"sha256": sha, "bytes": 10}}


def icon_engine(
    settings: Settings, src: Any, kit: ScriptedFlutterKit | None = None, *, opencode: Path
) -> Engine:
    """A scripted engine on the `flutter` scenario, with `kit` and the icon source `src`."""
    from app_factory import scenarios

    settings = dataclasses.replace(
        settings, opencode_bin=str(opencode), claude_code_bin=str(opencode)
    )
    sc = scenarios.load("flutter", settings.data_dir)
    plugs = dataclasses.replace(sc.plugs, flutter=kit or IconKit())
    return Engine(settings, plugs=plugs, models=sc.models, icons=src)


@dataclasses.dataclass
class Phone:
    engine: Engine
    run_id: str
    server: FakeServer
    settings: Any
    program: Path
    env_file: Path

    @property
    def values(self) -> dict[str, Any]:
        return dict(self.engine.state(self.run_id).values)

    @property
    def ws(self) -> Path:
        return Path(self.values["workspace"])

    @property
    def artifacts(self) -> Path:
        return self.settings.artifacts_dir / self.run_id

    def stages(self) -> list[tuple[str, int]]:
        return [(s.stage, s.round) for s in self.engine.record.stages(self.run_id)]

    def draws(self) -> int:
        return sum(
            1 for p in self.server.paths() if p.endswith(("/chat/completions", "/generations"))
        )

    def icon_events(self) -> list[dict[str, Any]]:
        return [e.data for e in self.engine.record.events_after(0, self.run_id) if e.type == "icon"]


def phone_with_icon(
    tmp_path: Path,
    server: FakeServer | None = None,
    kit: Any = None,
    plan: list[list[list[Any]]] | None = None,
    approve: bool = True,
) -> Phone:
    fake = stand_in(tmp_path / "outside-bin", plan or [oc_phone_success()])
    settings = settings_for(tmp_path, fake.program)
    env_file = tmp_path / "keys.env"
    env_file.write_text("")
    srv = server or FakeServer()
    engine = icon_engine(settings, source(srv, env_file), kit, opencode=fake.program)
    run_id = engine.start(PHONE_IDEA)
    p = Phone(engine, run_id, srv, settings, fake.program, env_file)
    if approve:
        view = engine.answer(run_id, "spec", phone_approve(), "t")
        assert view.waiting_for == "result", view.summary.stop_reason
    return p
