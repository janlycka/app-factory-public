# Licences

App Factory is under the MIT licence ([`LICENSE`](../LICENSE), Jan's decision of
6 December 2026). This page checks that every dependency allows that.

Checked on 6 December 2026, from the installed packages' own metadata and licence files:
`engine/.venv` (from `engine/uv.lock`), `evals/ragas/.venv` (from `evals/ragas/uv.lock`)
and the pub cache for `desktop/pubspec.lock`.

**Result: nothing stops MIT.** No dependency is GPL, LGPL or AGPL. None has an unknown
licence. All are MIT, BSD, Apache-2.0, ISC, PSF, CNRI-Python, CC0 or MPL-2.0.

The repository holds none of these packages. `uv sync` and `flutter pub get` download them
on the user's machine. So their notices matter only when someone hands out a built copy,
such as the desktop app's release bundle or a container image.

## Direct dependencies

### Engine (`engine/pyproject.toml`)

| Package | Locked version | Licence |
| --- | --- | --- |
| fastapi | 0.165.1 | MIT |
| langchain-anthropic | 1.8.0 | MIT |
| langchain-core | 1.9.0 | MIT |
| langchain-openai | 1.8.6 | MIT |
| langgraph | 1.2.25 | MIT |
| langgraph-checkpoint-sqlite | 3.1.3 | MIT |
| playwright | 1.65.3 | Apache-2.0 (ships a NOTICE file) |
| pydantic | 2.14.4 | MIT |
| pyyaml | 6.0.4 | MIT |
| uvicorn | 0.55.0 | BSD-3-Clause |
| httpx (dev) | 0.29.0 | BSD-3-Clause |
| pyright (dev) | 1.1.414 | MIT |
| pytest (dev) | 9.2.0 | MIT |
| ruff (dev) | 0.17.6 | MIT |
| rust-just (dev) | 1.59.0 | CC0-1.0 |

### RAGAs judge (`evals/ragas/pyproject.toml`, its own lock)

| Package | Locked version | Licence |
| --- | --- | --- |
| ragas | 0.4.3 | Apache-2.0 |
| langchain-openai | 1.8.7 | MIT |
| langchain-community (constraint) | 0.4.1 | MIT |
| pytest (dev) | 9.2.0 | MIT |

### Desktop (`desktop/pubspec.yaml`)

| Package | Locked version | Licence |
| --- | --- | --- |
| flutter (SDK) | 3.50.1 | BSD-3-Clause |
| material_ui | 1.12.0 | BSD-3-Clause (The Flutter Authors) |
| cupertino_icons | 1.0.9 | MIT |
| flutter_test (SDK, dev) | 3.50.1 | BSD-3-Clause |
| flutter_lints (dev) | 6.0.0 | BSD-3-Clause |

`spikes/b_flutter` uses only `flutter` and `material_ui`, as above.

### Installed outside the locks

- **Chromium for Playwright** (`uv run playwright install chromium`): downloaded by
  Playwright, never in the repository. Chromium is BSD-3-Clause with many third-party
  parts; its own notices come with the download.
- **uv, just, Flutter, git**: tools on the user's machine, not part of the project.

## Indirect dependencies that are not MIT, BSD or Apache-2.0

All allow MIT for our own code. Listed so nothing is a surprise.

| Package | Where | Licence | What it asks |
| --- | --- | --- | --- |
| certifi | engine, ragas | MPL-2.0 | Changes to its own files stay MPL-2.0. We change none. |
| orjson | engine, ragas | MPL-2.0 AND (Apache-2.0 OR MIT) | As certifi. |
| tqdm | ragas | MPL-2.0 AND MIT | As certifi. |
| typing_extensions | engine, ragas | PSF-2.0 | Keep the notice. |
| greenlet | engine | MIT AND PSF-2.0 | Keep the notice. |
| aiohappyeyeballs | ragas | PSF-2.0 | Keep the notice. |
| regex | engine, ragas | Apache-2.0 AND CNRI-Python | Keep the notice. |
| shellingham | ragas | ISC | Keep the notice. |
| pillow | ragas | MIT-CMU | Keep the notice. |
| numpy | ragas | BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0 | Keep the notices. |
| clock, fake_async, material_color_utilities | desktop | Apache-2.0 | See below. |

## Dependencies that need a notice of their own

Only when a built copy is handed out (today nothing is: the repository holds source only).

- **Apache-2.0 with a NOTICE file:** playwright, anthropic, requests (engine); pyarrow,
  propcache, yarl, requests (ragas). A copy handed out must carry their NOTICE text.
- **Apache-2.0 without a NOTICE file:** openai, tenacity, opentelemetry-api, distro,
  requests-toolbelt (engine); ragas, datasets, huggingface_hub, hf-xet, aiohttp, multidict,
  frozenlist, aiosignal, diskcache, tzdata (ragas); clock, fake_async,
  material_color_utilities (desktop). A copy handed out carries the licence text.
- **BSD (2- and 3-clause):** uvicorn, starlette, httpx, click and others in the engine;
  the Flutter SDK, material_ui, flutter_lints and the Dart packages in the desktop app. A
  binary must repeat their copyright lines. Flutter does this itself: every Flutter app
  collects its packages' licences into the bundle and can show them on a licence page.
- **MPL-2.0** (certifi, orjson, tqdm): only if their own files are changed. We change none.
- **GPL, LGPL, AGPL:** none.
- **Unknown:** none.

## Code copied from other projects

CLAUDE.md's porting rule names the projects code may come from. A search for "Ported
from", "Copied from" and "Adapted from" in `engine/`, `desktop/`, `evals/` and `tools/`
finds these sources:

| Source | Where it went | Licence |
| --- | --- | --- |
| Senate (Jan's own project) | `engine/src/app_factory/models.py`, `cost.py`, `scripted.py`, `errors.py`, `config.py` (one function) | Jan's own code: he can put it under MIT. Senate has no licence file. |
| Crypto-Shuttle (Jan's own project) | `engine/src/app_factory/library.py` (`rrf_fuse`), `evals/ragas/adapter.py` | Jan's own code, as above. |
| Spike B (this repository) | `desktop/lib/engine/sse_parser.dart`, `http_engine_client.dart`, `run_progress.dart`, `desktop/lib/ui/diagram_painter.dart` | This project: MIT. |
| App Factory's own modules | `eval_a.py`, `eval_a_metrics.py` (from `eval_b.py`, `eval_b_metrics.py`) | This project: MIT. |

No code from Translator's Vault, Support Answer Guard, Anonymizer, `taste-mine`, Idea to
Repo or Project Maintainer carries a source comment today. No third-party code is copied
into the repository.

**Confirmed 7 December (Jan: "Senate and Crypto-Shuttle are mine"):** both are his own
work, so the ported parts can go under MIT. Nothing more is needed.
