# OpenCode as a builder: what to set up in OpenCode

App Factory can hand the build to OpenCode (an external builder, like Claude Code or
Codex; brief section 5, question 42). **OpenCode never takes a key from App Factory.**
The engine starts it in the run's workspace with none of the engine's environment
variables (hard rule 9), so OpenCode must already be set up on its own. If it is not,
OpenCode has no model, and the build fails.

> Status: built (ADR-017, milestone M11). The adapter is tested with a stand-in program,
> not with OpenCode itself. The live check on a real OpenCode has not run yet.
> Choose it per idea at the spec approval, for example
> `factory answer <run> spec --approve --builder opencode`.

## 1. Install OpenCode

```bash
curl -fsSL https://opencode.ai/install | bash    # or: npm i -g opencode-ai@latest
```

The install script puts the program at `~/.opencode/bin/opencode`. Open a new terminal,
then `opencode --version` (or `~/.opencode/bin/opencode --version`) should print a
version.

## 2. Give OpenCode a model: one of two ways

**A. A local or self-hosted model.** Any server with an OpenAI-compatible API: Ollama,
LM Studio, llama.cpp, or the same server you set as `FACTORY_MODEL_BASE_URL`.

1. Copy the example: `cp opencode.example.jsonc ~/.config/opencode/opencode.jsonc`
   (if that file exists already, merge the `provider`, `model` and `small_model` parts in).
2. Change the lines marked `CHANGE`: the server address (`baseURL`), the key
   (`apiKey`), the model ids under `models`, and `model` / `small_model`
   (`local/<model id>`). For example, a server that offers `claude-opus` and
   `claude-haiku` gives `"model": "local/claude-opus"` and
   `"small_model": "local/claude-haiku"`.
3. **The key goes into that file as it is** (`"apiKey": "<the key>"`), not into this
   repository and not only into your shell. Then make the file readable only by you:
   `chmod 600 ~/.config/opencode/opencode.jsonc`. If the server needs no key, delete the
   `apiKey` line.

   Why: when App Factory starts OpenCode, it passes none of its own environment variables
   (hard rule 9: the engine's keys never reach a workspace). A key kept only in the shell
   (`export LOCAL_MODEL_API_KEY=...` with `"apiKey": "{env:LOCAL_MODEL_API_KEY}"`)
   therefore does not reach OpenCode. That form works only if you start OpenCode by hand
   from that shell.
4. Check: `opencode models local` lists your models.

**B. A hosted provider** (OpenCode Zen, Anthropic, OpenAI, GitHub Copilot, ...): run
`opencode auth login` **in a normal terminal** (it is a menu: arrow keys and Enter; from a
window that passes no keys through, such as Claude Code's `!` prefix, it looks frozen),
pick the provider, sign in or paste the key. OpenCode keeps it in
`~/.local/share/opencode/auth.json`, which also reaches OpenCode when the engine starts
it. Choose the model with `"model"` in `~/.config/opencode/opencode.jsonc` or with
`/models` inside OpenCode. A hosted model costs money; App Factory does not see that cost.

## 3. What App Factory does and does not do

**Where it finds OpenCode.** `FACTORY_OPENCODE_BIN` if set (a wrong path there is "not
found"; it does not fall back), else `opencode` on the engine's `PATH`, else
`~/.opencode/bin/opencode`. The program must be a real executable file outside the
workspaces folder. If it is not found, the spec approval does not offer OpenCode; if it
is gone when the build starts, the run stops with `builder: opencode not found`.

**How it starts OpenCode.** One try is one start of

```
opencode run --standalone --format json --archived --auto --file <message file> "Build what the attached file describes."
```

in the run's workspace, in its own process group, with stdin empty and stderr dropped.
The message is the same spec, criteria and file list the built-in builder gets, each in
an escaped block, after a fixed first paragraph (build in this folder only, no server, no
installs, no network, no dot-files, no `AGENTS.md` or `CLAUDE.md`). No file is written
into the workspace for it: it goes in a file in the run's artifacts folder, readable only
by your user and removed after each try, never on OpenCode's command line.

**Its environment** is built from nothing: `HOME`, the `XDG_*` folders when set, a fixed
`PATH` and `LANG`, `NO_COLOR=1`, `GIT_CEILING_DIRECTORIES` (so OpenCode takes the
workspace, not the App Factory repository above it, as the project),
`OPENCODE_DISABLE_AUTOUPDATE=1`, `OPENCODE_DISABLE_CLAUDE_CODE=1` (no `CLAUDE.md` or
Claude skills), `OPENCODE_DISABLE_PROJECT_CONFIG=1` (no `AGENTS.md` or project settings
from the folders above the workspace) and `OPENCODE_CONFIG_CONTENT`. No key, no `FACTORY_*` setting.

**The settings it passes** in `OPENCODE_CONFIG_CONTENT`, which OpenCode merges over your
own file:

```json
{"permission": {"*": "deny", "read": "allow", "edit": "allow", "write": "allow",
                "glob": "allow", "grep": "allow", "list": "allow",
                "external_directory": "deny"},
 "autoupdate": false, "share": "disabled"}
```

So OpenCode may only read, search and write files, and only inside the workspace: no
shell, no web, no sub-agents. These denies are enforced by OpenCode, not by App Factory.

**The model.** When App Factory's own model server is local (a custom server on this
computer or the local network), it also pins OpenCode to that server: the provider named
by `FACTORY_OPENCODE_PROVIDER` (default `local`, as in `opencode.example.jsonc`) gets
`enabled_providers`, the server's `baseURL`, and App Factory's builder and light models
as `model` and `small_model`. The key, if the server needs one, still comes from that
provider's entry in your own `opencode.jsonc`, so the provider name must match. With any
other server, nothing is pinned and OpenCode uses its own setup.

**What it checks around each try.**

- Before: the workspace must hold no link, hard link, special file, dot-file or agent
  file (`AGENTS.md`, `CLAUDE.md`, `opencode.json` and similar). If it does, the run stops
  and nothing is deleted. The same goes for an `AGENTS.md`, `CLAUDE.md`, `.opencode` or
  `opencode.json(c)` in any folder from the workspace's parent up to the data folder:
  the run stops and the file is left alone. Folders above the data folder are not
  checked.
- The app's own `.git` is moved out during the try; an empty throwaway repository stands
  in for it, and is removed after.
- After: links, hard links, special files, dot entries and agent files that OpenCode
  left are removed and listed in the result. A link pointing outside the workspace is
  counted as a write-outside attempt. Files of other types and a workspace over the size
  limits are kept and counted.
- Then the criteria probe runs. Exit 0 is a "done" claim; the probe decides. A refused
  claim gets one more try with the failing criteria; a second refusal ends the attempt.
  A fix round after review is a new try. The loop and stall guard works over every try of
  the run.
- At the run's time cap the process group is killed (SIGTERM, then SIGKILL after 5 s),
  and processes that left the group are found by a mark in their environment and killed.

**What it records.** Per try: exit code, seconds, and the calls, tokens and cost OpenCode
reports, one cost row per step. A reported cost of 0 is booked as 0 only when App Factory
pinned the model to its own local server; otherwise as unknown, which counts $0.50 a call
against the run's cost cap. Nothing else of OpenCode's output is kept: no tool calls, no
file contents.

**What it does not see**, listed in every result: OpenCode's single steps, commands,
reads or writes outside the workspace (unless a link is left), network requests besides
the model calls, processes that left the group and cleared their environment, the cost
of calls it did not report, its built-in prompt and your global OpenCode settings, a copy
of the message it may keep, and instruction files above the data folder. Hard rules 2 and 3 do not hold inside
OpenCode; ADR-017 section 8 lists what holds.

**Evaluation C** can run with it as its own baseline, never compared with the built-in
builder: `factory eval c smoke --cases evals/c2/cases.json --builder opencode`, then
`factory eval c run` with the same options.
