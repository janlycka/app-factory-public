# ADR-024: A daily spend cap for taste calls

- **Status:** implemented for M21 R4.
- **Builds on** [brief section 6](../00-brief.md#6-the-taste-stage), rule 7 of the
  [taste brief](../01-taste-stage.md), [ADR-002](ADR-002-graph-contract.md) for call costs
  and clean stops, and [ADR-007](ADR-007-ideas-intake.md) for the local day.

`FACTORY_TASTE_DAILY_CAP` is a USD limit shared by review and learn calls in the run
record. Unset or zero turns it off. A call with an unknown cost stays unknown in the
record and counts as $0.50 toward the cap, just as it does toward the run's cost cap.
The engine reads the calls already booked for the day, so a restart keeps the total.

The call counts on the computer's local date when it starts, using the record's clock.
The engine finds each midnight separately so the day can be shorter or longer than 24
hours when clocks change.

The engine checks the total before each taste call. A call can take the total to or
above the limit because its cost arrives afterward. When the total has reached the
limit, the next taste call stops its stage and run with “daily taste cost cap reached.”
The usual run status and events show the reason. After midnight, `factory resume <run>`
continues from the capped stage with its saved approvals and completed work.
If the cap blocked the text-only fallback after a screenshot refusal, the resumed
review goes straight to the fallback. A later build round can send its new screenshot.

With the cap enabled, a shared file lock holds the check and booking together so parallel
runs cannot both spend the same remaining budget. Before contacting the provider, the
engine commits a reservation at the known worst-case cost when available, or records an
unknown cost that counts as $0.50. It releases the lock before the call, so other runs
can spend against the remaining budget. It replaces the reservation with the final
booking when the call returns. If the engine dies first, the reservation keeps counting
for the day the call started.

**Reading of the evaluation budget.** Jan approves a separate budget for each paid
evaluation run. Evaluation B's live smoke opens its own record with the daily cap off,
so its spend counts toward that evaluation's budget and sits outside the engine's daily
total. See question 81 (a question for the owner, kept private) and
[Evaluation B's OpenRouter runs](../evals/regression.md#evaluation-b-the-taste-review-seeded-set).
