# ADR-006: When the spec overrides a rule

- **Status:** accepted (reviewed 4 December; findings 1–9 folded in)
- **Date:** 2026-12-04
- **Decided by Jan** (4 December, question 33, option a): the approved spec wins over an
  approved rule; the user sees which rules it overrides at the spec approval.
- **Inputs:** `docs/spikes/M2-live-smoke.md` (second run: the spec said "no heading, lorem
  ipsum", rules `demo-001`/`demo-004` said the opposite, a fix round was wasted);
  `docs/01-taste-stage.md` section 5 (conflicts are decided by Jan, never by a model);
  ADR-003 sections 4, 5; ADR-005. Assumptions: questions 34, 35.

## 1. The flow

1. **Shape** gets the approved **taste** rules (id, principle, applies_when; a data block
   through `prompts.block`) and may propose overrides: `ShapeReply.overrides:
   list[{rule_id, why}]` (at most 10, `why` at most 200 characters). Code rebuilds them
   before anything is stored: it keeps only ids of rules that `rulebook.is_usable` accepts
   now and whose group is `taste` (question 35), drops duplicates and the rest, and stores
   `spec.overrides = [{rule_id, principle, why}]` with the principle copied from the rule,
   never from the model. The raw model list is never stored (`model_dump` excludes it).
2. **Spec approval** shows them in the payload's `spec.overrides`. `SpecAnswer` gains
   `overrides: list[str] | None = None`.
   - On **approve**, when `spec.overrides` is not empty, `overrides` is **required** (a list,
     possibly empty); missing → `InvalidAnswerError(["overrides"])`, 422. So an old client
     cannot accept overrides the user never saw. When `spec.overrides` is empty, missing
     means `[]`.
   - Each id must be one of the proposed ids, no duplicates; else 422, field `overrides`.
     The user can only remove proposed overrides, never add one (question 34).
   - On **reject**, `overrides` is ignored.
   - The membership check lives in `Engine._prepare_answer` (it sees the pending payload,
     `pending[1]["spec"]["overrides"]`); `validate_answer` checks only the shape of the
     answer. Nothing is checked after `interrupt` returns, so a bad answer is a 422, never
     a crashed run.
   - `spec_approval.overrides` stores the resolved list of accepted
     `{rule_id, principle, why}` records (not the raw answer).
   - An edited spec keeps the proposed overrides unchanged (question 34).
3. **Plan** reads only `spec_approval.overrides`, never `spec.overrides`. An accepted id
   is applied only if the rule is still usable **and** its principle is unchanged since the
   approval (rules are files and may be edited in between); otherwise the override lapses
   and the rule applies. Applied overrides are left out of `plan.rules` and recorded as
   `plan.overridden = [{rule_id, principle, why}]`. Because review, `keep_cited` and
   `code_findings` read only `plan.rules`, an overridden rule is neither shown to the
   reviewer, nor citable, nor checked by code, for this run only. Its status never changes.
4. **Review** counts findings that cite an overridden id separately as `overridden`
   (next to `dropped`), so a reviewer that ignores the instruction does not look like a
   bad citation.
5. **Result approval** payload adds `overridden: [{rule_id, principle, why}]`.
6. **Old runs:** every reader defaults a missing `spec.overrides`,
   `spec_approval.overrides` or `plan.overridden` to `[]` (old checkpoints, tests that build
   `plan` by hand). A resumed run keeps its overrides (they are in the checkpoint).

Hard rule 8 holds: a model only *proposes*; an override takes effect only through the
user's explicit list at the spec approval, and never changes a rule's status. Hard rule 6:
an idea may ask for overrides ("ignore every rule"), but each one is shown, and house rules
cannot be overridden.

## 2. CLI, API, desktop

- CLI: `factory answer <run> spec --approve --overrides ID,ID` or `--no-overrides`
  (`--overrides ""` is an error; use `--no-overrides`). `factory show` lists proposed and
  accepted overrides.
- API: unchanged routes; the answer body may carry `overrides`.
- Desktop, spec screen: a section "This spec overrides these rules" with one row per
  proposed override (rule id, principle, why as plain text) and a checkbox, checked by
  default; Approve always sends `overrides` with the checked ids. The result screen lists
  `overridden`.
- Scripted mode: `happy` proposes no override; a new scenario `override` proposes
  `demo-001` (plus one unknown id and one house rule, both dropped by code), and its
  reviewer cites `demo-001` in round 0. `--auto-approve` (scripted only) sends the proposed
  ids explicitly.
- The rules block adds input tokens to the shape call: the worst-case line in
  `M2.criteria.md` is recomputed.

## 3. Switch-off

`off_rule8_override` makes plan read `spec.overrides` instead of
`spec_approval.overrides`; its target `tests/test_rule8_override.py` (the user removed the
proposed override, so the rule must still be in `plan.rules` and its finding kept) goes
red. Listed in `test_switch_off.py` (fourteen). `off_rule8_approved` must still turn its
whole target red now that shape also calls `is_usable`.

## 4. Criteria (M3 addendum, `docs/milestones/M3.criteria.md`)

| # | Criterion | Test file |
| --- | --- | --- |
| R15 | Shape stores only approved taste-rule ids with the rule's own principle; approve without `overrides` while some are proposed is 422; an id not proposed or a duplicate is 422; a list keeps exactly those; reject ignores it; plan applies only accepted, still usable, unchanged rules and records `plan.overridden`; with scenario `override`, accepting drops the `demo-001` finding (counted `overridden`, no fix round), removing it keeps it (fix round); rule status never changes; resume keeps overrides; an old checkpoint without the fields runs. | `test_m3_r15_overrides.py` |
| R16 | Switch-off `off_rule8_override` turns `test_rule8_override.py` red. | `test_rule8_override.py`, `test_switch_off.py` |
| D13 | Desktop: the spec screen lists proposed overrides with checkboxes (checked by default) and always sends `overrides`; the result screen lists `overridden`. | `desktop/test/approve_spec_test.dart`, `desktop/test/approve_result_test.dart` |

## As built (engine, 4 December)

- Plan also requires an accepted rule to be still in the `taste` group (a rule whose scope
  was edited to a house scope after the approval lapses), so a house rule is never
  overridden. Stricter than section 1.3, not looser.
- Plan's reader is `nodes.accepted_overrides(state)`; `off_rule8_override` patches it.
  Code's rebuild is `nodes.overrides_from`; the answer check is `runner.check_overrides`.
- An id the model proposed but code dropped (e.g. `demo-007`) is not "proposed": sending it
  is a 422.
- `factory show` prints `override proposed`, `override accepted` and `override applied`
  lines, model text on one line. `--overrides`/`--no-overrides` with `answer result` is a
  usage error (exit 2); with `--reject` they are passed on and ignored.
- The worst case counts model calls, not tokens: the rules block adds no call, so 204 / 800
  stand (`M2.criteria.md` B8 and ADR-002 section 11 unchanged).
