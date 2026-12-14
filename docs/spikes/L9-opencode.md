# Spike L9: OpenCode unattended (6 December, night)

OpenCode v2.4.5 at `~/.opencode/bin/opencode` (not on the engine's PATH), set up with Jan's
local server in `~/.config/opencode/opencode.jsonc` (key written in that file, provider
`local`, models `local/claude-opus` and `local/claude-haiku`). Three runs in empty scratch
folders, each started as

    env -i HOME=$HOME PATH=/usr/bin:/bin LANG=C.UTF-8 \
      opencode run --standalone --format json --archived [--auto] "<message>" </dev/null

What was learned:

1. **No terminal needed.** `run` takes the message as arguments, stdin from `/dev/null`,
   `--standalone` uses a private server instead of the background service, `--archived`
   keeps the session out of the user's lists. It exits 0 when the model stops.
2. **Output:** `--format json` prints JSON lines: `step_start`, `text` (`part.text`),
   `tool_use` (`part.tool`, `part.state.status` completed or error, `state.error`),
   `step_finish` (`part.reason` tool-calls or stop, `part.cost`, `part.tokens.input`,
   `output`, `reasoning`, `cache.read`, `cache.write`). Totals = sums over `step_finish`.
   Cost was 0 on the local server (the provider has no prices); that is reported, not
   unknown, but it only means "no price known to OpenCode".
3. **Environment:** with only HOME, PATH and LANG it found its config and the key in it.
   None of the engine's variables are needed. A key kept in the shell
   (`{env:LOCAL_MODEL_API_KEY}`, the old example) would not reach it from the engine.
4. **Permissions do not stop it by default:** without `--auto`, a request to write
   `../outside.txt` was carried out with no prompt (exit 0). With
   `OPENCODE_CONFIG_CONTENT='{"permission":{"external_directory":"deny"}}'` the same
   write failed with "Permission denied: external_directory" and the model reported it.
   So the engine passes a deny-list through that variable, but OpenCode's own tools
   (bash in particular) are still OpenCode's: hard rules 2 and 3 do not hold inside it,
   and the engine checks the workspace before and after.
5. **Timing:** a one-file page took 10 to 14 seconds, two model steps, about 17,000 input
   tokens per step (OpenCode's own system prompt and tool list).
6. OpenCode reads `AGENTS.md` (and `CLAUDE.md`) in its folder as instructions (its docs;
   not tested here). The spec file is never named so (hard rule 6); the adapter checks.
