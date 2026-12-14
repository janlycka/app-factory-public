# Running App Factory on your own model server

This guide is for people who want App Factory to talk to a model server they run
themselves, on their own computer or their own network. Every statement about App Factory's
behaviour links to the file it comes from. Statements about other people's servers say
"check your server's docs" when this repository cannot confirm them.

Paths in links are relative to this `docs/` folder. `models.py` below means
[`engine/src/app_factory/models.py`](../engine/src/app_factory/models.py).

## 1. What you need

- **An OpenAI-compatible server.** App Factory's server kind `custom` is "any
  OpenAI-compatible server" ([`.env.example`](../.env.example),
  [`config.py`](../engine/src/app_factory/config.py) `ServerKind`). Servers people use for
  this include a LiteLLM proxy, vLLM, the llama.cpp server, Ollama's OpenAI endpoint and LM
  Studio. App Factory talks to it with the `openai` SDK through LangChain's `ChatOpenAI`
  (`live_provider` in [`models.py`](../engine/src/app_factory/models.py)), so the server must
  speak the Chat Completions API, not only its own native API.
- **Two models on it** (they may be the same model): a *builder* model and a *light* model
  (section 3).
- **An address App Factory counts as local.** The rule is `is_local_host` in
  [`config.py`](../engine/src/app_factory/config.py). A host is local when it is:
  - the name `localhost`, or
  - an IP literal in `127.0.0.0/8`, `::1`, `10.0.0.0/8`, `172.16.0.0/12`,
    `192.168.0.0/16` or `fc00::/7`.

  No other host name is local by its address, "DNS can change" (same function). So
  `https://myserver.lan:4000/v1` is **not** local by this rule, even if it resolves to
  `192.168.1.20`. Write the IP address, or say so yourself:
  - **`FACTORY_MODEL_LOCAL=1`** marks a `custom` server local whatever its address
    (`model_local_flag`, `mark_local` and `ModelServer.local` in
    [`config.py`](../engine/src/app_factory/config.py)). Its calls are then booked `local`
    at $0 (`call_cost_at` in [`cost.py`](../engine/src/app_factory/cost.py)). `0` or empty
    leaves the address rule as it is; any other value stops the engine at start, naming
    the variable. It never makes OpenRouter, Anthropic or OpenAI local. Settings in the
    desktop shows "local (set by FACTORY_MODEL_LOCAL)", and `factory settings` prints
    `local_set_by: FACTORY_MODEL_LOCAL`.
  - The flag changes the booking, not the URL check: `http://` to a host name is still
    refused (next list). Use `https://`, or the IP address.

Why the address matters:

- **Cost.** A call to a `custom` server on a local host (or marked local by
  `FACTORY_MODEL_LOCAL=1`) is booked as $0 with status `local`, even when the reply has no
  usage. A `custom` server anywhere else is booked as cost
  unknown (`call_cost_at` in [`cost.py`](../engine/src/app_factory/cost.py)). An unknown cost
  counts against the run's cost cap at $0.50 per call (`UNKNOWN_CALL_WORST_USD` in
  [`caps.py`](../engine/src/app_factory/caps.py)). The default cap is $2.00 (`max_cost_usd`,
  same file), so a non-local server stops a run with `cap:cost` after about four calls
  unless you raise `FACTORY_MAX_COST_USD` or set `FACTORY_MODEL_LOCAL=1`.
- **http or https.** `http://` is accepted only for a local host; anything else needs
  `https://` (`_url_ok` in [`config.py`](../engine/src/app_factory/config.py)).
- **OpenCode.** When the engine's server is `custom` and local (by its address or by
  `FACTORY_MODEL_LOCAL=1`), an OpenCode build is pinned
  to that same server (`pinned` and `opencode_config` in
  [`outside_builder.py`](../engine/src/app_factory/outside_builder.py)). Otherwise OpenCode
  uses its own setup.

Two more rules from the pinned HTTP client (`_http_clients` in
[`models.py`](../engine/src/app_factory/models.py)): App Factory does **not follow
redirects**, ignores `HTTP_PROXY` and other proxy variables (`trust_env=False`), and refuses
any request to a host other than the base URL's scheme, host and port. A server that
answers with a redirect (for example from `/v1` to `/v1/`) fails.

## 2. The endpoints App Factory calls

All paths are relative to `FACTORY_MODEL_BASE_URL`, so the base URL usually ends in `/v1`.
Every request carries `Authorization: Bearer <key>`, where the key is
`FACTORY_MODEL_API_KEY`, or the literal text `not-needed` when that is empty (`key_for` and
`NO_KEY` in [`config.py`](../engine/src/app_factory/config.py)). The headers
`openai-organization` and `openai-project` are removed before sending
([`models.py`](../engine/src/app_factory/models.py) `_DROPPED_HEADERS`).

| Method | Path | What App Factory uses it for | Required? | Request features it relies on | If it is missing or fails |
| --- | --- | --- | --- | --- | --- |
| POST | `/chat/completions` | Every text call: shape, overview, layouts, build, review, learn, pitch, and "Test the connection" ([`models.py`](../engine/src/app_factory/models.py) `live_provider`, `use_responses_api=False`) | **Required** | Structured replies as a **forced tool call**: one tool named after the reply's schema, `tool_choice` naming it, `parallel_tool_calls: false` (`invoke_structured` in [`models.py`](../engine/src/app_factory/models.py), LangChain's `method="function_calling"`). The built-in builder sends **four tools** (`list_files`, `read_file`, `write_file`, `run_check`) with tool results fed back over many turns ([`builder.py`](../engine/src/app_factory/builder.py) `TOOL_SCHEMAS`). Review and pitch add **`image_url` content parts** holding PNG or JPEG data URLs ([`plugs.py`](../engine/src/app_factory/plugs.py) `image_url`, [`pitch.py`](../engine/src/app_factory/pitch.py) `revise_messages`). The pitch sets **`max_tokens` 24000** (`MAX_OUTPUT_TOKENS`, `bounded` in [`pitch.py`](../engine/src/app_factory/pitch.py)); other calls send none. `usage` in the reply is read for token counts (`usage_of` in [`cost.py`](../engine/src/app_factory/cost.py)) but is not needed for cost on a local server. | Nothing works. A connection error, a 429 or a 5xx is retried by re-running the stage, at most `FACTORY_MAX_RETRIES` (default 2) more times; a 400, 401, 403 or 404 is not retried (`transient` in [`models.py`](../engine/src/app_factory/models.py); `run_stage` in [`nodes.py`](../engine/src/app_factory/nodes.py)). A busy server gets a short pause before the retry: the server's `Retry-After` (seconds, at most 60) when it sends one, else 5 s, then 15 s, then 30 s; a 5xx waits 5 s. The pause counts against the run's time cap. |
| POST | `/chat/completions` (image shape) | First try at drawing a phone app's icon: body has `modalities: ["image", "text"]` and `image_config: {"aspect_ratio": "1:1"}`; the image is read from `choices[0].message.images[0].image_url.url`, only as a PNG data URL (`draw_image`, `_chat_image` in [`models.py`](../engine/src/app_factory/models.py)) | Optional | As described; a `url` in the reply is never fetched | A 404 or 405, or a 400 whose body contains `images/generations`, moves on to the next row. Any other error: no icon (section 3). |
| POST | `/images/generations` | Fallback for the icon: `n: 1`, `size: "1024x1024"`, `response_format: "b64_json"`; the image is `data[0].b64_json` (`draw_image`, `_generations_image` in [`models.py`](../engine/src/app_factory/models.py)) | Optional | `b64_json` replies only; a `url` is never fetched | No icon: the app keeps Flutter's icon ([`icons.py`](../engine/src/app_factory/icons.py) `dress`). |
| GET | `/models` | Lists the server's **image** models for icons and for Settings' "Image model" picker. Only entries whose `architecture.output_modalities` or top-level `output_modalities` contains `"image"` count (`image_models_of`, `list_image_models` in [`icons.py`](../engine/src/app_factory/icons.py)); 10 s deadline (`LIST_SECONDS`). Not asked for a new icon when `FACTORY_IMAGE_MODEL` is set (`dress` in [`icons.py`](../engine/src/app_factory/icons.py)) | Optional | The OpenAI list shape `{"data": [{"id": ...}, ...]}` plus the modality field above | Settings shows "Your model server offers no image model." and no icon is drawn ([`icons.py`](../engine/src/app_factory/icons.py) `NO_IMAGE_MODEL`, [`app_icon.dart`](../desktop/lib/ui/app_icon.dart)). A plain OpenAI-style list has no modality field: name the image model with `FACTORY_IMAGE_MODEL` (section 3). The text models are **not** looked up here: App Factory sends the model ids you typed. |
| POST | `/embeddings` | Finding similar earlier builds ("precedents") at the plan stage, and indexing finished builds (`embed`, `LiveEmbedder` in [`models.py`](../engine/src/app_factory/models.py); [`runner.py`](../engine/src/app_factory/runner.py)). Body: `model`, `input` (a list), `encoding_format: "float"`. On a `custom` server only when `FACTORY_EMBEDDING_MODEL` is set (`embedding_model_id` in [`models.py`](../engine/src/app_factory/models.py)) | Optional | One vector per input text | The plan stage searches by keyword only and the run's log says "Similar earlier builds found by keyword only (the embedding call failed)" (`embed_or_none` in [`nodes.py`](../engine/src/app_factory/nodes.py), [`words.dart`](../desktop/lib/ui/words.dart)). The run goes on. |

App Factory makes no other calls to the model server. It never calls `/messages` on a
`custom` server: the Anthropic client is used only for `api.anthropic.com`
([`models.py`](../engine/src/app_factory/models.py) `live_provider`).

**Timeouts.** Each call has a wall-clock deadline; the HTTP request itself gets the deadline
plus 30 s (`REQUEST_MARGIN_SECONDS` in [`models.py`](../engine/src/app_factory/models.py)).
The deadlines are: shape, overview and layouts 60 s (`MODEL_SECONDS` in
[`nodes.py`](../engine/src/app_factory/nodes.py)); one built-in builder step 180 s
(`BUILDER_CALL_SECONDS` in [`builder.py`](../engine/src/app_factory/builder.py)); review
120 s and learn 60 s (`REVIEW_SECONDS`, `LEARN_SECONDS` in
[`plugs.py`](../engine/src/app_factory/plugs.py)); an embedding 20 s (`EMBED_SECONDS`); an
icon 120 s for both tries together (`IMAGE_SECONDS`); a pitch call 240 s (`CALL_SECONDS` in
[`pitch.py`](../engine/src/app_factory/pitch.py)); "Test the connection" 30 s
(`SETTINGS_TEST_SECONDS` in [`runner.py`](../engine/src/app_factory/runner.py)). A slow
local model can raise the builder step's deadline with `FACTORY_BUILDER_CALL_SECONDS`. That
one variable is read from the engine's **process environment only**, not from `.env`
(`call_seconds` in [`builder.py`](../engine/src/app_factory/builder.py)). No client-side
retries: `max_retries=0` everywhere ([`models.py`](../engine/src/app_factory/models.py)).

**Your server's own timeout.** A proxy or adapter in front of the model (LiteLLM, nginx, a
small adapter of your own) often cuts a request after a minute or less. App Factory's calls
can take much longer: a pitch call can take about 3 minutes, a builder step up to 180 s.
Raise the proxy's request timeout to **at least 5 minutes**. On 11 December Jan's adapter cut
every request at 55 s, and the first live pitch failed with a 504. A request cut by the
server's timeout (HTTP 504 or 408, or a body that names a timeout), or by the engine's own
deadline, is recorded as "the model server timed out" in the run's events, the pitch's status
and the stage's error.

## 3. Which model each stage uses, and what it must do

A server has two model slots: `FACTORY_MODEL_BUILDER` and `FACTORY_MODEL_LIGHT`
([`config.py`](../engine/src/app_factory/config.py) `ENV_NAMES`). The `light` slot uses the
light model; `builder` and `heavy` use the builder model (`live_provider` in
[`models.py`](../engine/src/app_factory/models.py)).

| Call (role) | Stage it counts as | Slot by default | Where |
| --- | --- | --- | --- |
| `shape`, `overview`, `layouts` | shape | light | [`nodes.py`](../engine/src/app_factory/nodes.py) |
| `builder:r<round>:s<step>` (built-in builder) | build | builder | [`builder.py`](../engine/src/app_factory/builder.py) |
| `reviewer:r<round>` | review | light | [`plugs.py`](../engine/src/app_factory/plugs.py) |
| `learner` | learn | light | [`plugs.py`](../engine/src/app_factory/plugs.py) |
| `pitch` | none (no per-stage choice) | builder | [`pitch.py`](../engine/src/app_factory/pitch.py) `SLOT` |
| `settings-test` ("Test the connection") | none | light | [`runner.py`](../engine/src/app_factory/runner.py) `test_model_settings` |
| icon | none | its own image model (below) | [`icons.py`](../engine/src/app_factory/icons.py) |
| embeddings | none | `FACTORY_EMBEDDING_MODEL` | [`config.py`](../engine/src/app_factory/config.py) |

**Per-stage overrides.** In the desktop's full view, Settings has "Model per stage": `cheap`,
`balanced` or `best` for shape, build, review and learn. `cheap` uses the light model,
`best` the builder model, `balanced` the table above
([`stage_models.py`](../engine/src/app_factory/stage_models.py)). It is saved in
`data/stage-models.json` and applies to runs started afterwards. The build choice applies to
the built-in builder only.

What the models must be able to do:

- **Tool calling (required, both models).** Every structured reply is a forced tool call
  (section 2). The builder model must also choose among four tools and keep going over many
  turns. A builder reply with no tool call is taken as "finished" and checked against the
  criteria; a failed model call after the first step ends that build attempt with the work
  so far ([`builder.py`](../engine/src/app_factory/builder.py) `build`). A model or server that ignores `tool_choice`, or answers in plain text, gives
  "no valid ..." errors and the stage is retried until it stops the run with `cap:retries`
  (`StructuredOutputError` in [`models.py`](../engine/src/app_factory/models.py), `check_caps`
  in [`caps.py`](../engine/src/app_factory/caps.py)). There is a `json_schema` mode in the
  code, but only evaluation A's judge uses it; runs do not (`json_schema=True` appears only
  in [`eval_a.py`](../engine/src/app_factory/eval_a.py)).
- **Image input (optional).** Two calls send images:
  - **Review** (light slot) sends the latest check's screenshot. If the server answers that
    call with an HTTP error, or with a 429 or 5xx, the review is asked again once without
    the image, and rules that can only be checked from a screenshot are left out of that
    review (`LiveReviewer.review` in [`plugs.py`](../engine/src/app_factory/plugs.py)).
    Findings that cite a screenshot rule are then dropped (`review` in
    [`nodes.py`](../engine/src/app_factory/nodes.py), `keep_cited`). If a cap blocks that
    second call, the run stops, and when it is resumed that round's review runs without
    the image (`ReviewFallbackCappedError` in [`errors.py`](../engine/src/app_factory/errors.py),
    `review_image_refused_round` in [`nodes.py`](../engine/src/app_factory/nodes.py)).
    A connection failure is not retried without the image.
  - **Pitch** (builder slot): the revise call shows the model both pages as PNGs. "A server
    that refuses the images ends the revise and the drawing stays as drawn"
    ([`pitch.py`](../engine/src/app_factory/pitch.py) module text).

  Nothing else degrades without image input.
- **Image generation (optional, phone apps only).** Only a phone app gets an icon
  (`NOT_PHONE` in [`icons.py`](../engine/src/app_factory/icons.py)). **`FACTORY_IMAGE_MODEL`**
  names the image model directly: it is used even when `GET /models` does not mark it as an
  image model, and Settings' "Image model" shows it as set by `.env` (`dress`, `models_view`
  in [`icons.py`](../engine/src/app_factory/icons.py)). Without it the image model is
  picked from `GET /models` (section 2): your choice in Settings' "Image model", else the
  first listed id containing `gpt`, else the first listed (`default_model`). The image must
  be a square PNG of 512 to 2048 pixels, 8-bit, at most 4 MB, not interlaced
  (`png_problem`). A JPEG is refused and marked in the picker. When any of this fails the
  result approval shows a line such as "Your model server offers no image model; the app
  keeps Flutter's icon." (`line_for`, `dress` in [`icons.py`](../engine/src/app_factory/icons.py)).
- **Embeddings (optional).** On a `custom` server, App Factory makes **no embedding call**
  unless `FACTORY_EMBEDDING_MODEL` is set: earlier builds are then found by keyword, and the
  setup checklist's "A model answers" row says so in one line (`embedding_model_id` in
  [`models.py`](../engine/src/app_factory/models.py), `model_note` in
  [`setup_check.py`](../engine/src/app_factory/setup_check.py)). Set it to an embedding
  model your server has to search by meaning. On the other servers the default is
  `openai/text-embedding-3-small` ([`config.py`](../engine/src/app_factory/config.py)
  `DEFAULT_EMBEDDING_MODEL`). `FACTORY_PRECEDENTS=off` turns the feature off altogether.

## 4. The `.env` recipe

Copy `.env.example` to `.env` in the top folder. `.env` is never committed. The lines for a
`custom` server, with placeholder values ([`.env.example`](../.env.example)):

```
FACTORY_MODE=live
FACTORY_MODEL_SERVER=custom
FACTORY_MODEL_BASE_URL=http://192.168.1.20:4000/v1
FACTORY_MODEL_BUILDER=your-builder-model-id
FACTORY_MODEL_LIGHT=your-light-model-id
FACTORY_MODEL_API_KEY=your-key
```

Optional lines:

```
# Count the server as local (booked $0) although its address is a host name:
FACTORY_MODEL_LOCAL=1
# The model id your server uses for embeddings (unset: earlier builds found by keyword):
FACTORY_EMBEDDING_MODEL=your-embedding-model-id
# The image model for phone app icons, when GET /models does not mark it as one:
FACTORY_IMAGE_MODEL=your-image-model-id
```

Notes, each from [`config.py`](../engine/src/app_factory/config.py) unless named:

- `FACTORY_MODEL_BASE_URL` is required for `custom`; there is no default.
- `FACTORY_MODEL_API_KEY` is optional. Without it the engine sends `not-needed`. It is sent
  only to `FACTORY_MODEL_BASE_URL`; `OPENAI_API_KEY` is never used for a `custom` server.
- Model ids: 1 to 200 printable characters, no spaces.
- Lines are `KEY=VALUE`; no comment at the end of a line ([`.env.example`](../.env.example)).
- `FACTORY_MODEL_LOCAL` takes `1`, `0` or nothing; `FACTORY_IMAGE_MODEL` and
  `FACTORY_EMBEDDING_MODEL` are model ids. A bad value stops the engine at start, naming the
  variable. All three are read at start: restart the engine after changing them.
- The process environment wins over `.env`, and the desktop's saved settings
  (`data/model-settings.json`) win over both for the server and the two models.
  `FACTORY_MODEL_LOCAL=1` applies to a `custom` server saved there too.
- `FACTORY_MODE` is read at start: restart the engine after changing it.

**The same values in the desktop app** ([`settings_screen.dart`](../desktop/lib/ui/settings_screen.dart)):

- Settings, "Model server": choose "Local or other server (OpenAI-compatible)", then fill in
  "Base URL", "Builder model" and "Light model", and press **Save**. This writes
  `data/model-settings.json` through `PUT /settings/models`
  ([`api.py`](../engine/src/app_factory/api.py)). "Back to .env" deletes it
  (`DELETE /settings/models`). Saved values apply to the next run.
- Keys are never entered in the desktop. The screen only says "Key found in .env", or "No key
  set — put FACTORY_MODEL_API_KEY in .env if your server needs one".
- **Test the connection** (`POST /settings/models/test`) sends one call, "Reply with OK.",
  to the **light** model, with no tools, and shows "Connection ok: <model> answered in ...".
  It needs live mode and the saved settings, and runs at most once per 10 s
  (`test_model_settings`, `SETTINGS_TEST_INTERVAL` in
  [`runner.py`](../engine/src/app_factory/runner.py)). It does **not** test the builder
  model, tool calling, images or embeddings. Use the `curl` checks in section 5 for those.
- "Image model" lists what `GET /settings/icon-models` found on your server
  ([`icons.py`](../engine/src/app_factory/icons.py) `models_view`); a choice is saved at once
  (`PUT /settings/icon-model`). With `FACTORY_IMAGE_MODEL` set it shows that model, "set by
  .env", and offers no choice.
- "Model per stage" (full view) reads and writes `GET`/`PUT /settings/stages`
  ([`stage_models.py`](../engine/src/app_factory/stage_models.py)).
- The setup checklist's first row, "A model answers", turns green after a successful
  connection test ([`setup_check.py`](../engine/src/app_factory/setup_check.py)
  `model_state`). A `custom` server needs no key for that row.

## 5. Worked example: Ollama on another computer

Ollama is the example `.env.example` and the Settings screen already use
(`http://127.0.0.1:11434/v1`). The model ids below are the ones in
[`.env.example`](../.env.example); pick your own. Ollama commands and flags are not part of
this repository: **check Ollama's docs** for each.

On the server computer (here `192.168.1.20`):

```
ollama pull qwen3-coder:30b
ollama pull qwen3:8b
OLLAMA_HOST=0.0.0.0:11434 ollama serve
```

`OLLAMA_HOST` makes Ollama listen on the network instead of only on 127.0.0.1 (check
Ollama's docs). Ollama's default context window may be shorter than App Factory's prompts
(the builder's history grows each step); check Ollama's docs for its context length
setting.

In `.env` on the App Factory computer:

```
FACTORY_MODE=live
FACTORY_MODEL_SERVER=custom
FACTORY_MODEL_BASE_URL=http://192.168.1.20:11434/v1
FACTORY_MODEL_BUILDER=qwen3-coder:30b
FACTORY_MODEL_LIGHT=qwen3:8b
```

`FACTORY_MODEL_API_KEY` stays empty: the engine sends `not-needed`. Without
`FACTORY_EMBEDDING_MODEL` no embedding call is made and earlier builds are found by keyword;
if your Ollama has an embedding model, set `FACTORY_EMBEDDING_MODEL` to its id.

Check the server from the App Factory computer before the first run:

```
curl http://192.168.1.20:11434/v1/models
```

Then check that the light model answers a **forced** tool call, which every structured
reply relies on:

```
curl http://192.168.1.20:11434/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"qwen3:8b",
       "messages":[{"role":"user","content":"Say hello."}],
       "tools":[{"type":"function","function":{"name":"Reply",
         "parameters":{"type":"object","properties":{"text":{"type":"string"}},
         "required":["text"]}}}],
       "tool_choice":{"type":"function","function":{"name":"Reply"}}}'
```

A good answer has `choices[0].message.tool_calls` with one call named `Reply`. Run it again
with the builder model's id. If the answer is plain text, that model or server will not
work for App Factory's structured calls (section 6).

Start the engine, open Settings in the desktop app, and press **Test the connection**.

Expect no icons for phone apps unless you name an image model: Ollama's `/v1/models` is not
known to report `output_modalities` (so set `FACTORY_IMAGE_MODEL`), and this repository does
not show that Ollama serves `/images/generations` (check Ollama's docs). If your light model takes no images, the
review runs text-only (section 3).

A LiteLLM proxy in front of several back ends works the same way: base URL
`http://<its IP>:<its port>/v1`, its master or virtual key in `FACTORY_MODEL_API_KEY`, and
the model names from its config as the two model ids. Whether its `/models` reports
`output_modalities` for image models depends on its version and config: check LiteLLM's
docs, or set `FACTORY_IMAGE_MODEL`. Raise its request timeout to at least 5 minutes
(section 2).

## 6. Troubleshooting

**"Test the connection" results.** The engine answers with the provider error's class name
(`_error_name` in [`runner.py`](../engine/src/app_factory/runner.py)); the desktop puts
words in front (`testErrorWords` in
[`settings_screen.dart`](../desktop/lib/ui/settings_screen.dart)):

| You see | Likely cause | What to do |
| --- | --- | --- |
| "No connection: the server could not be reached (APIConnectionError)." | Wrong IP or port, server not running, server listening on 127.0.0.1 only, a firewall | `curl <base URL>/models` from the App Factory computer. Make the server listen on the network address. |
| "No connection: no answer in time (APITimeoutError)." | The model is still loading, or the machine is slow | Try again once the model is loaded. The test's deadline is 30 s. |
| "No connection: the server refused the key (AuthenticationError)." or "(PermissionDeniedError)" | 401 or 403: the server wants a key, or a different one | Put the server's key in `FACTORY_MODEL_API_KEY` in `.env` and restart the engine. |
| "No connection: the server does not know this model or address (NotFoundError)." | 404: a typo in the light model's id, or a base URL without `/v1` (or with it, on a server that does not use it) | Compare the id with `curl <base URL>/models`. Check that `<base URL>/chat/completions` is the right path. |
| "No connection: the server says too many requests (RateLimitError)." | 429: the server is busy, often a one-request-at-a-time server serving someone else | Wait, or stop the other client. During a run the engine pauses before each retry (section 2). |
| "No connection: the call failed (...)" | Any other error class, for example a 400 (`BadRequestError`) | Read the server's own log. |
| "Tested a moment ago: wait a few seconds and try again." | The engine's own limit: one test per 10 s | Wait. |
| "The engine runs scripted: there is no model to test. Set FACTORY_MODE=live in .env and restart the engine." | `FACTORY_MODE` is not `live` | As it says. |
| "The engine did not accept the base URL. Check what you typed." | The URL failed `_url_ok`: for example `http://` to a host that is not local, a `?` or `#` in it, or a user name in it ([`config.py`](../engine/src/app_factory/config.py)) | Use the IP address, or `https://`. |
| "Fix the FACTORY_MODEL_ lines in .env and restart the engine (...)." (after "Back to .env") | The `.env` values are invalid, for example no `FACTORY_MODEL_BASE_URL` for `custom` | As it says. |

**During a run.** These come from [`nodes.py`](../engine/src/app_factory/nodes.py),
[`runner.py`](../engine/src/app_factory/runner.py) and
[`words.dart`](../desktop/lib/ui/words.dart):

- **"Stopped: the model server failed N times in a row".** A stage failed three times (1 +
  `FACTORY_MAX_RETRIES`, [`caps.py`](../engine/src/app_factory/caps.py)). Common causes on a
  local server: a server busy for longer than the pauses, 5xx errors, "the model server
  timed out" (raise your proxy's timeout, section 2), or a model that does not return the
  tool call
  (`StructuredOutputError`, "<stage> gave no valid <Schema>",
  [`models.py`](../engine/src/app_factory/models.py)). Run the `curl` tool-call check in
  section 5 with the model that stage uses.
- **The run shows "interrupted (can be resumed)".** A non-retryable error left the stage:
  a 400, 401, 403 or 404 from the server (`transient` in
  [`models.py`](../engine/src/app_factory/models.py); `_invoke` in
  [`runner.py`](../engine/src/app_factory/runner.py) records `run_interrupted` with the error
  class only). Fix the key, model id or base URL, then resume.
- **A run stopped on cost after a few calls, with a server you thought was free.** The
  base URL is not local (section 1), so each call counts $0.50. Set `FACTORY_MODEL_LOCAL=1`
  if the server is yours.
- **A run stopped on time.** Working time passed `FACTORY_MAX_SECONDS` (default 1800 s,
  [`caps.py`](../engine/src/app_factory/caps.py)). Slow local models may need more.
- **"Similar earlier builds found by keyword only (this server has no embeddings)" or
  "(the embedding call failed)".** Not an error: see `/embeddings` in section 2 and
  `FACTORY_EMBEDDING_MODEL` in section 3.
- **"Your model server offers no image model; the app keeps Flutter's icon."**, or "the
  image call failed", or "the image model sent no usable icon" in the result approval: see
  image generation in section 3. On a plain OpenAI-style server, set `FACTORY_IMAGE_MODEL`.

## 7. Known limits

- **One-request-at-a-time servers.** A busy server gets a short pause before each retry
  (`Retry-After`, else 5, 15 and 30 s; section 2), but a server busy with another client for
  longer than that still uses up the three attempts and stops the run. In evaluation C on
  11 December, before the pauses, six runs were lost this way while another agent used the
  same server ([`docs/evals/regression.md`](evals/regression.md),
  [`C-20261211-0439-full-5895eac9.md`](evals/C-20261211-0439-full-5895eac9.md)). Give App
  Factory the server to itself during runs and evaluations, or raise `FACTORY_MAX_RETRIES`.
- **Small models shape and build worse.** This is judgement, not measured in this
  repository: the evaluations here ran on larger hosted-class models. What the code makes
  hard for a small model: every structured reply must be a correct forced tool call, and the
  built-in builder must use four tools well over up to `FACTORY_MAX_BUILDER_CALLS` (default
  20) steps, with the guard stopping builds that loop or stall
  ([`caps.py`](../engine/src/app_factory/caps.py), [`builder.py`](../engine/src/app_factory/builder.py)).
  ADR-004 notes that its tests could not show "whether a local model returns tool calls at
  all" ([`ADR-004`](decisions/ADR-004-model-server.md), point 11).
- **No streaming, no client retries.** Each call is one request with a deadline (section 2).
  A model that needs longer than the deadline fails the call.
- **Images and icons depend on your server.** Without image input, reviews are text-only;
  without an image model (listed with `output_modalities`, or named in
  `FACTORY_IMAGE_MODEL`), phone apps keep Flutter's icon.
