# ADR-004: The model server — OpenRouter or a local OpenAI-compatible server

- **Status:** accepted after review (section 10 is binding and wins over sections 1–9)
- **Date:** 2026-12-04
- **Milestone:** M2, first part (asked by Jan on 4 December: "an extra option to use local
  models, replacing the OpenRouter base URL, both in the UI and in .env")
- **Inputs:** brief sections 4, 8 (rules 7, 9), 10, 11; ADR-002 sections 7, 9, 10;
  Senate `src/senate/graph/models.py` (`live_models`, `usage_accounting`, `is_openrouter`)
  and `src/senate/settings.py` (`openrouter_base_url`, `model_id`)

Every model call already goes through `models.invoke_model` / `invoke_structured`
(hard rule 7). This record adds the **live provider** behind that entry point and makes
its server configurable: OpenRouter (the default) or any OpenAI-compatible server the user
names, such as Ollama (`http://127.0.0.1:11434/v1`), LM Studio or llama.cpp. The graph,
the plugs and the stages do not change.

## 1. Settings

| Setting | `.env` / environment | Default | Notes |
| --- | --- | --- | --- |
| mode | `FACTORY_MODE` | `scripted` | `scripted` or `live`; `live` now allowed |
| server | `FACTORY_MODEL_SERVER` | `openrouter` | `openrouter` or `custom` |
| base URL | `FACTORY_MODEL_BASE_URL` | `https://openrouter.ai/api/v1` for `openrouter` | required for `custom` |
| builder model | `FACTORY_MODEL_BUILDER` | `anthropic/claude-sonnet-5.5` | the `builder` slot |
| light model | `FACTORY_MODEL_LIGHT` | `anthropic/claude-haiku-5.5` | the `light` slot (shape, review, learn) |
| OpenRouter key | `OPENROUTER_API_KEY` | — | sent **only** to an OpenRouter host |
| custom server key | `FACTORY_MODEL_API_KEY` | — | optional; sent only to the custom base URL |

Defaults for the two model ids are placeholders until Jan picks the builder model (brief
decision 10); they are settings, so changing them needs no code.

**The engine reads the env file.** `Settings.from_env` now reads `Settings.env_file`
(default `<repo>/.env`) with a small parser (`KEY=VALUE` lines, `#` comments, optional
quotes, no interpolation; no new dependency); process environment variables win over the
file. A missing file is fine. Values are never logged or echoed in errors (errors name the
variable only).

**The desktop's settings override the env file.** `PUT /settings/models` writes
`<data>/model-settings.json` (mode 0600, atomic write) with `server`, `base_url`,
`builder_model`, `light_model` only. Precedence per field: the settings file, then the
process environment, then the env file, then the default. **No key is ever set, stored or
returned through the API or the settings file**: keys live only in the env file or the
environment (hard rule 9; brief section 11, "one env file").

**When a change applies.** The engine rebuilds its provider on every model call from the
current settings (cheap: a `ChatOpenAI` object), so a change applies from the next model
call on, in this process and in any other (the file is re-read when its mtime changes). A
stage that is running finishes its current call on the old server. Every `model_calls`
row already records the model id; it now also records the server kind (`server`
column: `scripted`, `openrouter`, `custom`; schema 4).

## 2. Validation (`config.model_server_settings()` → `ModelServer`)

- `base_url` must parse as `http://` or `https://` with a host. **`http://` is allowed only
  for a loopback host** (`localhost`, `127.0.0.0/8`, `::1`); any other host needs
  `https://` (a key or a prompt must not cross a network in clear text).
- `server = openrouter` requires the base URL's host to be `openrouter.ai` or a subdomain
  (`is_openrouter`, ported from Senate); `server = custom` requires that it is **not**.
- Model ids: 1–200 printable characters, no whitespace or control characters.
- Errors are `SettingsError(field)`: 422 from the API with `{"detail": {"error": "invalid
  settings", "fields": [...]}}`, a plain message naming the variable from the CLI.

## 3. Keys never go to the wrong host (hard rule 9)

`live_provider(server: ModelServer)` builds `ChatOpenAI(base_url=…, model=…, api_key=…,
timeout=…, max_retries=0, extra_body=usage_accounting(base_url))` (ported from Senate's
`live_models`), with:

- `openrouter`: `api_key = OPENROUTER_API_KEY`; missing → `SettingsError("OPENROUTER_API_KEY")`
  at the first call (not at start, so scripted mode never needs a key).
- `custom`: `api_key = FACTORY_MODEL_API_KEY` if set, else the literal `"not-needed"`
  (`ChatOpenAI` requires a value and must never fall back to `OPENAI_API_KEY`).
  `OPENROUTER_API_KEY` is **never** passed to a custom server.
- The guard `config.key_for(server) -> str` is the only place that picks a key;
  switch-off `off_rule9_key_host` makes it return `OPENROUTER_API_KEY` for every server;
  `test_rule9_key_host.py` goes red.
- `child_env()` already strips `*_API_KEY`; `FACTORY_MODEL_API_KEY` is covered (test).
- Claude 5.x on OpenRouter takes no `temperature`/`top_p`/`top_k`: none are sent.

## 4. Cost of a local model (hard rule 7)

- OpenRouter: the reply's `usage.cost` (usage accounting) or the price table, as Senate.
- `custom` server whose host is loopback: cost **known, $0** (`cost_status = "local"`), so
  local runs are not stopped by the worst-case estimate for unknown cost.
- `custom` server on another host: cost **unknown**, counted at the worst case (it may be a
  paid service). A model id with no price uses the most expensive price in the table as
  its worst case (as today).

## 5. API and CLI

| Route | Answer |
| --- | --- |
| `GET /settings/models` | 200 `{"mode", "server", "base_url", "builder_model", "light_model", "key_present": bool, "sources": {field: "settings"\|"environment"\|"env-file"\|"default"}}` |
| `PUT /settings/models` | body with any of `server`, `base_url`, `builder_model`, `light_model` (`extra` forbidden — a `key` field is a 422); 200 the new `GET` answer; 422 as section 2 |
| `DELETE /settings/models` | removes the settings file (back to `.env`); 200 the new `GET` answer |
| `POST /settings/models/test` | one tiny call (`"Reply with OK."`, light slot) through `invoke_model` with a 30 s deadline, booked in `model_calls` with `run_id = "settings-test"`; 200 `{"ok": bool, "model_id", "duration_ms", "error": class name or null}`; refused (409 `"scripted mode"`) in scripted mode |

`key_present` says whether the key the current server would use is set — never the key.
`mode` cannot be changed through the API (it is a process setting: restart the engine).
CLI: `factory settings` prints the same as `GET` (one line per field with its source).

## 6. Desktop (M4)

A **Settings** screen on the navigation rail: the mode (read-only, with "restart the
engine to change"), "Model server" as two choices — **OpenRouter** and **Local or other
server (OpenAI-compatible)** — a base URL field (shown for the second choice, with the
hint `http://127.0.0.1:11434/v1` for Ollama), the builder and light model ids, where each
value comes from, whether a key is present ("key found in .env" / "no key — a local server
usually needs none"), **Save**, **Back to .env** and **Test the connection** (disabled in
scripted mode). A 422 is shown as a plain message naming the field. The banner says
"Live — OpenRouter", "Live — local server" or "Scripted — no model, no cost".

## 7. `.env.example`

A committed `.env.example` lists every variable above with comments and no values for
keys, plus an Ollama example block (commented out).

## 8. Readings taken (also in `docs/questions-for-jan.md`)

22. A local (loopback) server's calls cost $0 known; a custom server elsewhere is unknown
    cost at the worst case. *Alternative:* a price per custom model in the settings.
23. The desktop can change the server and model ids but never a key; keys stay in `.env`.
24. The desktop's settings file wins over `.env`, per field, with "Back to .env" to clear it.
25. `http://` only for loopback hosts; anything else needs `https://`.

## 9. Not in this part

The built-in builder's tools, the per-call ledger, the `web-small` browser checks, the
live smoke run (rest of M2, after Jan's choices: builder model, spend limit, browser).

## 10. Review (fresh reader, 4 December): resolutions — binding

1. **Tests never see the real `.env`.** An autouse fixture in `engine/tests/conftest.py`
   sets `FACTORY_ENV_FILE` to an empty temp file and removes `OPENROUTER_API_KEY`,
   `OPENAI_*`, `FACTORY_MODE`, `FACTORY_MODEL_*` and `HTTP(S)_PROXY` from the environment
   for every test; `tests/proc.py` and the switch-off harness pass the same clean
   environment to children. L1 has a test that a real-looking key in the default
   `<repo>/.env` location is not read when `FACTORY_ENV_FILE` is set. Every `FACTORY_*`
   variable and the two keys may come from the file, except `FACTORY_DATA_DIR` and
   `FACTORY_ENV_FILE` (process environment only).
2. **The key guard is keyed on the URL actually used:** `config.key_for(base_url) -> SecretStr`
   returns `OPENROUTER_API_KEY` iff `is_openrouter(base_url)`, else `FACTORY_MODEL_API_KEY`
   or `"not-needed"`. No "pretend this is OpenRouter" hook: OpenRouter is tested at the real
   `https://openrouter.ai/api/v1` through an injected `httpx.MockTransport` (via
   `http_client`), never the network. `test_rule9_key_host.py` holds only tests the
   switch-off breaks (a custom server never receives the OpenRouter key, through the
   provider and through `key_for`); "OpenRouter gets its key", "`OPENAI_API_KEY` never used"
   go to `test_m2_l2_live_provider.py`; `FACTORY_MODEL_API_KEY` joins
   `test_rule9_env.py`'s secrets list.
3. **Cost is decided by the URL the call used, not by settings at booking time.**
   `models.server_of(model)` reads the client's base URL (unwrapped like `model_id_of`):
   OpenRouter → as today (reported, else price table, else unknown); custom on a loopback
   host → `cost_status "local"`, $0 known (`CostStatus` gains `local`); custom elsewhere →
   **unknown, whatever the reply says** (a remote server reporting 0 must not dodge the
   cap). The worst case for unknown is today's flat `caps.UNKNOWN_CALL_WORST_USD` per call
   (section 4's "most expensive price" sentence was wrong). "Loopback = $0" is put to Jan as
   a reading of hard rule 7 (question 22): a paid proxy on 127.0.0.1 would be booked $0.
4. **A run's server and models are fixed when the run starts.** `runs.model_server`
   (schema 4, JSON: `server`, `base_url`, `builder_model`, `light_model`) is written at
   `create_run`; every model call of that run, resumed or not, uses it; a settings change
   applies to the **next run**, not the next call (section 1's "next call" is replaced).
   The settings file is re-validated on every read; `check_layout` refuses a layout where
   `model-settings.json` lies inside the workspaces folder.
5. **The connection test is not a run.** `POST /settings/models/test` uses its own sink:
   one row in `model_calls` with `run_id "settings-test"`, `stage "settings-test"`, round 0,
   attempt 0, **no event**, no budget lookup; at most one test per 10 s (429 `"too soon"`).
   Answers: 200 `{"ok": true|false, "model_id", "duration_ms", "error": class name|null}`
   for a reachable or unreachable server (a 401 from the server is `ok: false`,
   `error: "AuthenticationError"`); 409 `"scripted mode"`; 422 `"invalid settings"`
   `fields: ["OPENROUTER_API_KEY"]` when OpenRouter is chosen and no key is set.
6. **Schema 4 migration:** `ALTER TABLE model_calls ADD COLUMN server TEXT NOT NULL DEFAULT
   'scripted'` and `ALTER TABLE runs ADD COLUMN model_server TEXT` when absent (checked
   with `PRAGMA table_info`), idempotent. The `model_call` event data gains `server`.
7. **`ChatOpenAI` hardening** (langchain-openai 1.8.6): `use_responses_api=False`;
   `api_key` always a non-empty `SecretStr`; `organization` passed explicitly (no
   `OPENAI_ORG_ID` header); an `http_client`/`http_async_client` with
   `follow_redirects=False` and `trust_env=False` (no proxy from the environment, so the key
   cannot travel through `HTTPS_PROXY`); `max_retries=0`; no `temperature`/`top_p`/`top_k`.
   Tests assert each.
8. **URL rules:** parse with `urlsplit`; refuse userinfo, query, fragment, whitespace and
   control characters; loopback means exactly `localhost`, an IPv4 literal in
   `127.0.0.0/8` (dotted quad only) or `::1`, compared on the parsed host — never a string
   prefix; errors never echo the URL.
9. **Names:** `OPENROUTER_BASE_URL` (Senate's name) is refused with
   `SettingsError("OPENROUTER_BASE_URL: use FACTORY_MODEL_BASE_URL")`. The `heavy` slot
   uses the builder model.
10. **Exact JSON for the desktop.** `GET /info` gains `"server": "scripted"|"openrouter"|"custom"`
    and `"local": bool` (banner: "Scripted — no model, no cost", "Live — OpenRouter",
    "Live — local server", "Live — custom server"); the desktop re-reads `/info` after a
    settings change. The settings file holds **all four fields or none**: `PUT` takes the
    full object (`server`, `base_url`, `builder_model`, `light_model`, all required
    strings; `extra` forbidden, so a `key` field is 422 `"invalid request"`), `DELETE`
    removes it. Field names `server`, `base_url`, `builder_model`, `light_model` are known
    names in the API's 422 `fields`. `GET /settings/models` sample:

    ```json
    {"mode": "live", "server": "custom", "base_url": "http://127.0.0.1:11434/v1",
     "builder_model": "qwen3-coder:30b", "light_model": "qwen3:8b", "local": true,
     "key_present": false, "source": "settings"}
    ```

    `source` is `"settings"` (the desktop's file) or `"env"` (environment / `.env` /
    defaults) — one source for the whole set, replacing section 1's per-field `sources`.
11. **What the stub cannot show:** whether a local model returns tool calls at all.
    L5 runs the scripted plugs (`ScriptedBuilder` etc.) on a live model; the real builder
    is later in M2. One test marked `local` (skipped unless `FACTORY_TEST_LOCAL_URL` and
    `FACTORY_TEST_LOCAL_MODEL` are set) runs `invoke_structured` against a real local
    server; free, so it may run unattended when set.
12. **Scope.** This is a brief change asked by Jan on 4 December (local models; brief
    section 11 said "LangChain on OpenRouter for every model call", and section 4's screens
    did not list Settings). Recorded in `docs/questions-for-jan.md` question 26.
13. **"Local" includes the user's own network** (Jan, 4 December: a local model at an IP,
    port and client key). A host is **local** when it is `localhost`, an IP literal in
    `127.0.0.0/8` or `::1`, **or a private-network IP literal**: `10.0.0.0/8`,
    `172.16.0.0/12`, `192.168.0.0/16`, `fc00::/7` (checked with `ipaddress`, on the parsed
    host; hostnames other than `localhost` are not local, since DNS can change). A local
    host may use `http://` and its calls cost $0 known (`local`); anything else needs
    `https://` and is unknown cost. Item 3 and item 8 read "loopback" as "local" in this
    sense. Over `http://` on a LAN the client key travels unencrypted inside that network
    (question 27).

## As built (M2, engine part 1)

- **Where things live.** `config.py`: `read_env_file`, `env_values`, `ModelServer`,
  `validate_model_server`, `is_local_host` (10.13), `is_openrouter` (ported from Senate),
  `current_model_server`, `write_model_settings` / `clear_model_settings`, `key_for`,
  `key_present`, `model_settings_view`. `models.py`: `live_provider`, `LiveModels`,
  `usage_accounting` (ported from Senate), `base_url_of`, `server_of`. `cost.call_cost_at`
  decides cost by the URL the call used. `record.SettingsTestSink` books the connection test.
- **`key_for(base_url, env)`** takes the merged env (`env_values(env_file)`) as a second
  argument instead of reading it itself, so tests and the engine name the env file. It is
  still the only place that picks a key and is called through `config`; the switch-off
  `off_rule9_key_host` turns all 8 tests of `test_rule9_key_host.py` red.
- **`FACTORY_ENV_FILE`** comes from the mapping given to `Settings.from_env`, else the process
  environment, else `<repo>/.env`; so `from_env({})` in a test reads the isolation fixture's
  empty file, never the real one.
- **Pinned HTTP clients.** Besides 10.7, the `httpx` clients refuse (before sending) any
  request whose scheme, host or port differs from the base URL's, and drop the
  `OpenAI-Organization` / `OpenAI-Project` headers: langchain-openai and the openai SDK read
  `OPENAI_ORG_ID` even when `organization=None` is passed, and a LangSmith gateway setting
  could otherwise move the base URL.
- **Error names.** langchain-openai 1.8.6 raises its own subclasses
  (`OpenAIAuthenticationError`); the connection test reports the openai SDK class under it
  (`AuthenticationError`, `APIConnectionError`), as 10.5 says.
- **Scripted runs** store no `model_server` (NULL); a scripted call books `server
  "scripted"`. A live engine handed a run with no stored server refuses it
  (`SettingsError(["model_server"])`, the run is left interrupted).
- **`SettingsError` is a `ValueError`, not an `EngineError`:** a missing key met inside a
  stage is not retried; the run is left interrupted and resumes once the key is set. The CLI
  exits 2 naming the variable.
- **CLI tag:** run lines carry `[live]` in live mode, `[scripted]` otherwise.
- **`/info`** in live mode with invalid settings still answers (`server` from
  `FACTORY_MODEL_SERVER`, `local: false`); `GET /settings/models` answers 422.
- **Env file parsing:** whole-line `#` comments only (no inline comments), optional `export `.
