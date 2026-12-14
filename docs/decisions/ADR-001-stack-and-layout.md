# ADR-001: Stack and layout

- **Status:** accepted; Spike A (`docs/spikes/A-resume.md`) and Spike B (`docs/spikes/B-live-events.md`) both passed, so the stack stands as written, with `durability="sync"` and FastAPI's built-in SSE
- **Date:** 2026-12-04
- **Milestone:** M0

## Context

Brief section 11 proposes a stack "to be confirmed in ADR-001 after the spikes". Section 16
fixes the desktop app as Flutter on Linux (web page only as the spike-B fallback), the
working method as Senate's and the repository as one local folder with three parts.

## Options considered

1. **One repository, `engine/` + `desktop/` + `phone/`** — pros: one check, one history,
   moves into the course repository as one piece / cons: two toolchains in one check.
2. **Separate repositories per part** — cons: the engine's API and the desktop client
   change together; three histories to move later.

## Decision

Option 1.

- **Engine (`engine/`):** Python 3.12, uv project `app-factory-engine`, package
  `app_factory`, console script `factory`. Installed versions on 2026-12-04:
  langgraph 1.2.25, langgraph-checkpoint 4.3.2, langgraph-checkpoint-sqlite 3.1.3,
  langchain-core 1.9.0, fastapi 0.165.1, uvicorn 0.55.0, pydantic 2.14.4; dev: pytest 9.2.0,
  ruff 0.17.6, pyright 1.1.414, httpx 0.29.0, rust-just 1.59.0. Lower bounds in
  `pyproject.toml`, exact versions in `uv.lock`. `langchain-openai` is added in M2 with the
  live model layer, not before (nothing tonight calls a model).
- **Graph:** LangGraph `StateGraph` with `SqliteSaver` (sync), one SQLite file per engine
  data folder; the two approvals are `interrupt()` calls. Details and traps in
  `docs/spikes/A-resume.md`; the graph contract in ADR-002.
- **Local API:** FastAPI on uvicorn, bound to 127.0.0.1, bearer token on every route,
  events as Server-Sent Events. Spike B: `docs/spikes/B-live-events.md`.
- **Desktop:** Flutter (3.50.1 stable on this machine), Linux desktop target, in
  `desktop/`.
- **Task runner:** `just`, from the engine's dev dependencies (not installed globally on
  this machine); the root `justfile` runs every part's checks under `just check`.
- **Data folder:** `data/` at the repository root by default (git-ignored), overridable by
  `FACTORY_DATA_DIR`. Holds the checkpoint database, the run record and workspaces.
- **Secrets:** one env file outside every workspace, never in git (hard rule 9).

## Consequences

- `just check` grows a Flutter step when `desktop/` exists; it is slower than a Python-only
  check, so desktop tests stay widget tests against fakes.
- Model calls go through one entry point ported from Senate (`app_factory.models`); tonight
  only its scripted provider exists.
