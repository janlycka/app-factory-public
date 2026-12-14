# ADR-015: The library of past builds, precedents, and evaluation D (M5b, ledger L5)

- **Status:** accepted, 6 December, after a fresh read-only review (twelve findings, all
  folded in; see "Review" at the end). Criteria: `docs/milestones/M9.criteria.md`.
- **Brief:** section 3 (Plan "retrieves precedents from the library of past builds:
  similar earlier specs, the corrections made to them with their reasons, and pointers to
  code worth following"; "every delivered run adds its spec, its corrections and its
  final state"; hybrid keyword and embedding search with rank fusion, ported from
  Crypto-Shuttle; retrieved text is data; a demo library ships, Jan's own stays home),
  section 7.2 (precedents at the result approval), section 9 D, section 11 (SQLite FTS5),
  M5b. **Ledger:** L4 (the approved wireframe goes into the library), L5 (the result
  approval and the app's page list the precedents the build leaned on).
- **Jan's decisions (6 December):** embeddings from his own model server's OpenAI-style
  `/embeddings` route (it forwards to OpenRouter, so library text leaves the machine for
  embedding only; the model id is a setting); keyword search on SQLite FTS5, not bm25s;
  RAGAs in its own environment now.
- **Assumptions for Jan:** questions 77–84.

## 0. What exists today

- No library and no embeddings call. `models.py` builds chat models only and books every
  call through `_book` (an `AIMessage`), with `cost.call_cost_at` deciding by URL: a local
  custom server books $0 ("local"), a remote custom server "unknown", OpenRouter its
  reported cost (`cost.py:166`). An unknown cost counts $0.50 against the cap
  (`caps.py:12`; default cap $2.00). `openai` is a transitive dependency (via
  `langchain-openai`) that `models.py` already imports; this ADR uses it the same way and
  adds no direct dependency.
- `plan` makes no model call; `"standards": []` is a placeholder (`nodes.py:569`).
- `Runner._after` (`runner.py:409`) runs outside the graph after END, with no stage
  attempt; `LiveModels` refuses a call with no run's server.
- The app view is built from the record (`runner.app`, `record.app_runs`), not from
  checkpoints. `app_id` lives in the record, not in run state.
- `learn` only proposes a rule; approval comes later (`decide_rule`).

## 1. An entry

One entry per **delivered** run (new and follow-up), `library.Entry`: `id` (the run id,
or `demo-NNN`), `app_id`, `kind`, `source` (`own` | `demo`), `title`, `request` (the idea
or the follow-up's request), `spec` (the approved spec text, ≤ 4 000 characters), `said`,
`implied`, `criteria` (their `says` lines), `corrections` (`[{correction, reason}]` from
a "correct" result approval), `rule_id` (learn's proposed rule id, if any; never its
text), `wireframe` (the approved layout's `describe` text, or none), `files` (from `git
ls-tree -r --name-only <commit>` in the workspace with `GIT_SAFE`, control characters
stripped, ≤ 50), `commit`, `delivered_at`.

## 2. Store and search (`library.py`)

- **Its own SQLite file**, `<data>/library.sqlite`: `entries` (fields as JSON, plus
  `id`, `source`, `app_id`), an FTS5 table over `title, request, spec, said, implied,
  criteria, corrections` with `tokenize='porter unicode61'`, `vectors (entry_id, model,
  dims, vector BLOB)` as little-endian float32 (`array('f')`, byteswapped on big-endian),
  and `used (run_id, entry_id, rank, keyword_rank, embedding_rank)` for the precedents
  each run's plan used.
- **Keyword ranking:** the query's words (regex `\w+`, lower-cased, deduplicated, at most
  64) are each quoted and joined with ` OR ` (side by side they would be an AND); ordered
  by `bm25(...)` ascending, ties by id; top 20. No FTS5 syntax ever comes from text.
- **Embedding ranking:** cosine in pure Python over vectors whose `model` equals the
  current setting (others count as missing); top 20. No new package.
- **Fusion,** ported from Crypto-Shuttle `src/crypto_shuttle/retrieval.py` (`rrf_fuse`,
  `hybrid_search`; a comment names the source): reciprocal rank fusion with k = 60, ties
  by id. `exclude_app` is applied **before** the top 20 on both sides. Deliberate
  differences from the source, named in the code: porter stemming via FTS5 instead of
  bm25s with stopwords; whole entries, no chunking.
- `search(query, k=3, mode="hybrid"|"keyword"|"embedding", exclude_app=None)`. An entry
  without a vector takes part in the keyword ranking only.

## 2a. A floor under precedents (6 December, question 88)

Added after live evaluation D (set 20261206-1118, `openai/text-embedding-3-small` on Jan's
server): every expected entry scored a cosine of 0.468 or more against the idea, the three
nothing-fits ideas 0.33 to 0.46 (higher in the 200-entry library). `search(...,
min_score=...)` drops an entry below the floor from **both** rankings before the top 20, so
a shared word no longer brings in an entry whose meaning is far away. An entry with no
vector for the model stays (it cannot be judged). The floor is per model,
`library.MIN_SCORES` (0.45 for `openai/text-embedding-3-small`, none for others, the
scripted one included): a cosine means nothing across models. Plan and evaluation D pass
it; keyword-only search has none. Measured on short ideas; plan queries with the spec, so
the value is a first setting, to revisit with real runs. Criteria:
`docs/milestones/M9b.criteria.md`.

## 3. Embeddings (hard rules 4, 7, 9)

- `models.embed(texts, *, role, sink, seconds=EMBED_SECONDS)` is the one entry point:
  `openai.OpenAI(base_url=<the run's server>, api_key=key_for(...),
  http_client=<the pinned client>, max_retries=0).embeddings.create(...)`, deadline 20 s,
  booked through a `_book` variant that takes the usage and the reply's cost and applies
  `call_cost_at`'s URL rules (your local server: $0, local; OpenRouter: its cost; a
  remote custom server: unknown at $0.50); `MeterError` when booking fails. Not
  `OpenAIEmbeddings` (no cost; its tokenizer fetches from another host).
- Model id `FACTORY_EMBEDDING_MODEL`, default `openai/text-embedding-3-small`; on the
  `openai` kind the `openai/` prefix is dropped; on `anthropic` there is no embeddings
  route: no call, keyword only, reason `no-embeddings`.
- **Keyword-only fallback** only for a deadline, transport, HTTP-status or host-pinning
  error, or `no-embeddings`: recorded as `precedents_keyword_only {reason}`.
  `CapReachedError` and `MeterError` propagate and stop the run (rule 4).

## 4. Adding entries

- After delivery, `_after` **writes the entry first, with no model call** (idempotent by
  id), then embeds it: sink `record.sink(run_id, "library", 0, 0)`, the provider for the
  run's stored server, the run's budget. The call is skipped when `(entry_id, model)`
  already has a vector, so a repeated `_after` never pays twice (rule 5). A run over its
  cap keeps a keyword-only entry.
- **Start sweep** (engine start, at most 20 per start): adds delivered runs missing from
  the library (a crash between the deliver checkpoint and `_after`), and embeds entries
  without a vector for the current model.
- Demo entries ship as package data (`library_demo/*.json`), seeded once like the demo
  rulebook. Nothing is added for a run that did not deliver. Hard rule 10: the library
  file lives in the data folder, never in the repository.
- **`FACTORY_PRECEDENTS=off` disables search and adding** (no embed call at all). It is
  off in `eval_c.data_settings` (also used by evaluations A and B), in
  `eval_recovery._child_env`, and in the test settings by default, so frozen evaluations
  and existing tests make no new calls.

## 5. Precedents in a run

- **Plan** embeds the spec (title and text) and searches with `k = 3`, excluding entries
  of the same app (`exclude_app` from the record). It stores `plan.precedents: [{id,
  title, source, rank, keyword_rank, embedding_rank}]` (no text) and writes the `used`
  rows. Off with the setting or when the library is empty.
- **Build:** `first_message` adds a `<precedents>` block after the spec (and wireframe):
  per precedent, read from the library by id, its title, spec excerpt (600 characters),
  corrections with reasons, the principle of its rule **only if that rule is usable now**
  (`rulebook.is_usable`, rule 8), wireframe text and file names. A missing entry is
  skipped and noted. Escaped like every block (rule 6). Without precedents the message
  is byte for byte as today.
- **Result approval:** `result_payload` gains `precedents: [{id, title, source}]`.
- **App view:** each run in `GET /apps/{id}` gains `precedents: [{id, title, source}]`
  from the `used` table (L5). No time saving is claimed.

## 6. Evaluation D (`eval_d.py`, `factory eval d …`)

- **Cases** `evals/d/cases.json` (`{id, idea, expected: [entry ids], note}`) and
  `evals/d/distractors.json`, over the demo library; drafted by an agent that has not seen
  the retrieval code or the plan stage. The **lock hashes cases, distractors and
  `library_demo/*.json`**.
- D builds **its own library** per set in `<data>/evals/d/<set>/library.sqlite` from the
  demo entries (and distractors), never from `<data>/library.sqlite` (Jan's own entries
  are private and change).
- **Numbers, scored by code:** hit rate at 3 and MRR for keyword, embedding and hybrid;
  a scale run at about 10, 50 and 200 entries. Offline the scripted embedder is
  bag-of-words, so the offline "embedding" number says so in the write-up; live numbers
  use Jan's server.
- **Scripted embedder:** `hashlib.blake2b` per lower-cased word into 64 dimensions,
  summed, L2-normalised (never Python's salted `hash()`).
- **RAGAs** in `evals/ragas/` (own `pyproject.toml` and lock, `ragas==0.4.3`): the
  ported adapter (`LangChainRagasLLM`, a `Judge` with only ContextPrecision and
  ContextRecall), reading D's contexts file under `<data>/evals/d/<set>/`. Judge
  `anthropic/claude-haiku-5.5` on OpenRouter **with no temperature** (Claude 5.x takes
  none). Its calls do not go through the engine's `models.py`: an exception to rule 7,
  bounded by its own call-count and dollar stop (question 82). Its tests run with
  `just ragas-check`, which `just check` also calls. A live run waits for Jan's OK on
  the spend.

## 7. What is not built

Starting the layouts stage from a precedent's wireframe (ledger L4 "a similar idea later
starts from it"; question 83); evaluation C's "precedents off and on" arm (question 84);
editing or deleting entries; Jan's real-repository D cases (question 80); precedents for
shape.

## 8. Work split

1. **L-core engine:** `library.py`, `models.py` (`embed`, its `_book` variant),
   `config.py` (two settings), `types.py`, `runner.py` (`_after`, start sweep, embedder
   wiring in `Ctx`/`Engine`), `nodes.py` (plan, build's block, `result_payload`),
   `builder.py`, `plugs.py`, `api.py` and the app view, `scripted.py` (scripted
   embedder), `eval_c.py`, `eval_recovery.py`, test settings, tests L1–L4.
2. **Demo content** (in parallel; an agent that does not read the retrieval code):
   `engine/src/app_factory/library_demo/*.json`; then a second agent, seeing the entries
   only, writes `evals/d/cases.json` and `evals/d/distractors.json`.
3. **Desktop** (in parallel, against section 5's JSON): result approval "Built on", app
   page precedents per run.
4. **Evaluation D** (after 1 and 2): `eval_d.py`, `eval_d_metrics.py`, CLI, test L6.
5. **RAGAs environment** (after 4): `evals/ragas/`, `justfile` (`ragas-check`), test L7.

## Review (6 December, fresh read-only reviewer)

Twelve findings, all folded in: FTS5 words joined with OR, porter unicode61, bm25 order
(1); embed booking through `call_cost_at`'s URL rules, unknown at $0.50 (2); caps and
meter errors propagate, only call failures fall back (3); add without a call first, embed
with the run's sink and server, skip when a vector exists, a start sweep for missed
entries (4); the setting turns off adding too, off for A, B, C, recovery and tests (5);
store `rule_id`, show a principle only if usable at build (6); server kinds, model
prefix, the pinned client, `openai` stays transitive (7); named differences from the
source, `exclude_app` before the top 20, vectors per model (8); a blake2b scripted
embedder (9); D's lock covers the demo entries and D builds its own library (10); RAGAs
without temperature, a rule-7 exception with its own stops, gated by `just ragas-check`
(11); `used` table, app-view JSON, missing files in the split, `git ls-tree` file names,
deferred items given questions (12).
