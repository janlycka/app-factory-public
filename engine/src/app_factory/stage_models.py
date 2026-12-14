"""A model per stage (ADR-018 section 3): cheap, balanced or best for shape, build, review and
learn, mapped onto the two models a server has (assumption A4).

| Tier | Slot asked for |
| --- | --- |
| `cheap` | `light` |
| `balanced` | the slot the stage asks for today |
| `best` | `builder` |

Stored in `<data>/stage-models.json` (exactly the four keys, at most 4 KB, mode 0600,
written atomically). No file: every stage `balanced`. A bad file raises `SettingsError`.
A run fixes its tiers when it starts (`runs.stage_tiers`, NULL when every stage is
`balanced`); `nodes._models` wraps the run's provider with `tiered`, which only picks the
slot: every call still goes through `models.invoke_*` (hard rule 7).
"""

import json
import os
from collections.abc import Mapping
from typing import Any, Literal, cast

from langchain_core.language_models import BaseChatModel

from app_factory import config
from app_factory.config import Settings
from app_factory.errors import SettingsError
from app_factory.models import ModelProvider
from app_factory.types import ModelSlot

Stage = Literal["shape", "build", "review", "learn"]
Tier = Literal["cheap", "balanced", "best"]
STAGES: tuple[Stage, ...] = ("shape", "build", "review", "learn")
TIERS: tuple[Tier, ...] = ("cheap", "balanced", "best")
DEFAULT: Tier = "balanced"
MAX_BYTES = 4096
FILE_FIELD = "stage_models"
"""The field a `SettingsError` names for a file that does not parse."""

ASKED: Mapping[str, ModelSlot] = {
    "shape": "light",
    "build": "builder",
    "review": "light",
    "learn": "light",
}
"""The slot each stage asks for today (`balanced`)."""


def defaults() -> dict[str, str]:
    return {s: DEFAULT for s in STAGES}


def validate(data: Any) -> dict[str, str]:
    """Exactly the four stages, each a tier; `SettingsError` names the missing, extra or
    bad keys (never a value), or `stage_models` when it is not an object."""
    if not isinstance(data, dict):
        raise SettingsError([FILE_FIELD])
    missing = [s for s in STAGES if s not in data]
    extra = sorted(str(k) for k in data if k not in STAGES)
    bad = [s for s in STAGES if s in data and data[s] not in TIERS]
    if missing or bad or extra:
        # an extra key is named by the file field: its name is the file's content
        raise SettingsError(missing + bad + ([FILE_FIELD] if extra else []))
    return {s: str(data[s]) for s in STAGES}


def read_path(path: Any) -> tuple[dict[str, str], str]:
    """The tiers in the file at `path` and their source: (`defaults()`, `default`) when
    there is no file, else (the file's, `settings`). `SettingsError` for a bad file."""
    try:
        raw = path.read_bytes()[: MAX_BYTES + 1]
    except FileNotFoundError:
        return defaults(), "default"
    except OSError:
        raise SettingsError([FILE_FIELD]) from None
    try:
        data = json.loads(raw) if len(raw) <= MAX_BYTES else None
    except (ValueError, UnicodeDecodeError):
        data = None
    return validate(data), "settings"


def read(settings: Settings) -> dict[str, str]:
    """The tiers a run started now would use (`SettingsError` for a bad file)."""
    return read_path(settings.stage_models_path)[0]


def stored(tiers: Mapping[str, str]) -> dict[str, str] | None:
    """What a run stores: the tiers, or None when every stage is `balanced`."""
    return None if all(tiers.get(s, DEFAULT) == DEFAULT for s in STAGES) else dict(tiers)


def write(settings: Settings, tiers: Mapping[str, Any]) -> dict[str, str]:
    """Validate and write the file: mode 0600, a temp file renamed over it."""
    valid = validate(dict(tiers))
    path = settings.stage_models_path
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.unlink(missing_ok=True)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.fchmod(fd, 0o600)
        os.write(fd, json.dumps(valid, indent=2).encode())
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp, path)
    return valid


def slot_for(tier: str, asked: ModelSlot) -> ModelSlot:
    if tier == "cheap":
        return "light"
    if tier == "best":
        return "builder"
    return asked


def stage_of(role: str) -> Stage | None:
    """The stage a model role belongs to: `shape`, `overview` (ADR-025) and `layouts` (and
    `layouts:aN`) are shape's, `builder:*` build's, `reviewer:*` review's, `learner`
    learn's; else None."""
    if role in ("shape", "overview", "layouts") or role.startswith("layouts:"):
        return "shape"
    if role.startswith("builder:"):
        return "build"
    if role.startswith("reviewer:"):
        return "review"
    if role == "learner":
        return "learn"
    return None


class TieredProvider:
    """A `ModelProvider` that asks `base` for the slot the run's tier gives the role's
    stage; a role of no stage keeps its slot."""

    def __init__(self, base: ModelProvider, tiers: Mapping[str, str]) -> None:
        self.base = base
        self.tiers = dict(tiers)

    def __call__(self, role: str, slot: ModelSlot) -> BaseChatModel:
        stage = stage_of(role)
        if stage is None:
            return self.base(role, slot)
        return self.base(role, slot_for(self.tiers.get(stage, DEFAULT), slot))


def tiered(base: ModelProvider, tiers: Mapping[str, str] | None) -> ModelProvider:
    """`base` itself when there are no tiers or all are `balanced`; else a `TieredProvider`."""
    if not tiers or stored(tiers) is None:
        return base
    return TieredProvider(base, tiers)


def models_view(settings: Settings) -> dict[str, dict[str, str | None]]:
    """What each tier means per stage: the model id. Live: from the current model server
    (None for each when its settings are invalid); scripted: `scripted-<slot>`."""
    light: str | None
    builder: str | None
    if settings.mode == "live":
        try:
            server, _ = config.current_model_server(settings)
            light, builder = server.light_model, server.builder_model
        except SettingsError:
            light = builder = None
    else:
        light, builder = "scripted-light", "scripted-builder"
    ids = cast(dict[str, str | None], {"light": light, "builder": builder})
    return {s: {t: ids[slot_for(t, ASKED[s])] for t in TIERS} for s in STAGES}


def view(settings: Settings) -> dict[str, Any]:
    """`GET /settings/stages` (ADR-018 section 3.4). `SettingsError` for a bad file."""
    tiers, source = read_path(settings.stage_models_path)
    return {"stages": tiers, "models": models_view(settings), "source": source}
