# ADR-008: Anthropic and OpenAI as model servers

- **Status:** accepted (Jan asked for it 4 December; the new dependency `langchain-anthropic`
  approved the same day)
- **Extends:** ADR-004 (model server). Everything there holds unless changed here.

## 1. Two more server kinds

`ServerKind` becomes `openrouter | custom | anthropic | openai`.

| Server | Base URL (fixed, not editable) | Key (env file only) | Client |
| --- | --- | --- | --- |
| `anthropic` | `https://api.anthropic.com` | `ANTHROPIC_API_KEY` | `langchain_anthropic.ChatAnthropic` (Anthropic's official SDK underneath) |
| `openai` | `https://api.openai.com/v1` | `OPENAI_API_KEY` | `ChatOpenAI`, hardened as in ADR-004 |

- `.env`: `FACTORY_MODEL_SERVER=anthropic` or `openai`; `FACTORY_MODEL_BASE_URL` may be
  left out (the fixed URL is used) and, if given, must equal the fixed URL. Defaults:
  `anthropic` → builder `claude-opus-5-5`, light `claude-haiku-5-5`; `openai` → no default,
  both model ids required.
- `model-settings.json` and `PUT /settings/models` accept the two kinds with the same four
  fields; the base URL must be the fixed one.
- `ANTHROPIC_API_KEY` and `OPENAI_API_KEY` are read from the env file (added to the keys the
  file may hold) and are secret names (stripped from child processes, never in a
  workspace, never printed).

## 2. Keys never go to the wrong host (hard rule 9)

`config.key_for(base_url, env)` stays the only key picker, decided on the parsed host:
`api.anthropic.com` → `ANTHROPIC_API_KEY`, `api.openai.com` → `OPENAI_API_KEY`, OpenRouter →
`OPENROUTER_API_KEY`, anything else → `FACTORY_MODEL_API_KEY`. A missing key for the first
three is `SettingsError([name])`. A `custom` server can never point at the Anthropic or
OpenAI host (validation refuses it, so their keys cannot leak to a look-alike path), and
`anthropic`/`openai` can point nowhere else. The existing switch-off `off_rule9_key_host`
gains cases for both hosts; its target must still go red as a whole.

## 3. The Anthropic client

- `ChatAnthropic(model, api_key, base_url, max_retries=0, timeout=<deadline + 30 s>,
  max_tokens=16000)`; no `temperature`/`top_p`/`top_k` (removed on current models); no
  `thinking` setting (Opus 5.5 and Haiku 5.5 think adaptively by default and refuse
  `disabled`).
- **No forced tool choice** (Opus 5.5 and Sonnet 5.5 refuse `tool_choice` `any`/`tool` with a
  400). Structured replies (`models.structured`) use `with_structured_output(...,
  method="json_schema", include_raw=True)` on Anthropic (structured outputs through
  `output_config.format`); the OpenAI path keeps `function_calling`. The builder's tool
  loop already binds tools with automatic choice.
- **The tool loop keeps the whole reply.** Anthropic returns thinking blocks that must go
  back unchanged in the next request; the builder appends the `AIMessage` it got, never a
  rebuilt one. A test proves the second request carries the first reply's blocks.
- Images: the reviewer's image part is sent in the form `langchain-anthropic` converts
  (base64 data URL → Anthropic image block); the existing retry without the image on a
  4xx stays.
- A `stop_reason` of `refusal` is a failed call with reason `refused` (shown, cost booked).
- Errors map onto the existing classes: connection, timeout, 5xx, 429 →
  `ModelTransientError` (retried within the cap); 401/403 → key refused; 404 → unknown
  model.
- Network hardening equal to ADR-004 where the SDK allows it: no redirects followed, no
  proxy from the environment (passed through an explicit HTTP client if the SDK takes
  one; otherwise written down in As-built).

## 4. Cost (hard rule 7)

Neither server reports a dollar cost, so cost is the **price-table estimate** from the
reply's token usage (`cost_status: "estimate"`), through the existing `estimate_of`. The
table (`cost.PRICES`) gains the direct Anthropic ids, read 4 December from Anthropic's
model list (cached 3 November), USD per million tokens in / out:

| Model | In | Out |
| --- | --- | --- |
| `claude-fable-5-2` | 8.00 | 40.00 |
| `claude-opus-5-5` | 4.00 | 20.00 |
| `claude-sonnet-5-5` | 2.00 | 10.00 |
| `claude-haiku-5-5` | 0.10 | 0.50 (prompts over 100K tokens: 0.50 / 2.50) |

Haiku 5.5's long-prompt rate is applied when a call's input exceeds 100 000 tokens. An
OpenAI model, or an Anthropic id not in the table, books `unknown` and counts against the
cap at the worst-case estimate, as ADR-004 says for any unknown cost (question 41).
`call_cost_at` decides by host: Anthropic and OpenAI hosts → table estimate, never
`local`, never 0.

## 5. Desktop (Settings screen)

The server choice gains "Anthropic (your API key)" and "OpenAI (your API key)". For both,
the address field is hidden (fixed URL shown as text), the key line reads
"`ANTHROPIC_API_KEY` set in .env" / "missing in .env. Add it there, or choose another
server." (never the key), and the model fields are prefilled with the defaults above
(Anthropic) or empty (OpenAI). Test connection works as for the other servers. The banner
shows "Anthropic" or "OpenAI" as the server kind.

## 6. `.env.example`

Two commented blocks: `FACTORY_MODEL_SERVER=anthropic` with `ANTHROPIC_API_KEY=`, and
`FACTORY_MODEL_SERVER=openai` with `OPENAI_API_KEY=` and the two model ids.

## 7. Criteria (M2 addendum, `docs/milestones/M2.criteria.md`)

| # | Criterion | Test file |
| --- | --- | --- |
| L9 | Settings: both kinds from `.env` and from `model-settings.json`; fixed base URLs (another URL refused, a `custom` server on either host refused); defaults; `key_for` picks by host, missing key named; both keys read from the env file and stripped from children; `off_rule9_key_host` still red with the new cases. | `test_m2_l9_vendor_servers.py` |
| L10 | Anthropic client (offline, a fake transport or a patched SDK client): no sampling parameters, `max_retries=0`, the timeout; structured replies use `json_schema`, never forced tool choice; the tool loop sends the previous reply's blocks back unchanged; an image part reaches the request; refusal and the error classes map as in section 3. OpenAI client built like the custom one with the fixed URL. | `test_m2_l10_vendor_clients.py` |
| L11 | Cost: table estimates for the four Anthropic ids (Haiku's long-prompt rate above 100K input tokens), `unknown` for an OpenAI model, never `local` on either host. | `test_m2_l11_vendor_cost.py` |
| D15 | Desktop Settings: the two kinds, fixed URL shown, key line per kind, defaults, test connection; the banner names the kind. | `desktop/test/settings_screen_test.dart`, `desktop/test/banner_test.dart` |

No test makes a live call. A live check with Jan's key (one short call per kind) is his to
run, marked `live`.

## As built (M2, engine)

Installed: `langchain-anthropic` 1.8.0, `anthropic` 2.17.0 (read in the venv before coding).

- **The anthropic SDK sends through `httpx2`, not `httpx`** (anthropic >= 1). Its
  `http_client` must be an `httpx2.Client`. `models._http_clients` builds the pinned clients
  from either library (same API): `follow_redirects=False`, `trust_env=False`, the request
  hook that refuses any other origin before sending and sets each request's timeout to the
  call's deadline + 30 s. `httpx2` comes with `anthropic`; it is imported directly but not
  added to `pyproject.toml` (no new dependency). Test fakes for Anthropic are
  `httpx2.MockTransport`s; `live_provider(transport=...)` takes one of the matching library.
- **Timeout.** `ChatAnthropic(timeout=120)` as for `ChatOpenAI`; inside a metered call the
  pinned client's hook gives each request the deadline + 30 s (ADR-004 as built), since the
  model is built before the deadline is known. Same effect as section 3's
  `timeout=<deadline + 30 s>`.
- **Proxy.** `anthropic_proxy=None` is passed, so `ANTHROPIC_PROXY` is never read (with an
  `http_client`, langchain-anthropic would refuse a proxy anyway); the environment's
  `HTTPS_PROXY` is ignored by `trust_env=False`.
- **What the SDK still reads from the process environment** (not from the env file, which
  only yields the key): `ANTHROPIC_CUSTOM_HEADERS` (extra headers, sent only to
  api.anthropic.com since the client is pinned) and, ignored because `api_key` is always
  passed, `ANTHROPIC_AUTH_TOKEN` and the profile/federation variables. The SDK sends the key
  as `Authorization: Bearer`. No switch exists to turn the custom-headers read off.
- **Constructor names.** pyright reads the pydantic aliases, so the client is built with
  `model_name=`, `max_tokens_to_sample=16000`, `stop=None`. `model_id_of` reads `model`
  (ChatAnthropic has no `model_name` attribute); `base_url_of` reads `anthropic_api_url`.
- **Structured replies.** `invoke_structured` picks `method="json_schema"` when the model's
  base URL is the Anthropic host (request body `output_config.format`, no `tools`, no
  `tool_choice`); everything else keeps `function_calling`.
- **The tool loop.** `builder.py` is unchanged: `_for_history` is a `model_copy` of the reply,
  so the content blocks (thinking with its signature, text) go back unchanged. But
  langchain-anthropic rebuilds each `tool_use` block from `tool_calls`, so a `write_file`
  call goes back with its content shortened to `<N characters written>` (ADR-005's history
  shrink). Thinking signatures do not cover tool input as far as the SDK shows; Jan's live
  check should confirm the second builder request is accepted.
- **Images.** The reviewer's `image_url` part with a base64 data URL becomes an Anthropic
  `image` block (`source.type: base64`, media type from the URL). The retry without the
  image now also catches `anthropic.APIStatusError` (langchain-anthropic raises
  `AnthropicInvalidRequestError`, a subclass, for a 400).
- **Refusal.** A reply with `stop_reason` `refusal` (plain or structured) is booked once with
  `outcome "error"`, `error "refused"` and its usage estimate, then
  `errors.ModelRefusedError` (an `EngineError`: the stage retries within its cap) is raised.
- **Errors.** langchain-anthropic re-raises SDK errors as its own subclasses
  (`AnthropicAuthenticationError`, ...); `provider_error_name` reports the SDK class
  (`AuthenticationError`, `PermissionDeniedError`, `NotFoundError`, `APIConnectionError`).
  `anthropic.APIConnectionError` (timeout included), 429, 5xx and 529 are
  `ModelTransientError`.
- **Settings.** `config.SERVER_KINDS`, `FIXED_URLS`, `DEFAULT_MODELS`, `is_anthropic`,
  `is_openai` (exact host, case-folded). A custom or OpenRouter server on either host is
  refused (any port or path). `openai` without model ids names `FACTORY_MODEL_BUILDER` and
  `FACTORY_MODEL_LIGHT`. `/info` names `anthropic`/`openai` also when the settings are
  invalid. `model_calls.server` gains the two values (TEXT column, no migration).
- **Cost.** `cost.LONG_PROMPT_PRICES` holds Haiku 5.5's rate (whole call at 0.50 / 2.50 when
  input > 100 000 tokens). On either host a reported figure is ignored and a `scripted-`
  id is not free.
- **Switch-off.** `off_rule9_key_host` turns all 13 tests of `test_rule9_key_host.py` red.

**Planner's follow-up (4 December, after the merge):** the builder no longer shortens a
reply that carries thinking blocks; it goes back to the server unchanged, so Anthropic's
check on edited turns cannot refuse it. The price: a written file's content is sent again
on each later step of that build. Test in `test_m2_b1_builder_loop.py`. The live check with
your key is still the proof.
