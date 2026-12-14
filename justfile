# App Factory task runner. Run `just` to list recipes.
# `just` itself comes from the engine's dev dependencies (rust-just): put
# engine/.venv/bin on PATH, or run `engine/.venv/bin/just`.

set shell := ["bash", "-euo", "pipefail", "-c"]
set positional-arguments

# Flutter: on PATH, or set FLUTTER=/path/to/flutter/bin/flutter
flutter := env_var_or_default("FLUTTER", "flutter")

default:
    @just --list

# Install the engine's dependencies
setup:
    cd engine && uv sync

# Format Python code
fmt:
    cd engine && uv run ruff format . && uv run ruff check --fix .

# Lint Python code (no changes)
lint:
    cd engine && uv run ruff check . && uv run ruff format --check .

# Type-check Python code
types:
    cd engine && uv run pyright

# Offline Python tests (live tests are deselected)
test *args:
    cd engine && uv run pytest "$@"

# Everything that must pass before a commit
check:
    cd engine && uv run python -c "from playwright.sync_api import sync_playwright as p; b = p().start().chromium.launch(); b.close()" || (echo 'Chromium for Playwright is missing: cd engine && uv run playwright install chromium' && false)
    cd engine && uv run ruff check .
    cd engine && uv run ruff format --check .
    engine/.venv/bin/ruff check --config engine/pyproject.toml tools
    engine/.venv/bin/ruff format --check --config engine/pyproject.toml tools
    cd engine && uv run pyright
    cd engine && uv run pytest -q
    cd desktop && {{flutter}} analyze
    cd desktop && {{flutter}} test
    cd phone && {{flutter}} analyze
    cd phone && {{flutter}} test
    just ragas-check

# The RAGAs environment (evals/ragas, its own lock): offline tests, lint, types
ragas-check:
    cd evals/ragas && uv run --frozen pytest
    cd evals/ragas && ../../engine/.venv/bin/ruff check . && ../../engine/.venv/bin/ruff format --check .
    cd evals/ragas && ../../engine/.venv/bin/pyright

# The milestones as a left-to-right chart with active time and waits, from git history
milestone-chart *args:
    python3 tools/milestone_chart.py "$@" > docs/milestones/chart.md

# Paid: RAGAs judge over an evaluation D set. Needs both stops, e.g.
# `just ragas-run --set <set-id> --max-calls 300 --max-usd 0.50`
ragas-run *args:
    uv run --project evals/ragas --frozen python evals/ragas/adapter.py "$@"

# Run the desktop app against the engine (start it first: `cd engine && uv run factory serve`)
desktop-run:
    cd desktop && {{flutter}} run -d linux

# Build the desktop app (release bundle in desktop/build/linux/x64/release/bundle)
desktop-build:
    cd desktop && {{flutter}} build linux

# Spike B: analyze and test the throwaway Flutter live-events client (not part of `check`)
spike-b:
    cd spikes/b_flutter && flutter analyze && flutter test
