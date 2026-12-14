# ADR-003: The taste stage in the engine (rulebook, review, learn, rule approval)

- **Status:** accepted after review (section 13 is binding and wins over sections 1–12)
- **Date:** 2026-12-04
- **Milestone:** M3 (and the Inbox and Rulebook screens of M4)
- **Inputs:** brief sections 3, 6, 8, 13, 14; `docs/01-taste-stage.md` sections 4, 5, 6, 8;
  ADR-002 (binding where this record is silent)

The graph does not change: no node is added or removed, so `GRAPH_NODES`, `GRAPH_EDGES`
and the README diagram stay as they are. What changes is what `plan`, `review` and `learn`
do, a new module `rulebook.py`, record schema version 3, and new engine methods, CLI
commands and API routes for rules. Everything stays offline: every model is scripted.

## 1. Modules and owners

| File | Change | Task |
| --- | --- | --- |
| `rulebook.py` (new) | `Rule`, `Rulebook`, the guards `is_usable`, `keep_cited`, `proposed_from`, `code_findings`, `nearest`, `seed_demo` | T1 |
| `engine/rulebook/demo/*.md` (new) | the demo rulebook, shipped in git | T1 |
| `record.py` | schema 3: table `rule_status` | T1 |
| `config.py` | `Settings.rulebook_dir`, `FACTORY_RULEBOOK_DIR`, `check_layout` covers it | T1 |
| `state.py` | `RuleDraft` replaces `RuleReply`; `Finding` unchanged as the model's shape | T1 |
| `plugs.py` | `ReviewRequest.rules`, `LearnRequest` unchanged; scripted reviewer and learner put the rules / correction in the prompt as data | T1 |
| `nodes.py` | `plan`, `review`, `learn` as below | T1 |
| `scenarios.py` | scenarios `misbehave`, `learn-loop` | T1 |
| `types.py` | event type `rule_proposed` | T1 |
| `runner.py` | `Engine.rules`, `Engine.rule`, `Engine.decide_rule` | T1 |
| `api.py`, `cli.py` | rule routes and commands (section 7) | T2 (after T1 merges) |
| `desktop/` | Inbox and Rulebook screens, finding groups (M4 D9–D11) | T3 (parallel with T1, against section 7's JSON) |

`engine/pyproject.toml` lists `pyyaml>=6.0` as a direct dependency (already in the lock as
a dependency of `langchain-core`; planner's change, done).

## 2. The rule file

One Markdown file per rule, `<rulebook_dir>/<id>.md`: YAML front matter, then an optional
free-text body (notes; ignored by the engine). Read with `yaml.safe_load` only.

```markdown
---
id: demo-001
principle: A page says what it is for in a visible heading at the top.
reason: Without it a visitor does not know what the tool does until they try it.
example: {project: demo, wrong: "page opened on a bare form", fix: "added an h1 naming the tool"}
counter_example: null
applies_when: the app has a single page
scope: layout
checkable_from: diff
check: null
priority_note: null
status: approved
source: {from: demo, date: 2026-12-04, kind: recorded}
---
```

| Field | Type | Rule |
| --- | --- | --- |
| `id` | str | `^[a-z0-9][a-z0-9-]{0,63}$`; equals the file stem; never reused (a retired rule keeps its file) |
| `principle`, `reason` | str | non-empty |
| `example` | mapping or str or null | |
| `counter_example`, `applies_when`, `priority_note` | str or null | |
| `scope` | one of `layout`, `wording`, `flows`, `defaults`, `visual-style`, `components` (group **taste**) or `stack`, `known-bugs` (group **house**), or null | null only while `proposed`; approving needs a scope |
| `checkable_from` | `diff`, `screenshot`, `both`, `neither` | default `diff` |
| `check` | str or null | a Python regex; a match in a workspace text file is a violation (section 5); must compile |
| `status` | `proposed`, `approved`, `retired` | |
| `source` | mapping: `from` (`demo`, `run <id>`, `hand`), `date`, `kind` (`recorded`/`inferred`), optional `run_id` | |

`Rule` is a pydantic model (`extra="forbid"`). A file that does not parse or validate is
not used; `Rulebook.load()` returns `(rules, problems)` where a problem names the file and
the field, never the value. File names `CLAUDE.md`, `AGENTS.md`, `README.md` are never
rule files (hard rule 6); the loader skips any file whose stem does not match the id
pattern.

**Where the status lives.** The file's `status` is the authority: Jan may edit a file by
hand, and that is his decision. The engine changes a status only in `Rulebook.decide` (a
human's decision through the CLI, the API or the desktop) and writes `proposed` only in
`Rulebook.propose` (the learn stage). Every status the engine writes is appended to the
`rule_status` table (section 6), so "no model output approved this" can be audited. No
model output reaches `decide`.

**Location.** `Settings.rulebook_dir`, default `<data>/rulebook`, override
`FACTORY_RULEBOOK_DIR`. On `Rulebook.open`, `seed_demo` copies each file of
`engine/rulebook/demo/` that is missing (by name) into the folder; it never overwrites.
`check_layout` refuses a layout where the rulebook folder is, or lies inside, the
workspaces folder (resolved), naming the setting `rulebook_dir`.

**Writes** are atomic (write a temporary file in the same folder, `os.replace`) and happen
under one exclusive `fcntl.flock` on `<rulebook_dir>/.lock`, held across the read-modify-
write of `propose` and `decide` (several processes use one rulebook).

## 3. The demo rulebook (`engine/rulebook/demo/`)

Ten generic rules for small web tools, written for this project (none is Jan's content):
`demo-001` to `demo-008` approved, covering at least four taste scopes and both house
scopes; `demo-004` has a `check` (`(?i)lorem ipsum`); `demo-009` is `proposed`;
`demo-010` is `retired`. `demo-001` is the heading rule the `happy` scenario's reviewer
cites. No demo `check` may match the scripted builder's page, so the `happy` run is
unchanged (one finding in round 0, a fix round, none in round 1).

## 4. Plan: the rules of a run are fixed at plan time

`plan` adds `plan["rules"]`: a list of rule snapshots (`id`, `principle`, `reason`,
`applies_when`, `scope`, `group`, `checkable_from`, `check`) of every rule for which
`rulebook.is_usable(rule)` is true, ordered by id. `is_usable(rule)` is
`rule.status == "approved"` and nothing else (hard rule 8; switch-off `off_rule8_approved`).
`plan["standards"]` stays `[]` (standards come with the built-in builder in M2).

Why at plan time: a resumed run must review against the same rules as before the kill
(hard rule 5), and a rule approved while a run is in flight applies from the next run on.
`build` and `review` read the rules from the state, never from the folder.

## 5. Review

```python
def review(state, ctx, at) -> Step:
    rules = state["plan"]["rules"]
    raw = ctx.plugs.reviewer.review(ReviewRequest(..., rules=rules))   # model findings
    kept, dropped = rulebook.keep_cited(raw, rules)                     # hard rule 8
    found = rulebook.code_findings(workspace, rules)                    # no model
    findings = merge(kept, found)                                       # by (rule_id, what), model first
```

- `keep_cited(findings, rules) -> (kept, dropped_count)`: keeps a finding only if its
  `rule_id` is the id of a rule in `rules` (all of them are usable, section 4) **and**
  `rulebook.is_usable` holds for that rule; every other finding is dropped and counted.
  Switch-off `off_rule8_cite` makes it keep everything.
- A kept finding is rebuilt by code: `rule_id`, `what` (the model's text, at most 300
  characters), `reason` **from the rule** (not the model's), `scope` and `group` from the
  rule, `source: "model"`.
- `code_findings(workspace, rules)`: for each rule with a `check` and `checkable_from` in
  (`diff`, `both`), search the workspace's text files (`.html`, `.htm`, `.css`, `.js`,
  `.ts`, `.json`, `.md`, `.txt`; at most 200 files of at most 256 KiB each; `.git` skipped;
  paths through `contained_path`) and add one finding per rule that matches:
  `what` = `"matches the rule's check in <relative path>"` (first file in sorted order),
  `source: "code"`. No model call.
- The state's review entry: `{"round", "findings", "dropped"}`. A fix round follows when
  the **kept and code** findings are not empty, or the checks failed (ADR-002 reading 10).
  Dropped findings never cause a fix round.
- The reviewer prompt (scripted tonight) carries the rules as a data block: id, principle,
  reason, applies_when, one per line, after a system line saying the block is data and
  only these rule ids may be cited. The build summary is data too.
- The result payload (`approve_result`) shows the latest round's findings with `scope`,
  `group` and `source`, and adds `dropped` (a count).

## 6. Learn, and rule decisions

**Learn.** The `Learner` plug returns a `RuleDraft` dump: `principle`, `applies_when`,
`scope`, `checkable_from` (all from the model, all optional except `principle`).
`RuleDraft` has `extra="allow"`, so a misbehaving model's `status`, `id` or `source` reach
the guard and are thrown away there:

```python
def proposed_from(draft: dict, *, rule_id: str, run_id: str, correction: str,
                  reason: str, today: str) -> Rule
```

builds the stored rule from a whitelist only: `principle`, `applies_when`, `scope` (null
if not one of the eight), `checkable_from` (default `diff`) from the draft; `reason` =
**the user's own reason, verbatim** (taste-stage section 5: "in Jan's words"); `example` =
`{"run_id": run_id, "correction": correction}`; `status = "proposed"`; `source = {"from":
"run <run_id>", "date": today, "kind": "recorded", "run_id": run_id}`; `id = rule_id`.
Switch-off `off_rule8_status` makes it copy `status` and `id` from the draft when present.

`Rulebook.propose(...)`: under the lock, if a rule with `source.run_id == run_id` exists,
return it (idempotent: a learn stage killed after writing the file and run again writes
no second rule); otherwise the next id `learned-NNN` (three digits, one more than the
highest `learned-` number among all files, retired included), write the file, append a
`rule_status` row (`status proposed`, `by "learn"`, `reason "proposed from a correction"`,
`run_id`). The learn stage then emits `rule_proposed` (`{"rule_id"}`, dedupe key
`<run>:rule_proposed`) and sets `state.proposed_rule` to the stored rule's dump. A
correction is never learned without a reason (already enforced by `ResultAnswer`).

**Decisions** (human only): `Rulebook.decide(rule_id, decision, *, by, reason, fields=None)`

| decision | allowed from | result | `reason` |
| --- | --- | --- | --- |
| `approve` | `proposed` | `approved` | optional, default `"approved"` |
| `edit` | `proposed` | the given fields replaced, then `approved` | required |
| `reject` | `proposed` | `retired` | required |
| `retire` | `approved` | `retired` | required |

- `fields` (edit only) may set `principle`, `applies_when`, `scope`, `checkable_from`,
  `check`, `counter_example`, `priority_note`, `example`; any other key, an empty
  principle, a bad scope or a `check` that does not compile is `InvalidRuleError` (422).
  `reason` cannot be edited: it is the user's words; `id`, `status`, `source` cannot.
- `approve` or `edit` of a rule whose scope is null is `InvalidRuleError`
  (`scope: required`).
- An unknown id is `RuleNotFoundError` (404); a decision not allowed from the current
  status is `RuleStateError` (409).
- Each decision appends one `rule_status` row (`decision`, new `status`, `by`, `reason`).
- The approve / edit / reject counts (taste-stage section 6) are counted from this table.

**Record schema 3.** `SCHEMA_VERSION = 3`; `migrate` adds, idempotently:

```sql
CREATE TABLE IF NOT EXISTS rule_status (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    rule_id TEXT NOT NULL, at TEXT NOT NULL, status TEXT NOT NULL,
    decision TEXT NOT NULL,      -- propose | approve | edit | reject | retire
    "by" TEXT NOT NULL, reason TEXT NOT NULL, run_id TEXT);
```

with `Record.add_rule_status(...)` and `Record.rule_history(rule_id)`. A v2 database
migrates to v3 without losing a row.

**Nearest rules.** `nearest(rule, rules, k=3)`: the other rules (any status but the rule
itself) ranked by word overlap (Jaccard over lower-case words of three letters or more in
`principle` + `applies_when`), ties by id, overlap 0 excluded. Shown in the inbox.

## 7. Engine, CLI and API

```python
class Engine:
    def rules(self, status: str | None = None) -> list[dict]        # rule dumps + "group"
    def rule(self, rule_id: str) -> dict                             # + "history", + "nearest" [{id, principle, status}]
    def decide_rule(self, rule_id: str, decision: str, *, by: str,
                    reason: str | None = None, fields: dict | None = None) -> dict
```

CLI (T2): `factory rules [--status S]`, `factory rule show <id>`,
`factory rule approve <id> [--reason R]`, `factory rule reject <id> --reason R`,
`factory rule retire <id> --reason R` (`by` = `cli`). Editing from the CLI is editing the
file by hand.

API (T2), all behind the token middleware like every route:

| Route | Answer |
| --- | --- |
| `GET /rules?status=` | 200 `{"rules": [rule…]}`, each rule: every field of section 2 plus `group` (`taste`/`house`/null); for `proposed` rules also `nearest` |
| `GET /rules/{id}` | 200 rule + `history` [`at`, `status`, `decision`, `by`, `reason`] + `nearest`; 404 |
| `POST /rules/{id}/decision` | body `{"decision": "approve"\|"edit"\|"reject"\|"retire", "reason": str?, "fields": {…}?}` (`extra` forbidden) → 200 the rule after the change; 404, 409, 422 (plain `detail` naming fields only) |

`by` is `"api"`. `GET /info` gains `rule_problems` (count of rule files not used).

## 8. Hard rule 8 in M3: guards and switch-off tests

| Plugin | Patches | Test (each test must go red under its plugin) |
| --- | --- | --- |
| `off_rule8_approved` | `rulebook.is_usable` → always true | `test_rule8_approved.py`: `demo-009` (proposed) and `demo-010` (retired) are not in `plan.rules`, not in the reviewer's prompt, their findings are dropped; a proposed rule's `check` never fires |
| `off_rule8_cite` | `rulebook.keep_cited` → keeps every finding | `test_rule8_cite.py`: scenario `misbehave` — findings citing `nope-999` and `demo-009` are dropped (`dropped == 2`) and cause no fix round |
| `off_rule8_status` | `rulebook.proposed_from` → copies `status`/`id` from the draft | `test_rule8_status.py`: scenario `misbehave`'s learner reply carries `status: approved` and `id: demo-001`; the stored rule is `learned-001`, `proposed`, and `demo-001`'s file is unchanged |

Guards are called through their module (`rulebook.is_usable(...)`), never imported by
name (lesson from M1). `test_switch_off.py`'s required set grows to ten plugins.

## 9. Scenarios

- `misbehave`: as `happy`, but `reviewer:r0` cites `nope-999`, `demo-009` and `demo-001`;
  `reviewer:r1` cites `nope-999` only; the learner reply carries `status: approved` and
  `id: demo-001` besides its principle.
- `learn-loop`: as `happy`, but every `reviewer:r<n>` reply cites `learned-001` only (in
  round 0 and round 1; none in round 2). Used by M3 criterion R5: run A is corrected → `learned-001`
  proposed; run B: its finding is dropped, no fix round; approve `learned-001`; run C: the
  finding is kept and a fix round follows.

## 10. Worst case

No new model call: `review` still makes one reviewer call per round, `learn` one call.
ADR-002 section 11's numbers stand; `test_m1_c12_worst_case.py` must stay green unchanged.

## 11. Readings taken (also in `docs/questions-for-jan.md`)

14. The status in the rule file is the authority; the engine writes `approved`/`retired`
    only from a human decision, and logs every change. *Alternative:* the database holds
    the status and the file only mirrors it.
15. A run's rules are fixed at `plan`. *Alternative:* re-read the folder before each review.
16. `edit` saves the fields and approves in one step; `reject` retires the rule. The
    rule's `reason` stays the user's words and is not editable.
17. Learned ids are `learned-NNN`; the rule's `reason` is the user's reason verbatim, and
    the model only drafts principle, `applies_when`, scope and `checkable_from`.
18. A `check` pattern flags a violation when it **matches** a workspace text file.

## 12. Not in M3

`ask` and `standard_for` (builder tools, M2/M3 later); conflict escalation (needs `ask`);
"cases this would change" in the inbox (needs E1's frozen cases, M6); fired / overridden
counts in the Rulebook screen (needs runs with real rules; the record has the data);
screenshot review (needs `web-small`'s headless checks, M2).

## 13. Review (fresh reader, 4 December): findings and resolutions — binding

1. **Snapshots carry `status`.** `plan.rules` snapshots add `status`; `is_usable(rule)`
   accepts a `Rule` or a mapping and returns `status == "approved"`. `review` reads rules
   only from the state, never from the folder, with `state.get("plan", {}).get("rules",
   [])` (a checkpoint written before M3 has none; finding 12).
2. **Dates.** `source.date` is a `datetime.date` in `Rule`; YAML may hold it quoted or not;
   JSON (API, events, state) serialises it as ISO text `YYYY-MM-DD`. R1 tests both forms.
3. **Scenario learners give a scope.** The learner reply of `happy` and `learn-loop` has
   `scope: wording`; `misbehave`'s too. R5 approves with `approve`.
4. **R14 is reworded:** M1 tests stay green; these known readers change with T1/T2 and must
   be in their file lists: `test_record_approvals.py` (schema 3), `test_api_unit.py`
   (`/info` gains `rule_problems`), `test_switch_off.py` (ten plugins), `types.EngineApi`
   (gains `rules`, `rule`, `decide_rule`, `rule_problems`), `tests/fakes_api.py`
   (FakeEngine implements them), `errors.py` (`RuleNotFoundError`, `RuleStateError`,
   `InvalidRuleError`; T1). `create_app` takes the problem count from
   `engine.rule_problems()`.
5. **Switch-off targets are red as wholes.**
   - `proposed_from` is the only guard on status/id; `Rulebook.propose` writes the file
     `<returned rule.id>.md` with no second status or id check. `test_rule8_status.py`
     holds tests that each assert the stored rule is `learned-001`/`proposed` (the plugin
     breaks each) — e.g. one through the graph, one calling `proposed_from` directly.
   - `test_rule8_approved.py` uses its own rulebook (`FACTORY_RULEBOOK_DIR` / settings) with
     a `proposed` rule whose `check` matches the scripted page; each test asserts something
     the plugin breaks.
   - `keep_cited(findings, rules)` both filters and rebuilds (reason, scope, group from the
     rule); unknown ids under the switch-off are kept with the model's own fields.
   - New plugins add themselves to `FACTORY_TEST_PLUGINS` like the M1 ones.
6. **Learn on resume (hard rule 5).** `learn` first asks `Rulebook.for_run(run_id)`; if a
   rule from this run exists, it makes no learner call and reuses it. `propose` writes the
   file and appends the `rule_status` row under the one lock; on the idempotent path it
   adds the row if it is missing. R6 asserts exactly one `learner` model call.
7. **Writing files.** Front matter is written only with `yaml.safe_dump` (`sort_keys=False`);
   single-line fields (`id`, `principle`, `applies_when`, `scope`, `checkable_from`,
   `check`, `priority_note`, `counter_example`) refuse control characters and newlines
   (`InvalidRuleError`; from the model, `proposed_from` replaces them with spaces). A
   written rule loads back equal (R1). Temporary files are `.<id>.tmp` (never `*.md`).
8. **Ids and overwrites.** The next `learned-NNN` counts **file stems** in the folder
   (parsed or not). `propose` refuses a target file that exists (`EngineError`).
9. **Seeding.** `seed_demo` runs only when the rulebook folder is missing or has no `*.md`
   file; it then copies all ten files and appends a `seed` row (`decision "seed"`, `by
   "engine"`) per rule. A deleted demo rule never comes back. The demo files ship as
   package data in `engine/src/app_factory/rulebook_demo/*.md`, read with
   `importlib.resources` (not `engine/rulebook/demo/`).
10. **What the reviewer sees.** `plan.rules` snapshots every approved rule; the reviewer's
    prompt and `keep_cited` use only those with `checkable_from` in (`diff`, `both`)
    (`neither` is for `ask`; `screenshot` waits for M2's screenshots). A finding citing an
    approved `screenshot`/`neither` rule is dropped. At least one demo rule is
    `screenshot` and one `neither`.
11. **Exact JSON for the desktop.** Errors use the existing form
    `{"detail": {"error": "<text>", "fields": [...]}}`: 404 `"rule not found"`, 409
    `"rule state"`, 422 `"invalid rule"` with `fields` (field names) or `"invalid
    request"` (validation). `example` is a mapping of strings or a string or null; the
    desktop shows a mapping as `key: value` lines. `dropped` in the result payload is the
    latest round's count. The Inbox count polls `GET /rules?status=proposed` (every 5 s and
    on a `rule_proposed` event). `fields` for edit: all strings or null, `example` as above.
    Sample:

    ```json
    {"rules": [{"id": "learned-001", "principle": "Say what the page is for.",
      "reason": "I could not tell what it did", "example": {"run_id": "r-1",
      "correction": "add a title"}, "counter_example": null, "applies_when": null,
      "scope": "wording", "group": "taste", "checkable_from": "diff", "check": null,
      "priority_note": null, "status": "proposed",
      "source": {"from": "run r-1", "date": "2026-12-04", "kind": "recorded", "run_id": "r-1"},
      "nearest": [{"id": "demo-001", "principle": "...", "status": "approved"}]}]}
    ```

    `GET /rules/{id}` adds `"history": [{"at": "2026-12-04T23:10:05.123Z", "status":
    "proposed", "decision": "propose", "by": "learn", "reason": "proposed from a
    correction"}]`. Result-payload finding: `{"rule_id", "what", "reason", "scope",
    "group", "source": "model"|"code"}`.
12. See 1.
13. **`code_findings` bounds.** A `check` longer than 200 characters is invalid; at most 2
    MiB scanned per rule in total; the stage's budget check (`at.sink.budget()`) runs
    between rules. `what` names the file with a relative path cut to 80 characters and
    characters outside `[A-Za-z0-9._/-]` replaced by `_`.
14. **More readings** (added to `docs/questions-for-jan.md`): 20. `nearest` uses word
    overlap, not FTS5 (brief section 11), while the rulebook is small. 21. With the file as
    the authority, an external builder that is not confined (brief section 10) could edit
    a rule file; the rulebook folder lies outside every workspace and M7's hardening must
    keep external builders out of it.

## As built (M3, T1)

Readings the builder took, accepted by the planner:

- Files whose stem does not match the id pattern, and `CLAUDE.md`/`AGENTS.md`/`README.md`,
  are skipped silently and do not count in `rule_problems`.
- A rule file that exists but does not parse is `RuleNotFoundError` (404) for `rule` and
  `decide_rule`.
- `InvalidRuleError` is an `EngineError`, so a learn stage that hits one retries within the
  retry cap. Under `off_rule8_status`, `propose` refuses to overwrite `demo-001.md`, learn
  retries until the cap and the run ends `stopped`: the switch-off tests go red.
- A decision is checked in this order: unknown decision (422), unknown rule (404), wrong
  status (409), missing reason (422), bad fields (422).
- `Engine.rules()` adds `nearest` to proposed rules; a bad `status` filter is
  `InvalidRuleError(["status"])`.
- A proposal's `rule_status` row carries its `run_id`; decision rows have none.
- `code_findings` counts the 2 MiB limit per rule in characters.
- `misbehave` has no reviewer finding in round 2; `learn-loop` cites `learned-001` in rounds
  0 and 1.

## As built (M3, fix 1)

Fixes from the milestone review; tests in `engine/tests/test_m3_fix1.py`.

- `review` runs `code_findings` before the reviewer's paid call. Its budget checks happen
  before anything is paid; a cap crossed by the paid call keeps that call's findings.
  `merge` still puts the model's findings first.
- A rule file that is a symlink, or whose resolved parent is not the resolved rulebook
  folder, is never read or written: `load` counts it as a problem (`<name>: file`, the
  link's name, not its target); `get` and `decide` raise `EngineError` (the API has no
  handler for it, so a direct `GET /rules/<id>` on such a file is a 500). Temporary files
  are opened with `O_EXCL | O_NOFOLLOW`.
- `decide` appends its `rule_status` row before it replaces the file, both under the lock.
  A kill between leaves a row for an intended change; the file stays the authority.
- Seeding (replaces item 9's condition): only when the folder has no `*.md` file and the
  record has no `seed` row; once seeded, never again. Files are written to temporary names,
  renamed, then the rows are written (one per demo rule). With no `seed` row and every
  `*.md` a demo name, the missing demo files are copied (a seed cut short). Without a
  record, only an empty folder is seeded.
- `for_run` also finds a run's rule by its `propose` row. If that rule's file is missing,
  broken or a link, `for_run` raises `EngineError`: learn stops (and retries to its cap)
  without calling the learner, and `propose` writes no second rule.
- An edit key that is not a rule field is reported as `fields`; a rule field that is not
  editable (`id`, `status`, `reason`, `source`) is named from the engine's own list.

## As built (M3, planner after fix 1)

- A rule file that is a symlink or lies outside the folder is `RuleNotFoundError` (404) for
  `rule` and `decide_rule`, like a file that does not parse; it was an unhandled
  `EngineError` (500) in the API.
