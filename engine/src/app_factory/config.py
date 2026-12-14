"""Settings from the environment, data paths and the hard rule 9 guards (ADR-002 sections 1, 8).

Paths: the repository root is computed from this file's location
(`engine/src/app_factory/config.py` -> three folders up = the repo root), so the defaults
do not depend on the working directory. `FACTORY_DATA_DIR` (default `<repo>/data`) holds
`factory.sqlite` (the run record), `checkpoints.sqlite`, `workspaces/` and `api-token`.
`FACTORY_ENV_FILE` (default `<repo>/.env`) names the file that holds the engine's keys.
`FACTORY_RULEBOOK_DIR` (default `<data>/rulebook`) holds the rule files (ADR-003 section 2).

The model server (ADR-004): the env file is read by `read_env_file` (no new dependency);
every `FACTORY_*` variable and the four keys (ADR-008 adds `ANTHROPIC_API_KEY`,
`OPENAI_API_KEY`) may come from it, except `FACTORY_DATA_DIR` and
`FACTORY_ENV_FILE`; the process environment wins. The desktop's `<data>/model-settings.json`
(all four fields or none) wins over both. `key_for` is the only place that picks a key.

The guards `child_env`, `check_layout` and `key_for` are called through this module
(`config.child_env(...)`), never imported by name, so a switch-off plugin can patch them.
"""

import dataclasses
import ipaddress
import json
import math
import os
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal, cast
from urllib.parse import urlsplit

from pydantic import SecretStr

from app_factory.caps import Caps
from app_factory.errors import LayoutError, SettingsError

REPO_ROOT = Path(__file__).resolve().parents[3]
"""engine/src/app_factory/config.py -> parents: app_factory, src, engine, <repo root>."""

SECRET_NAMES = frozenset(
    {
        "OPENROUTER_API_KEY",
        "ANTHROPIC_API_KEY",
        "OPENAI_API_KEY",
        "FACTORY_API_TOKEN",
        "GITHUB_TOKEN",
        "GH_TOKEN",
    }
)
SECRET_SUFFIXES = (
    "_API_KEY",
    "_TOKEN",
    "_SECRET",
    "_KEY",
    "_PASSWORD",
    "_CREDENTIALS",
    "_SECRET_ACCESS_KEY",
)
SECRET_PREFIXES = ("AWS_SECRET",)

Mode = Literal["scripted", "live"]
ServerKind = Literal["openrouter", "custom", "anthropic", "openai"]
SERVER_KINDS: tuple[str, ...] = ("openrouter", "custom", "anthropic", "openai")
SettingsSource = Literal["settings", "env"]

OPENROUTER_URL = "https://openrouter.ai/api/v1"
DEFAULT_BUILDER_MODEL = "anthropic/claude-sonnet-5.5"
DEFAULT_LIGHT_MODEL = "anthropic/claude-haiku-5.5"
"""Placeholders until Jan picks the builder model (brief decision 10)."""
OPENROUTER_KEY = "OPENROUTER_API_KEY"
CUSTOM_KEY = "FACTORY_MODEL_API_KEY"

# ADR-008 section 1: two servers with a fixed base URL, each with its own key.
ANTHROPIC_URL = "https://api.anthropic.com"
OPENAI_URL = "https://api.openai.com/v1"
ANTHROPIC_HOST = "api.anthropic.com"
OPENAI_HOST = "api.openai.com"
ANTHROPIC_KEY = "ANTHROPIC_API_KEY"
OPENAI_KEY = "OPENAI_API_KEY"
FIXED_URLS: Mapping[str, str] = {
    "openrouter": OPENROUTER_URL,
    "anthropic": ANTHROPIC_URL,
    "openai": OPENAI_URL,
}
"""The base URL used when `FACTORY_MODEL_BASE_URL` is empty. For `anthropic` and `openai`
it is also the only URL accepted."""
DEFAULT_MODELS: Mapping[str, tuple[str, str]] = {
    "openrouter": (DEFAULT_BUILDER_MODEL, DEFAULT_LIGHT_MODEL),
    "anthropic": ("claude-opus-5-5", "claude-haiku-5-5"),
    "openai": ("", ""),
}
"""(builder, light) defaults by server kind: `openai` has none (both ids required, an empty
one is refused by name); `custom` keeps OpenRouter's placeholders, as before ADR-008."""
NO_KEY = "not-needed"
"""What a custom server without `FACTORY_MODEL_API_KEY` is sent: `ChatOpenAI` needs a value,
and must never fall back to `OPENAI_API_KEY`."""

FIELDS = ("server", "base_url", "builder_model", "light_model")
"""The settings file's and the API's field names, in order."""
ENV_NAMES: Mapping[str, str] = {
    "server": "FACTORY_MODEL_SERVER",
    "base_url": "FACTORY_MODEL_BASE_URL",
    "builder_model": "FACTORY_MODEL_BUILDER",
    "light_model": "FACTORY_MODEL_LIGHT",
}
API_NAMES: Mapping[str, str] = {f: f for f in FIELDS}
_PROCESS_ONLY = frozenset({"FACTORY_DATA_DIR", "FACTORY_ENV_FILE"})
_FROM_FILE = frozenset({OPENROUTER_KEY, ANTHROPIC_KEY, OPENAI_KEY, "OPENROUTER_BASE_URL"})
MODEL_SETTINGS_FILE = "model-settings.json"
STAGE_MODELS_FILE = "stage-models.json"
ICON_MODEL_FILE = "icon-model.json"
"""The tier per stage (ADR-018 section 3.2): `<data>/stage-models.json`."""

CAP_VARS: dict[str, str] = {
    "max_steps": "FACTORY_MAX_STEPS",
    "max_seconds": "FACTORY_MAX_SECONDS",
    "max_cost_usd": "FACTORY_MAX_COST_USD",
    "max_retries": "FACTORY_MAX_RETRIES",
    "max_builder_calls": "FACTORY_MAX_BUILDER_CALLS",
}

BUILDER_NAMES: tuple[str, ...] = ("native", "opencode", "claude-code")
"""The builders a run can use (ADR-017 section 2.1; `outside_builder.BUILDERS`)."""
DEFAULT_OPENCODE_PROVIDER = "local"
_PROVIDER = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")

DEFAULT_EMBEDDING_MODEL = "openai/text-embedding-3-small"
"""`FACTORY_EMBEDDING_MODEL`'s default (ADR-015 section 3)."""
PRECEDENTS_DEFAULT = True
"""What `Settings.precedents` is when nothing sets it. The tests' `conftest.py` sets it
False (with `FACTORY_PRECEDENTS=off` for child processes), so existing tests make no new
calls (ADR-015 section 4); read at each `Settings(...)`."""


MODEL_LOCAL_VAR = "FACTORY_MODEL_LOCAL"
"""M24 C1: `1` marks a `custom` server local whatever its address."""
IMAGE_MODEL_VAR = "FACTORY_IMAGE_MODEL"
"""M24 C3: the icon model by name."""


def model_local_flag(values: Mapping[str, str]) -> bool:
    """`FACTORY_MODEL_LOCAL`: `1` true, `0` or empty false; any other value is refused by
    name (`SettingsError`), never echoed."""
    raw = (values.get(MODEL_LOCAL_VAR) or "").strip()
    if raw not in ("", "0", "1"):
        raise SettingsError([MODEL_LOCAL_VAR])
    return raw == "1"


def _precedents_default() -> bool:
    return PRECEDENTS_DEFAULT


FLUTTER_MAX_SECONDS = 5400.0
FLUTTER_MAX_COST_USD = 10.00
PITCH_MAX_USD = 1.50
"""`FACTORY_PITCH_MAX_USD` (ADR-026 section 3): one pitch's cost cap, at the worst case."""

EUR_PER_USD = 0.92
"""`FACTORY_EUR_PER_USD` (M35 S1): euro per US dollar, for the Dashboard's cost in euro."""
"""A phone app's caps (ADR-019 section 10): 90 minutes, $10."""
_UNSET_PATH = Path("\0unset")
"""`Settings.flutter_home` before `__post_init__` gives it `<data>/flutter`."""


@dataclass(frozen=True)
class Settings:
    data_dir: Path
    record_path: Path
    checkpoints_path: Path
    workspaces_dir: Path
    token_path: Path
    env_file: Path
    rulebook_dir: Path
    scenario: str = "happy"
    mode: Mode = "scripted"
    caps: Caps = field(default_factory=Caps)
    api_port: int = 8765
    model_env: Mapping[str, str] = field(default_factory=dict)
    """The `FACTORY_MODEL_*` settings (no keys) from the environment and the env file, as
    read at start; validated by `current_model_server`."""
    layouts: bool = True
    """`FACTORY_LAYOUTS` (`on`, the default, or `off`; ADR-014 section 2): off, the
    `layouts` stage makes no call and the spec approval offers no layouts. Evaluation C's
    harness sets it off."""
    ideas: "IdeasSettings" = field(default_factory=lambda: IdeasSettings())
    """Ideas from the phone (ADR-007): `ideas_settings_from(...)`, at the end of this file."""
    precedents: bool = field(default_factory=_precedents_default)
    """`FACTORY_PRECEDENTS` (`on`, the default, or `off`; ADR-015 section 4): off, the
    library is neither searched nor added to, and no embedding call is made. Off in the
    evaluations' settings and in the tests."""
    embedding_model: str = DEFAULT_EMBEDDING_MODEL
    """`FACTORY_EMBEDDING_MODEL` (ADR-015 section 3): the model id of every embedding call
    and of the stored vectors."""
    embedding_model_set: bool = False
    """Whether `FACTORY_EMBEDDING_MODEL` was set (M24 C2): a `custom` server without it gets
    no embedding call, and precedents use keyword search."""
    model_local: bool = False
    """`FACTORY_MODEL_LOCAL` (`1`, `0` or empty; M24 C1): `1` marks a `custom` server local
    whatever its address, so its calls are booked `local` at $0."""
    image_model: str | None = None
    """`FACTORY_IMAGE_MODEL` (M24 C3): the icon model, used whether or not `GET /models`
    lists it as an image model; None leaves the choice to the listing."""
    builder: str = "native"
    """`FACTORY_BUILDER` (ADR-017 section 2.1): the builder preselected at the spec
    approval. It never chooses an outside builder by itself."""
    opencode_bin: str | None = None
    """`FACTORY_OPENCODE_BIN`: OpenCode's program; when set, the only place looked at."""
    claude_code_bin: str | None = None
    """`FACTORY_CLAUDE_CODE_BIN`: Claude Code's program; when set, the only place looked at."""
    opencode_provider: str = DEFAULT_OPENCODE_PROVIDER
    """`FACTORY_OPENCODE_PROVIDER` (ADR-017 section 4.1): the provider of OpenCode's own
    config that is pinned to the engine's local model server."""
    flutter_home: Path = field(default=_UNSET_PATH)
    """`FACTORY_FLUTTER_HOME` (ADR-019 section 4.1): the factory's own Flutter folder (its
    SDK copy, its `HOME`, `ready.json`, `emulator.lock`). Default `<data>/flutter`, set
    when the settings are made; `dataclasses.replace` keeps it (evaluation sets share it)."""
    flutter_max_seconds: float = FLUTTER_MAX_SECONDS
    """`FACTORY_FLUTTER_MAX_SECONDS` (ADR-019 section 10): a phone app's `max_seconds`."""
    flutter_max_cost_usd: float = FLUTTER_MAX_COST_USD
    """`FACTORY_FLUTTER_MAX_COST_USD` (ADR-019 section 10): a phone app's `max_cost_usd`."""
    flutter_sdk: str | None = None
    """`FACTORY_FLUTTER_SDK` (ADR-019 section 4.2): the SDK `factory flutter setup` copies."""
    android_home: str | None = None
    """`FACTORY_ANDROID_HOME` (ADR-019 section 4.3): the Android SDK, before `ANDROID_HOME`."""
    java_home: str | None = None
    """`FACTORY_JAVA_HOME` (ADR-019 section 5): `JAVA_HOME` inside the sandbox when set."""
    taste_daily_cap: float = 0.0
    """`FACTORY_TASTE_DAILY_CAP` (ADR-024): review and learn spend in USD per local day."""
    pitch_max_usd: float = PITCH_MAX_USD
    """`FACTORY_PITCH_MAX_USD` (ADR-026 section 3): one pitch's calls in USD, unknown costs
    counted at the worst case (hard rule 7)."""
    eur_per_usd: float = EUR_PER_USD
    """`FACTORY_EUR_PER_USD` (M35 S1): the rate `GET /metrics` gives the desktop to show the
    known cost in euro; a finite number above 0."""
    board_script: Path | None = None
    """`FACTORY_BOARD_SCRIPT` (M34, ADR-031): the script `GET /board` runs with `--json`;
    None (unset or empty): the board is not set up."""

    def __post_init__(self) -> None:
        if self.flutter_home == _UNSET_PATH:
            object.__setattr__(self, "flutter_home", self.data_dir / "flutter")
        if not math.isfinite(self.taste_daily_cap) or self.taste_daily_cap < 0:
            raise ValueError("FACTORY_TASTE_DAILY_CAP: must be a finite number of 0 or more")
        if not math.isfinite(self.pitch_max_usd) or self.pitch_max_usd < 0:
            raise ValueError("FACTORY_PITCH_MAX_USD: must be a finite number of 0 or more")
        if not math.isfinite(self.eur_per_usd) or self.eur_per_usd <= 0:
            raise ValueError("FACTORY_EUR_PER_USD: must be a finite number above 0")

    @property
    def library_path(self) -> Path:
        """The library of past builds (ADR-015 section 2): `<data>/library.sqlite`."""
        return self.data_dir / "library.sqlite"

    @property
    def artifacts_dir(self) -> Path:
        """Screenshots and other check output (ADR-005 section 3): `<data>/artifacts`,
        outside every workspace, so `deliver` never commits them."""
        return self.data_dir / "artifacts"

    @property
    def model_settings_path(self) -> Path:
        """The desktop's model-server settings (ADR-004 section 1): `<data>/model-settings.json`."""
        return self.data_dir / MODEL_SETTINGS_FILE

    @property
    def stage_models_path(self) -> Path:
        """The tier per stage (ADR-018 section 3.2): `<data>/stage-models.json`."""
        return self.data_dir / STAGE_MODELS_FILE

    @property
    def icon_model_path(self) -> Path:
        """The image model for app icons (ADR-021 section 4): `<data>/icon-model.json`."""
        return self.data_dir / ICON_MODEL_FILE

    @classmethod
    def for_data_dir(cls, data_dir: Path, *, env_file: Path | None = None) -> "Settings":
        """Defaults for every path under `data_dir` (absolute)."""
        data_dir = data_dir.expanduser().absolute()
        return cls(
            data_dir=data_dir,
            record_path=data_dir / "factory.sqlite",
            checkpoints_path=data_dir / "checkpoints.sqlite",
            workspaces_dir=data_dir / "workspaces",
            token_path=data_dir / "api-token",
            env_file=(env_file or REPO_ROOT / ".env").expanduser().absolute(),
            rulebook_dir=data_dir / "rulebook",
        )

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        """Read `FACTORY_*` variables from `env` (default: `os.environ`) over the env file's.

        The env file is `FACTORY_ENV_FILE` from `env`, else from the process environment,
        else `<repo>/.env`. `FACTORY_DATA_DIR` and `FACTORY_ENV_FILE` never come from the
        file. A malformed number raises ValueError naming the variable, never echoing its
        value. In live mode the model server is validated now (`SettingsError`)."""
        env = os.environ if env is None else env
        data_dir = Path(env.get("FACTORY_DATA_DIR") or REPO_ROOT / "data")
        env_file_raw = env.get("FACTORY_ENV_FILE") or os.environ.get("FACTORY_ENV_FILE")
        base = cls.for_data_dir(data_dir, env_file=Path(env_file_raw) if env_file_raw else None)
        values = env_values(base.env_file, env)
        if values.get("OPENROUTER_BASE_URL", "").strip():
            raise SettingsError(
                ["OPENROUTER_BASE_URL"], "OPENROUTER_BASE_URL: use FACTORY_MODEL_BASE_URL"
            )
        rulebook_raw = values.get("FACTORY_RULEBOOK_DIR")
        rulebook_dir = (
            Path(rulebook_raw).expanduser().absolute() if rulebook_raw else base.rulebook_dir
        )
        mode = values.get("FACTORY_MODE") or "scripted"
        if mode not in ("scripted", "live"):
            raise ValueError("FACTORY_MODE: must be 'scripted' or 'live'")
        defaults = Caps()
        cap_values: dict[str, int | float] = {}
        for name, var in CAP_VARS.items():
            raw = values.get(var)
            if not raw:
                continue
            kind = type(getattr(defaults, name))
            cap_values[name] = _number(var, raw, kind)
        layouts = (values.get("FACTORY_LAYOUTS") or "on").strip().lower()
        if layouts not in ("on", "off"):
            raise ValueError("FACTORY_LAYOUTS: must be 'on' or 'off'")
        precedents = (values.get("FACTORY_PRECEDENTS") or "").strip().lower()
        if precedents not in ("", "on", "off"):
            raise ValueError("FACTORY_PRECEDENTS: must be 'on' or 'off'")
        embedding_model = (values.get("FACTORY_EMBEDDING_MODEL") or "").strip()
        if embedding_model and not _model_ok(embedding_model):
            raise SettingsError(["FACTORY_EMBEDDING_MODEL"])
        model_local = model_local_flag(values)
        image_model = (values.get(IMAGE_MODEL_VAR) or "").strip()
        if image_model and not _model_ok(image_model):
            raise SettingsError([IMAGE_MODEL_VAR])
        port = int(_number("FACTORY_API_PORT", values.get("FACTORY_API_PORT") or "8765", int))
        builder = (values.get("FACTORY_BUILDER") or "native").strip()
        if builder not in BUILDER_NAMES:
            raise ValueError("FACTORY_BUILDER: must be native, opencode or claude-code")
        provider = (values.get("FACTORY_OPENCODE_PROVIDER") or "").strip()
        if provider and not _PROVIDER.match(provider):
            raise ValueError("FACTORY_OPENCODE_PROVIDER: letters, digits, '.', '_' or '-'")
        flutter_home_raw = (values.get("FACTORY_FLUTTER_HOME") or "").strip()
        flutter_caps = {
            "flutter_max_seconds": float(
                _number(
                    "FACTORY_FLUTTER_MAX_SECONDS",
                    values.get("FACTORY_FLUTTER_MAX_SECONDS") or str(FLUTTER_MAX_SECONDS),
                    float,
                )
            ),
            "flutter_max_cost_usd": float(
                _number(
                    "FACTORY_FLUTTER_MAX_COST_USD",
                    values.get("FACTORY_FLUTTER_MAX_COST_USD") or str(FLUTTER_MAX_COST_USD),
                    float,
                )
            ),
        }
        settings = Settings(
            data_dir=base.data_dir,
            record_path=base.record_path,
            checkpoints_path=base.checkpoints_path,
            workspaces_dir=base.workspaces_dir,
            token_path=base.token_path,
            env_file=base.env_file,
            rulebook_dir=rulebook_dir,
            scenario=values.get("FACTORY_SCENARIO") or "happy",
            mode=cast(Mode, mode),
            caps=Caps(**cap_values),  # type: ignore[arg-type]
            api_port=port,
            layouts=layouts == "on",
            precedents=PRECEDENTS_DEFAULT if not precedents else precedents == "on",
            embedding_model=embedding_model or DEFAULT_EMBEDDING_MODEL,
            embedding_model_set=bool(embedding_model),
            model_local=model_local,
            image_model=image_model or None,
            model_env={v: values[v] for v in ENV_NAMES.values() if v in values},
            ideas=ideas_settings_from(values),
            builder=builder,
            opencode_bin=(values.get("FACTORY_OPENCODE_BIN") or "").strip() or None,
            claude_code_bin=(values.get("FACTORY_CLAUDE_CODE_BIN") or "").strip() or None,
            board_script=_board_script(values.get("FACTORY_BOARD_SCRIPT")),
            opencode_provider=provider or DEFAULT_OPENCODE_PROVIDER,
            flutter_home=(
                Path(flutter_home_raw).expanduser().absolute()
                if flutter_home_raw
                else base.data_dir / "flutter"
            ),
            flutter_sdk=(values.get("FACTORY_FLUTTER_SDK") or "").strip() or None,
            android_home=(values.get("FACTORY_ANDROID_HOME") or "").strip() or None,
            java_home=(values.get("FACTORY_JAVA_HOME") or "").strip() or None,
            taste_daily_cap=float(
                _number(
                    "FACTORY_TASTE_DAILY_CAP", values.get("FACTORY_TASTE_DAILY_CAP") or "0", float
                )
            ),
            pitch_max_usd=float(
                _number(
                    "FACTORY_PITCH_MAX_USD",
                    values.get("FACTORY_PITCH_MAX_USD") or str(PITCH_MAX_USD),
                    float,
                )
            ),
            eur_per_usd=float(
                _number(
                    "FACTORY_EUR_PER_USD",
                    values.get("FACTORY_EUR_PER_USD") or str(EUR_PER_USD),
                    float,
                )
            ),
            **flutter_caps,
        )
        if settings.mode == "live":
            model_server_from_env(settings.model_env)
        return settings


def _board_script(raw: str | None) -> Path | None:
    """`FACTORY_BOARD_SCRIPT` as an absolute path, or None when unset or empty."""
    text = (raw or "").strip()
    return Path(text).expanduser().absolute() if text else None


def _number(var: str, raw: str, kind: type) -> int | float:
    try:
        value = int(raw) if kind is int else float(raw)
    except ValueError:
        raise ValueError(f"{var}: not a {kind.__name__}") from None
    if value < 0:
        raise ValueError(f"{var}: must not be negative")
    return value


def is_secret_name(name: str) -> bool:
    upper = name.upper()
    return (
        upper in SECRET_NAMES
        or upper.endswith(SECRET_SUFFIXES)
        or upper.startswith(SECRET_PREFIXES)
    )


def child_env(base: Mapping[str, str] | None = None) -> dict[str, str]:
    """Hard rule 9: the environment for a builder or check subprocess. A copy of `base`
    (default: `os.environ`) without `OPENROUTER_API_KEY`, `FACTORY_API_TOKEN`,
    `GITHUB_TOKEN`, `GH_TOKEN`, any name ending in `_API_KEY`, `_TOKEN`, `_SECRET`, `_KEY`,
    `_PASSWORD`, `_CREDENTIALS` or `_SECRET_ACCESS_KEY`, and any name starting with
    `AWS_SECRET` (case-insensitive)."""
    source = os.environ if base is None else base
    return {k: v for k, v in source.items() if not is_secret_name(k)}


def check_layout(settings: Settings) -> None:
    """Hard rule 9: refuse a layout where a workspace could reach the env file or the token
    file: either file (or the folder named by the workspace root itself) lies inside the
    workspace root, compared after resolving symlinks; so is the desktop's model-server
    settings file (ADR-004 10.4). Raises `LayoutError` naming the
    setting, never the path. The rulebook folder is refused the same way (ADR-003 section
    2: a builder must not be able to edit a rule file).

    The default layout (`<data>/workspaces` beside `<data>/api-token`, `<repo>/.env` above
    `<data>`) passes: a builder is confined to `<data>/workspaces/<run>` by hard rule 2.
    """
    root = settings.workspaces_dir.expanduser().resolve()
    guarded = (
        ("env_file", settings.env_file),
        ("token_path", settings.token_path),
        ("rulebook_dir", settings.rulebook_dir),
        ("model_settings_path", settings.model_settings_path),
        ("stage_models_path", settings.stage_models_path),
        ("icon_model_path", settings.icon_model_path),
        ("artifacts_dir", settings.artifacts_dir),
        ("library_path", settings.library_path),
    )
    for name, path in guarded:
        target = path.expanduser().resolve()
        if target == root or target.is_relative_to(root):
            raise LayoutError(f"{name} lies inside workspaces_dir")


# --- the env file (ADR-004 section 1) ---

_ENV_LINE = re.compile(r"^(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$")


def read_env_file(path: Path) -> dict[str, str]:
    """`KEY=VALUE` lines of the file at `path`: `#` comment lines and blank lines skipped,
    an optional `export ` prefix, one pair of matching quotes around the value removed, no
    interpolation, no inline comments. Other lines are ignored. A missing file is `{}`; a
    file that cannot be read raises ValueError naming `FACTORY_ENV_FILE`, never a value."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeDecodeError):
        raise ValueError("FACTORY_ENV_FILE: the env file cannot be read") from None
    values: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        match = _ENV_LINE.match(line)
        if match is None:
            continue
        name, value = match.group(1), match.group(2)
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        values[name] = value
    return values


def env_values(env_file: Path, process: Mapping[str, str] | None = None) -> dict[str, str]:
    """The env file's `FACTORY_*` variables (not `FACTORY_DATA_DIR`, `FACTORY_ENV_FILE`),
    `OPENROUTER_API_KEY`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` and `OPENROUTER_BASE_URL`,
    overridden by every variable of
    `process` (default: `os.environ`)."""
    process = os.environ if process is None else process
    from_file = {
        k: v
        for k, v in read_env_file(env_file).items()
        if (k.startswith("FACTORY_") and k not in _PROCESS_ONLY) or k in _FROM_FILE
    }
    return {**from_file, **process}


# --- the model server (ADR-004 sections 1, 2; 10.8, 10.10, 10.13) ---


@dataclass(frozen=True)
class ModelServer:
    """A validated model server: build with `validate_model_server`."""

    server: ServerKind
    base_url: str
    builder_model: str
    light_model: str
    marked_local: bool = False
    """`FACTORY_MODEL_LOCAL=1` (M24 C1), set by `mark_local`; never stored with the server
    (`to_dict`), so it is read again from the settings each time."""

    @property
    def local(self) -> bool:
        """A custom server on this computer or the user's own network (ADR-004 10.13), or
        one marked local by `FACTORY_MODEL_LOCAL=1` whatever its address (M24 C1)."""
        return self.server == "custom" and (self.marked_local or is_local_url(self.base_url))

    @property
    def local_by_flag(self) -> bool:
        """Local only because `FACTORY_MODEL_LOCAL=1` says so, not by its address."""
        return self.local and not is_local_url(self.base_url)

    def to_dict(self) -> dict[str, str]:
        return {f: getattr(self, f) for f in FIELDS}


_LOCAL_NETWORKS = tuple(
    ipaddress.ip_network(n)
    for n in (
        "127.0.0.0/8",
        "::1/128",
        "10.0.0.0/8",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "fc00::/7",
    )
)


def is_local_host(host: str) -> bool:
    """`localhost`, or an IP literal in 127.0.0.0/8, ::1, 10.0.0.0/8, 172.16.0.0/12,
    192.168.0.0/16 or fc00::/7. IPv4 only as a dotted quad. No other host name is local:
    DNS can change."""
    if host.casefold() == "localhost":
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    return any(address in net for net in _LOCAL_NETWORKS if net.version == address.version)


def is_local_url(url: str) -> bool:
    try:
        host = urlsplit(url).hostname
    except ValueError:
        return False
    return host is not None and is_local_host(host)


# Ported from Senate src/senate/graph/models.py (is_openrouter).
def is_openrouter(base_url: str) -> bool:
    """True when `base_url`'s host is openrouter.ai or one of its subdomains. Pure."""
    try:
        host = (urlsplit(base_url).hostname or "").casefold()
    except ValueError:
        return False
    return host == "openrouter.ai" or host.endswith(".openrouter.ai")


def _host_of(url: str) -> str:
    try:
        return (urlsplit(url).hostname or "").casefold()
    except ValueError:
        return ""


def is_anthropic(base_url: str) -> bool:
    """True when `base_url`'s host is exactly api.anthropic.com (ADR-008 section 2). Pure."""
    return _host_of(base_url) == ANTHROPIC_HOST


def is_openai(base_url: str) -> bool:
    """True when `base_url`'s host is exactly api.openai.com (ADR-008 section 2). Pure."""
    return _host_of(base_url) == OPENAI_HOST


def _printable_no_space(text: str) -> bool:
    return text.isprintable() and not any(c.isspace() for c in text)


def _url_ok(server: str, url: str) -> bool:
    """ADR-004 section 2 and 10.8: parsed with `urlsplit`, compared on the parsed host."""
    if not url or not _printable_no_space(url):
        return False
    try:
        parts = urlsplit(url)
        parts.port  # noqa: B018 - raises ValueError for a bad port
    except ValueError:
        return False
    host = parts.hostname
    if parts.scheme not in ("http", "https") or not host:
        return False
    if "@" in parts.netloc or parts.query or parts.fragment or "?" in url or "#" in url:
        return False
    if parts.scheme == "http" and not is_local_host(host):
        return False
    if server in ("anthropic", "openai"):
        return url == FIXED_URLS[server]
    if is_anthropic(url) or is_openai(url):
        return False  # a custom or OpenRouter server never points at either host
    return is_openrouter(url) == (server == "openrouter")


def _model_ok(model: str) -> bool:
    return 1 <= len(model) <= 200 and _printable_no_space(model)


def validate_model_server(
    server: Any,
    base_url: Any,
    builder_model: Any,
    light_model: Any,
    *,
    names: Mapping[str, str] = API_NAMES,
) -> ModelServer:
    """A `ModelServer`, or `SettingsError` naming every bad field (by `names`), never a
    value."""
    bad: list[str] = []
    if server not in SERVER_KINDS:
        bad.append("server")
    elif not isinstance(base_url, str) or not _url_ok(server, base_url):
        bad.append("base_url")
    if not isinstance(builder_model, str) or not _model_ok(builder_model):
        bad.append("builder_model")
    if not isinstance(light_model, str) or not _model_ok(light_model):
        bad.append("light_model")
    if bad:
        raise SettingsError([names[f] for f in bad])
    return ModelServer(cast(ServerKind, server), base_url, builder_model, light_model)


def model_server_from_env(model_env: Mapping[str, str]) -> ModelServer:
    """The server named by the `FACTORY_MODEL_*` variables, with the defaults; errors name
    the variables."""
    server = model_env.get(ENV_NAMES["server"]) or "openrouter"
    base_url = model_env.get(ENV_NAMES["base_url"]) or ""
    if not base_url:
        if server not in FIXED_URLS:
            raise SettingsError([ENV_NAMES["base_url"]])
        base_url = FIXED_URLS[server]
    builder_default, light_default = DEFAULT_MODELS.get(server, DEFAULT_MODELS["openrouter"])
    return validate_model_server(
        server,
        base_url,
        model_env.get(ENV_NAMES["builder_model"]) or builder_default,
        model_env.get(ENV_NAMES["light_model"]) or light_default,
        names=ENV_NAMES,
    )


MAX_SETTINGS_BYTES = 16_384


def _read_settings_file(path: Path) -> ModelServer | None:
    try:
        raw = path.read_bytes()[: MAX_SETTINGS_BYTES + 1]
    except FileNotFoundError:
        return None
    except OSError:
        raise SettingsError(["model_settings"]) from None
    try:
        data = json.loads(raw) if len(raw) <= MAX_SETTINGS_BYTES else None
    except (ValueError, UnicodeDecodeError):
        data = None
    if not isinstance(data, dict):
        raise SettingsError(["model_settings"])
    extra = sorted(set(data) - set(FIELDS))
    missing = [f for f in FIELDS if f not in data]
    if extra or missing:
        raise SettingsError(missing or ["model_settings"])
    return validate_model_server(*(data[f] for f in FIELDS))


def mark_local(server: ModelServer, flag: bool) -> ModelServer:
    """`server` marked local when `flag` (`FACTORY_MODEL_LOCAL=1`, M24 C1): only a `custom`
    server. A mark is only added, never taken away."""
    if not flag or server.server != "custom" or server.marked_local:
        return server
    return dataclasses.replace(server, marked_local=True)


def current_model_server(settings: Settings) -> tuple[ModelServer, SettingsSource]:
    """The server a run started now would use: the settings file (re-validated on every
    read) if there is one, else the environment and the env file; marked local when
    `FACTORY_MODEL_LOCAL=1` (M24 C1)."""
    from_file = _read_settings_file(settings.model_settings_path)
    if from_file is not None:
        return mark_local(from_file, settings.model_local), "settings"
    return mark_local(model_server_from_env(settings.model_env), settings.model_local), "env"


def write_model_settings(settings: Settings, server: ModelServer) -> None:
    """Write the settings file: mode 0600, a temp file renamed over it (atomic)."""
    path = settings.model_settings_path
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.unlink(missing_ok=True)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        os.fchmod(fd, 0o600)
        os.write(fd, json.dumps(server.to_dict(), indent=2).encode())
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp, path)


def clear_model_settings(settings: Settings) -> None:
    """Remove the settings file (back to `.env`); no file is fine."""
    settings.model_settings_path.unlink(missing_ok=True)


# --- hard rule 9: which key goes where (ADR-004 section 3, 10.2) ---


def _key_name(base_url: str) -> str:
    """The key variable for `base_url`'s host (ADR-008 section 2)."""
    if is_anthropic(base_url):
        return ANTHROPIC_KEY
    if is_openai(base_url):
        return OPENAI_KEY
    if is_openrouter(base_url):
        return OPENROUTER_KEY
    return CUSTOM_KEY


def key_for(base_url: str, env: Mapping[str, str]) -> SecretStr:
    """The only place that picks a key, decided on `base_url`'s parsed host:
    api.anthropic.com -> `ANTHROPIC_API_KEY`, api.openai.com -> `OPENAI_API_KEY`, OpenRouter
    -> `OPENROUTER_API_KEY` (each missing: `SettingsError([name])`); any other server
    `FACTORY_MODEL_API_KEY`, or `"not-needed"` when it is not set. `env` is
    `env_values(...)`. Called through this module so a switch-off plugin can patch it."""
    name = _key_name(base_url)
    key = env.get(name, "").strip()
    if name == CUSTOM_KEY:
        return SecretStr(key or NO_KEY)
    if not key:
        raise SettingsError([name])
    return SecretStr(key)


def key_present(base_url: str, env: Mapping[str, str]) -> bool:
    """Whether the key the server at `base_url` would use is set (never the key)."""
    return bool(env.get(_key_name(base_url), "").strip())


def model_settings_view(settings: Settings) -> dict[str, Any]:
    """`GET /settings/models` and `factory settings` (ADR-004 10.10): the mode, the four
    fields, `local`, `local_set_by` (`FACTORY_MODEL_LOCAL`, only when that flag made the
    server local; M24 C1), `key_present` (never the key) and `source`."""
    server, source = current_model_server(settings)
    view: dict[str, Any] = {
        "mode": settings.mode,
        **server.to_dict(),
        "local": server.local,
    }
    if server.local_by_flag:
        view["local_set_by"] = MODEL_LOCAL_VAR  # M24 C1: only when the flag made it local
    view["key_present"] = key_present(server.base_url, env_values(settings.env_file))
    view["source"] = source
    return view


# --- ideas from the phone (ADR-007 sections 2-4) ---

IDEAS_FOLDERS = ("personal", "portfolio", "throwaway")
"""The folders of Idea to Repo's ideas repository (its categories)."""
MIN_IDEAS_POLL_SECONDS = 15.0
GITHUB_TOKEN = "GITHUB_TOKEN"
_IDEAS_REPO = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_IDEA_ID = re.compile(r"^idea-(\d{1,9})$")
_TRUE = ("1", "true", "yes", "on")
_FALSE = ("0", "false", "no", "off", "")


@dataclass(frozen=True)
class IdeasSettings:
    """`FACTORY_IDEAS_REPO` (owner/name) or `FACTORY_IDEAS_DIR` (a folder), never both;
    `FACTORY_IDEAS_SINCE` (idea-NNN, kept as NNN), `FACTORY_IDEAS_FOLDERS`,
    `FACTORY_IDEAS_POLL_SECONDS` (min 15), `FACTORY_IDEAS_AUTOSTART`,
    `FACTORY_IDEAS_DAILY_RUNS`. Neither source set: intake from the phone is off."""

    repo: str | None = None
    folder: Path | None = None
    since: int | None = None
    folders: tuple[str, ...] = IDEAS_FOLDERS
    poll_seconds: float = 60.0
    autostart: bool = False
    daily_runs: int = 5

    @property
    def enabled(self) -> bool:
        return self.repo is not None or self.folder is not None


def ideas_settings_from(values: Mapping[str, str]) -> IdeasSettings:
    """The `FACTORY_IDEAS_*` settings of `values` (`env_values(...)`). `SettingsError` names
    the bad variables, never a value."""
    repo = (values.get("FACTORY_IDEAS_REPO") or "").strip() or None
    folder_raw = (values.get("FACTORY_IDEAS_DIR") or "").strip()
    if repo is not None and folder_raw:
        raise SettingsError(
            ["FACTORY_IDEAS_REPO", "FACTORY_IDEAS_DIR"],
            "FACTORY_IDEAS_REPO and FACTORY_IDEAS_DIR: set one, not both",
        )
    if repo is not None and (not _IDEAS_REPO.match(repo) or ".." in repo.split("/")):
        raise SettingsError(["FACTORY_IDEAS_REPO"])
    folder = Path(folder_raw).expanduser().absolute() if folder_raw else None
    since_raw = (values.get("FACTORY_IDEAS_SINCE") or "").strip()
    since: int | None = None
    if since_raw:
        match = _IDEA_ID.match(since_raw)
        if match is None:
            raise SettingsError(["FACTORY_IDEAS_SINCE"])
        since = int(match.group(1))
    folders = IDEAS_FOLDERS
    folders_raw = values.get("FACTORY_IDEAS_FOLDERS")
    if folders_raw is not None:
        chosen = tuple(f.strip() for f in folders_raw.split(",") if f.strip())
        if not chosen or not set(chosen) <= set(IDEAS_FOLDERS):
            raise SettingsError(["FACTORY_IDEAS_FOLDERS"])
        folders = chosen
    poll_seconds = 60.0
    poll_raw = (values.get("FACTORY_IDEAS_POLL_SECONDS") or "").strip()
    if poll_raw:
        try:
            poll_seconds = float(poll_raw)
        except ValueError:
            raise SettingsError(["FACTORY_IDEAS_POLL_SECONDS"]) from None
        if not poll_seconds >= MIN_IDEAS_POLL_SECONDS:
            raise SettingsError(["FACTORY_IDEAS_POLL_SECONDS"])
    auto_raw = (values.get("FACTORY_IDEAS_AUTOSTART") or "").strip().casefold()
    if auto_raw not in _TRUE + _FALSE:
        raise SettingsError(["FACTORY_IDEAS_AUTOSTART"])
    daily = 5
    daily_raw = (values.get("FACTORY_IDEAS_DAILY_RUNS") or "").strip()
    if daily_raw:
        try:
            daily = int(daily_raw)
        except ValueError:
            raise SettingsError(["FACTORY_IDEAS_DAILY_RUNS"]) from None
        if daily < 0:
            raise SettingsError(["FACTORY_IDEAS_DAILY_RUNS"])
    return IdeasSettings(
        repo=repo,
        folder=folder,
        since=since,
        folders=folders,
        poll_seconds=poll_seconds,
        autostart=auto_raw in _TRUE,
        daily_runs=daily,
    )


def github_token(env_file: Path) -> str | None:
    """`GITHUB_TOKEN` from the env file only, never from the process environment (a broad
    token in the shell must not be used; ADR-007 section 2); None when unset. Used only by
    `ideas.GitHubIdeasSource`, which sends it only to api.github.com."""
    value = read_env_file(env_file).get(GITHUB_TOKEN) or ""
    return value.strip() or None
