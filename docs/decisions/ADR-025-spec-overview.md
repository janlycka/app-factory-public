# ADR-025: a visual TL;DR of the spec (chart and summary) before the spec approval

Status: accepted, 11 December 2026 (Jan asked for it; M22 task 2).

## Context

Jan reads the spec approval to decide whether a build should start. The page is text: what
the idea said, what it implies, gaps, the spec, criteria. He asked for a flowchart of the
proposed app and a summary of about 200 words at the top, after his Visual Explainer app.

## Decision

1. **One more call in the shape stage**, after the shape reply: the light model, role
   `overview`, through `models.invoke_structured` with its deadline and cost booking. It is
   given the shaped spec as data blocks and returns a summary and a small flow (2 to 12
   nodes of four kinds, at most 16 edges). It is not a new stage: the stage list stays as
   the brief has it, and the shape step stays one finished step for resume (rule 5).
2. **It cannot stop a run.** A reply that breaks the contract, an error or a timeout gives
   `overview: null` and an `overview_failed` event; the run goes on to the layouts. The
   chart is a reading aid, not part of what is approved: Approve sends the spec text,
   criteria and choices as before.
3. **`shape_reply` is not changed**, so evaluation A's arms (which call it) measure the
   same thing as before.
4. **Drawn by code, from data.** The desktop lays the flow out top-down itself (longest
   path rows) and draws labels as text. The model never sends coordinates, styles or
   markup.
5. **Two pages, no tabs.** Jan chose it on 11 December (question 111). Page 1, "The app",
   asks whether this is the right app: a small left-to-right happy path (the main thing a
   user does, 2 to 7 nodes named by the model in `happy_path`) with the summary under it,
   then the idea, gaps, spec and questions; its right column is the big top-down chart.
   Page 2, "The build", holds the layouts, criteria, overrides, target and builder, and
   ends with Approve. "Next" sends nothing; only Approve approves (rule 1).
6. **Not redrawn on edit.** An edited spec text is not sent back to the model before the
   approval; a note says so. Redrawing would be a paid call per edit.

## Consequences

One more light-model call per run (about 1 to 2 thousand tokens). Runs shaped before M22
show no chart. Visual Explainer's code is not ported (it is not in the porting list); only
the idea is.
