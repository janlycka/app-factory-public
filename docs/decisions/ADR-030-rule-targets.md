# ADR-030: a rule can be limited to build targets

Status: accepted, 12 December 2026 (Jan, question 113)

## Context

Rules say when they apply in free text (`applies_when`), which only a model reads. Plan
snapshots every approved rule, so the reviewer of a web app was shown the three phone-only
demo rules added in M16 and cited them ("the Add button is not at the bottom, in reach of a
thumb"). In evaluation C's 11 December set that started 15 extra fix rounds, 92% of the
token rise, and changed no check (`docs/evals/C-20261211-tokens.md`).

## Decision

1. A rule may carry `targets`, a list of build targets. Absent means every target.
2. Plan leaves out a rule whose `targets` do not include the run's target. Build, code checks
   and review read only `plan.rules`, so one filter covers all three; a resumed run keeps
   its snapshot (ADR-003 section 4).
3. demo-011 to demo-013 ship with `targets: [flutter-android]`. A rulebook seeded before
   this gets the line once, only where its copy is the shipped file unchanged.
4. Shape still sees every taste rule with its `applies_when`: the target is chosen there.

## Not done (freeze)

No desktop control for `targets`, and Learn does not propose it. A person can add the line
to a rule file by hand.
