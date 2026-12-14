# Spike B: live events from the engine to a Flutter Linux app

Date: 2026-12-04. Throwaway code; the result feeds ADR-002 (the local API's event contract).

## Versions

- Python 3.12.3, FastAPI 0.165.1, Starlette 1.10.0, uvicorn 0.55.0, httpx 0.29.0 (dev).
- Flutter 3.50.1, Dart 3.14.0. Packages: only the `flutter create` defaults
  (`material_ui` 1.12.0, `cupertino_icons`, `flutter_lints`). No package added.
- Linux desktop, Wayland session (DISPLAY=:0 via XWayland available). No `xvfb-run`.

## What was built

- `engine/spikes/b_events/server.py`: FastAPI app, 127.0.0.1:8765 only. A dependency on
  the app checks `Authorization: Bearer <token>` on every route (constant-time compare,
  401 otherwise). Token from `SPIKE_B_TOKEN`, else generated and printed.
  `GET /graph` returns 8 nodes (two of kind `approval`) and 8 edges, one of kind `fix`
  (review -> build). `GET /events` streams a fake run (shape, approve_spec, plan, build,
  checks, review, build, checks, review, approve_result, deliver; started + finished each,
  22 events) using FastAPI's built-in SSE (`fastapi.sse.EventSourceResponse` +
  `ServerSentEvent`). Each SSE message has `event: <type>`, `id: <seq>`, `data: <json>`.
  Resume with `?after=<seq>` or the `Last-Event-ID` header (query wins).
- `engine/tests/test_spike_b_events.py` (in `just check`): 401 without token, with a wrong
  token, and with a token missing "Bearer"; graph has the fix edge and two approvals;
  stream yields seq 1..22 in order with matching ids; `after=5` and `Last-Event-ID: 20`
  resume.
- `spikes/b_flutter/` (project `b_live_events`):
  - `sse_parser.dart`: WHATWG-style parser (CR, LF, CRLF incl. CRLF split across chunks;
    comments; multi-line data; id persists; events without data dropped).
  - `engine_client.dart`: `EngineSource` interface (`fetchGraph()`,
    `Stream<EngineEvent> events({after})`); `HttpEngineSource` on `dart:io` `HttpClient`,
    reconnects with `after=<last seq>` and backoff 1..10 s on `IOException`; a 401 raises
    `EngineAuthError` and is not retried.
  - `engine_event.dart`: `EngineEvent`, `GraphSpec`, and `RunState.apply` (current stage,
    finished set, cost; drops seq <= last seen).
  - `graph_painter.dart`: `CustomPainter`: one row of boxes (approvals rounded), arrows,
    the fix loop as a red curve under the row; current stage filled, finished stages
    tinted with a check mark.
  - `live_run_view.dart`: status line + graph + event log (newest first).
  - Tests: `sse_parser_test.dart` (9 tests, incl. every split point of a two-event wire
    string and one char per chunk) and `live_run_view_test.dart` (fake
    `StreamController<EngineEvent>`; checks the painter's `current` is `build` after the
    fix-round start, finished set, status and cost text, log rows; duplicate seq ignored).
- `just spike-b`: `flutter analyze && flutter test` in `spikes/b_flutter` (not in `check`).

## Result

| Check | Result |
|---|---|
| `flutter build linux --debug` | pass |
| `flutter analyze` | pass, no issues |
| `flutter test` (widget + parser, 11 tests) | pass; widget test goes red when `RunState.apply` stops setting the current stage (mutation-checked) |
| Python tests (`just check`, 5 new) | pass; ruff, ruff format, pyright standard clean |
| 127.0.0.1 binding | pass: `ss` shows `127.0.0.1:8765` only; curl to the LAN address and to `[::1]` gets "connection refused" (exit 7); 127.0.0.1 works |
| E2E smoke | pass: server (0.3 s between events) + the built debug binary on DISPLAY=:0 for 15 s; the app logged all 22 events, seq 1..22 in order. With a wrong token the app received 0 events. The window was not inspected by eye (no screenshot tool on this Wayland session); the layout was checked from a widget-test render at 1280x500 instead (boxes, arrows, fix loop, highlight all as intended) |

## Traps found

1. **Flutter 3.50's template imports `package:material_ui/material_ui.dart`, not
   `package:flutter/material.dart`** — Material is a pub package now (`material_ui`);
   code ported from older apps (Idea to Repo, Project Maintainer) needs its imports changed.
2. **FastAPI 0.165 has built-in SSE** (`fastapi.sse`) — no `sse-starlette` dependency; it
   JSON-encodes `data` itself (with `", "` separators) and sends `: ping` every 15 s when
   idle, so the client parser must skip comments.
3. **The engine's ruff config excludes `spikes/`, and pyright includes only `src` and
   `tests`** — spike code is not linted by `just check`; the test reaches it via a
   `sys.path` insert (pyright resolves `spikes.b_events.server` from the engine root).
4. **`pkill -f server.py` in the same shell kills the shell itself** (its command line
   contains the pattern) — stop test servers by PID.
5. **A CRLF can be split across two network chunks** — a naive line split dispatches a
   phantom blank line; the parser carries a "last char was CR" flag.
6. **`HttpException` is an `IOException`** — one `on IOException` catches both; a 401 must
   be a separate, non-IO error or the client retries a wrong token forever.
7. **A finite SSE response ends cleanly** — the client cannot tell "run over" from "server
   closed"; the real engine needs an explicit terminal event (see below).
8. **Widget-test renders use the Ahem font** (text shows as boxes) — fine for layout,
   useless for checking labels by eye; use finders for text.
9. **No `xvfb-run` and a Wayland session** — an unattended GUI smoke has to use the
   user's display or skip; the app's own stderr log is the evidence.

## Recommendation for ADR-002 (event record and SSE contract)

Event record (one JSON object per event, append-only table, written in the same
transaction as the state change it reports):

```json
{"seq": 17, "run_id": "r1", "type": "stage_finished", "stage": "review",
 "at": "2026-12-04T20:01:21Z", "cost_usd": 0.08, "data": {}}
```

- `seq`: integer, strictly increasing **per engine** (not per run), so one stream can carry
  several runs and one number is the resume point. Never reused.
- `type`: a closed set, for example `run_started`, `stage_started`, `stage_finished`,
  `stage_failed`, `approval_requested`, `approval_given`, `cap_reached`, `run_finished`
  (with `outcome`). `run_finished` is the explicit end (trap 7).
- `at`: UTC ISO 8601 with `Z`. `cost_usd`: the cost booked by this step; `null` means
  unknown (hard rule 7: never 0 for unknown) and the client shows it as such.
- `data`: small, type-specific fields (attempt number for a fix round, cap name, reason).
  No idea/spec text or builder output in events (hard rule 10; fetch by id instead).

SSE contract:

- `GET /events?after=<seq>` (and `Last-Event-ID`), `Authorization: Bearer`, 127.0.0.1 only.
  The server first replays stored events with seq > after, then streams live ones; the
  stream stays open between runs. Keep-alive comments every 15 s (FastAPI's default).
- Each message: `event: <type>`, `id: <seq>`, `data: <the JSON record>`; one line of JSON.
- Optional `?run_id=` filter. `retry: 2000` once at the start.
- `GET /graph` returns nodes (`id`, `label`, `kind`: `stage` | `approval`) and edges
  (`from`, `to`, `kind`: `next` | `fix`); the client draws from it, nothing hard-coded.
- `GET /runs/<id>` returns the current snapshot (stage, status, cost) so a client can
  start without replaying everything; events then keep it current.
- Clients deduplicate by seq and treat a 401 as fatal (no retry).

No fallback needed: every check passed.
