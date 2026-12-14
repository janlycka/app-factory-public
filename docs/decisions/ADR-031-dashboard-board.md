# ADR-031: the Dashboard's live board reads Jan's board script

Status: accepted (12 December 2026, Jan asked for it during the final pass)

## Context

Jan asked for "the same monitor as my skill board does" under Usage: a live view of what
is running, the runners and the credits. That monitor is `board.py` in his skill shelf
(the orchestrate skill), which reads his AI accounts' budgets and the process list and
prints JSON with `--json`. The porting rule (CLAUDE.md) allows Python only from named
repositories; the skill shelf's orchestrate skill is not one of them.

## Decision

The engine does not port the board. `GET /board` runs the script Jan names in
`FACTORY_BOARD_SCRIPT` as `[python3, path, "--json"]`, with a deadline and a 5 s cache, and
passes the JSON through; the desktop shows it as plain text. Unset (the public copy, a
second computer without the shelf), the route answers 404 and the Dashboard shows no board.

## Consequences

- The board shows Jan's accounts and processes on his own desktop only; nothing of it is
  stored, traced or committed.
- The engine starts one more child process, fixed by configuration, not by any request:
  no request can choose the command or its arguments (hard rules 3 and 6).
- If the script changes its JSON, the desktop shows what it can and skips the rest.

## Alternative

Port the board's reading into the engine (an exception to the porting rule), or show only
App Factory's own runs and caps. Either is a later change; this one keeps the board in one
place.
