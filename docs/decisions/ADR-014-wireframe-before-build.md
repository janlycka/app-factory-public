# ADR-014: A wireframe before the build (ledger L4)

- **Status:** accepted, 5 December evening, after a fresh read-only review (twelve
  findings, all folded in; see "Review" at the end). Criteria:
  `docs/milestones/M8.criteria.md`.
- **Ledger:** L4. At the first approval the person sees the spec **and** two or three
  rough layouts, picks one, may adjust it with a short instruction, and approves both.
  The builder gets the chosen wireframe; the delivered screen is checked against it.
- **Extends:** ADR-002 (graph, stages, caps), ADR-005 (builder, checks), ADR-006 (what
  plan reads), ADR-009 (criteria, checks, done check), ADR-013 (apps, follow-ups).
  Everything there holds unless changed here.
- **Assumptions for Jan:** questions 69–73.

## 0. What exists today

- `shape` makes one structured call; `approve_spec` (`nodes.py:806`) is a plain approval
  node (not a stage: no caps check, no sink), interrupting with `spec_payload` (which
  spreads `spec`) and taking a `SpecAnswer`. Answers are checked against the payload in
  `Runner._prepare_answer` (`runner.py:724`) before `answer_background`.
- `plan` reads only what was approved and re-validates it (`accepted_criteria`,
  `nodes.py:351`).
- The builder's message holds escaped data blocks (`builder.py:551`); `BuildRequest` and
  `CheckRequest` live in `plugs.py` (lines 47, 82). The check subprocess reads its stdin
  as a bare criteria list (`webcheck.py:425`). `passed` is `all(items)`
  (`webcheck.py:412`, `checks_web.py:206`); `review` starts a fix round when it is false
  (`nodes.py:653`); `build` hands every failing item to the builder (`nodes.py:509`); the
  done check uses the probe (`builder.py:610`).
- Evaluation A hashes `prompts.SHAPE` and shape's messages; **evaluation C hashes the
  whole `prompts.py` file** (`eval_c.py:493`) and runs the engine arm through the graph.

## 1. The wireframe is data, drawn by code

New module `wireframe.py` (pydantic, pure):

- `Box`: `id` (`b01`…), `role` (`heading`, `text`, `input`, `button`, `list`, `table`,
  `card`, `image`, `nav`, `footer`), `label` (≤ 60 characters; `outside.names_one`
  false), `col` 1–12, `span` 1–12 with `col + span ≤ 13`, `row` 1–40, `rows` 1–10.
- `Layout`: `name` (≤ 20 characters), `why` (≤ 200), `boxes` (1–30, ids unique, no two
  boxes overlapping), `origin_rank` (1–3: the rank of the layout it was first offered
  as; set by code, never by the model), `adjusted: bool` (set by code).
- `validate(raw) -> (layouts, dropped)`: keeps valid layouts (at most 3), drops the rest
  with a reason, sets box ids in reading order (row, then col) and `origin_rank` in the
  order returned. Never raises on model output.
- `svg(layout) -> str`: deterministic (600 px wide, 24 px per row, grey boxes, labels
  XML-escaped, no script, link, font or outside load). Same layout, same bytes.
- `describe(layout) -> str`: one line per box in reading order; the builder puts it
  through `builder._block` (escaped) like every other block.
- The two prompts live **in `wireframe.py`** (`LAYOUTS`, `LAYOUT_ADJUST`), not in
  `prompts.py`, so evaluation C's prompt hash does not move.

## 2. The `layouts` stage

- A new **stage node `layouts`** (in `STAGE_IDS`: it gets retries, cap checks at entry,
  an `Attempt` and a sink, like every stage). Graph: `shape → layouts → approve_spec`,
  and `approve_spec → layouts` labelled "adjust". `graph.py` and the README's mermaid
  block change together (`test_m1_c10_readme_graph.py`).
- **First visit:** one light call (role `layouts`, prompt `wireframe.LAYOUTS`, human
  message with the spec's title and text in a `<spec>` data block). Reply `LayoutsReply
  {layouts: [raw]}`, validated. The result goes to state key `layouts` (not inside
  `spec`); `adjusts` starts at 0.
- **Adjust visit** (state key `adjust_request {layout, instruction}` set by
  `approve_spec`): one light call (prompt `wireframe.LAYOUT_ADJUST`, blocks `<layout>`
  (`describe`) and `<instruction>` via `prompts.block`), validating one layout. It is put
  first in `layouts` with `adjusted: true` and the `origin_rank` of the layout it came
  from; `adjusts` goes up by 1; `adjust_request` is cleared.
- **Failure:** an `EngineError` from the call, or no layout surviving validation, leaves
  `layouts` as it was (empty on the first visit), records `layouts_failed {reason}`, and
  goes on to `approve_spec`. `CapReachedError` and `MeterError` propagate as in every
  stage (the run stops with its reason).
- **Skipped** (no call, empty `layouts`) for follow-up runs (ADR-013) and when the
  setting `FACTORY_LAYOUTS=off` (default `on`). Evaluation C's harness sets it off, so
  its engine arm makes the same calls as before. That setting also answers question 73.
  Skipped means no call and no stage row (question 75): `run_stage` passes the node
  straight to `approve_spec` without a row or event, so the run's steps are those before
  M8 and the graph is unchanged.
- `shape` keeps its one call; `prompts.SHAPE` and shape's messages are byte for byte as
  today (evaluation A).
- **Caps:** each adjust adds two stage rows (`layouts`, `approve_spec`) against
  `max_steps` (40) and one light call against cost: intended. `worst_case_calls` in
  `test_m1_c12` gains one `layouts` call per attempt. Adjusts add at most
  `wireframe.ADJUSTS_MAX` (3) light calls per run on top (210 without kills, 803 with;
  review fix 2, 5 December).
- Scripted scenarios get a default `layouts` reply (`scenarios._happy_replies`); tests
  that list exact model-call roles (`test_m2_l5_local_run.py`) gain `layouts`. The
  builder lists every existing test it changes.

## 3. The approval

- `spec_payload` gains `layouts: [{name, why, boxes, svg, adjusted, origin_rank}]` and
  `adjusts_left` (3 − `adjusts`).
- `SpecAnswer.decision` gains `"adjust"`; new fields `layout: str | None`, `adjust: str |
  None` (≤ 300 characters). A validator: `adjust` requires `layout` and a non-blank
  `adjust`; `approve` may carry `layout` (optional); `reject` carries neither.
- **`_prepare_answer` checks** the layout name against the payload, and refuses an adjust
  when `adjusts_left` is 0 (`AdjustLimitError` → 409 "adjust limit reached").
- **Adjust:** `approve_spec` sets neither `spec_approval` nor `edited_text`; it records
  the answer (a `decision = "adjust"` row; each adjust has its own interrupt id, so the
  approvals table's unique key holds) and returns `Command(goto="layouts", update=
  {"adjust_request": …})`.
- **Approve:** the chosen layout (re-parsed with `wireframe.Layout`) goes to
  `spec_approval.wireframe`; approve without `layout` means no wireframe.
  `artifacts/<run_id>/wireframe.svg` is written. Event `layout_picked {name,
  origin_rank, adjusted, adjusts}` with `dedupe_key "<run_id>:layout_picked:<iid>"`.
- **Unattended runs** (`runner.auto_approve`, used by the CLI's `--auto-approve`) pick
  the first offered layout (`layouts[0]`, origin_rank 1) when there is one, so they build
  against a wireframe too; evaluation C runs with layouts off, is offered none and sends
  none (review fix 4, 5 December).
- `plan` copies `spec_approval.wireframe` to `plan.wireframe`, re-validated; `build` and
  `checks` read only `plan.wireframe`.

## 4. The builder and the check

- `plugs.BuildRequest` and `plugs.CheckRequest` gain `wireframe: Layout | None`;
  `nodes.build` and `nodes.checks` pass `plan.wireframe`. `first_message` adds a
  `<wireframe>` block after the spec only when there is one; without one the message is
  byte for byte as today.
- **The check subprocess's stdin** becomes `{"criteria": [...], "wireframe": {...} |
  null}`.
- **`wireframe-order` is information, not a gate:** it is in a new constant
  `INFO_CHECKS`, not in `CHECK_NAMES` or `TOOL_CHECK_NAMES`; the probe and single-check
  runs (`only=`) never run it; it is left out of `passed` and of the failing items the
  builder sees. Its result is `info: [{name, passed, detail}]` beside `items`.
- **How it decides** (run once per full check, at the check's fixed viewport, over the
  whole page):
  - Only boxes with roles `heading`, `button`, `input`, `nav`, `text` and a label of at
    least 3 characters take part; each label once (the first box with it).
  - A label is found at the **innermost visible** element (Playwright `is_visible`) whose
    text contains it, case-insensitive, first in DOM order; an `input`, `textarea` or
    `select` also matches on its placeholder, value, `aria-label` or its `<label>`.
  - Found positions are ordered by top (within 8 px counts as the same row), then left;
    the wireframe's order is its reading order.
  - **Passes** when at least 80 % of the labels are found and the found ones keep the
    wireframe's order; with no label taking part it passes with detail "no labels".
    Otherwise the detail names the missing labels and the first pair out of order, cut
    to `INFO_DETAIL_MAX` (200 characters, in `check_names.py` beside `INFO_CHECKS`; W1
    correction: the fixed checks' `FIXED_DETAIL_MAX` of 20 cut the detail too short to
    name a label).

## 5. What is saved

`spec_approval.wireframe` and `plan.wireframe` in the run's state; `wireframe.svg` in the
run's artifacts. The library (M5b, L5) will pick it up with its idea; until then it is
only in the run. It is never a rule.

## 6. Desktop

- The spec approval draws the layouts side by side from `boxes` with a `CustomPainter`
  (no new package), marks an adjusted one, lets a tap pick one; **Adjust** opens a
  one-line field (shown while `adjusts_left > 0`); Approve sends the picked name.
- The graph view draws the new `layouts` node (a test).
- The result approval keeps "Checks: all passed" for the gating checks and shows
  `wireframe-order` on its own line under it, marked "for information" (✓ or the
  detail). The app page is not changed in this version.

## 7. Evaluations

Recorded from events, shown later by evaluation code (not built here): how often the
pick had `origin_rank` 1; adjusts per run; share of delivered builds where
`wireframe-order` passed. With and without the wireframe step: `FACTORY_LAYOUTS`.

## 8. What is not built

Dragging boxes; more than one screen; wireframes for follow-ups; the library entry; a
gating `wireframe-order`; image comparison; the check on the app page.

## 9. Work split (files apart)

1. **W1 engine** (after M7's review fixes are merged, which touch `runner.py` and
   `nodes.py`): `wireframe.py` (incl. both prompts), `state.py` (`LayoutsReply`,
   `SpecAnswer`, state keys), `nodes.py` (the `layouts` stage, `spec_payload`,
   `approve_spec`, `plan`, `build`, `checks`), `graph.py`, `README.md` (mermaid),
   `runner.py` (`_prepare_answer`), `api.py`, `errors.py`, `config.py`
   (`FACTORY_LAYOUTS`), `plugs.py` (both requests), `builder.py` (`<wireframe>`),
   `scenarios.py`, `eval_c.py` (layouts off), changed existing tests, tests W1–W4.
2. **W2 check** (in parallel, against section 4's stdin format): `webcheck.py`,
   `checks_web.py` (stdin, `info`, `INFO_CHECKS`), `check_names.py`, test W5.
3. **W3 desktop** (in parallel, against sections 3 and 6): `models.dart`,
   `approve_spec.dart`, `approve_result.dart`, new `wireframe_painter.dart`, the graph
   view test, test W6.

## Review (5 December, fresh read-only reviewer)

Twelve findings, all folded in: a `layouts` stage node instead of calls inside
`approve_spec` (caps, booking, resume) (1); prompts outside `prompts.py` and
`FACTORY_LAYOUTS` so evaluation C does not move (2); scripted replies and changed tests
named, which errors count as failure (3); `wireframe-order` kept out of `passed`, the
probe, `only=` and the builder's failing items (4); the matching rule defined (innermost
visible element, inputs, repeats, roles, no labels, order) (5); `plugs.py` owns the
request types, stdin format fixed, W1 owns `nodes.checks` (6); the wireframe kept in
`spec_approval` and `plan`, layouts in their own state key (7); adjust answer rules,
limit in `_prepare_answer`, approval rows per interrupt id (8); `origin_rank` and a
deduped `layout_picked` (9); caps stated, `worst_case_calls` (10); desktop result line,
app page dropped, graph view test (11); escaping of `describe`, the instruction and the
check's detail (12).
