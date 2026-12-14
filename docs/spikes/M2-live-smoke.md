# M2 live smoke: one real run on Jan's model server

- **Date:** 4 December 2026
- **Criterion:** M2 B9 ("It builds one small web tool within its caps; the checks open it in
  a headless browser; every call is recorded with cost")
- **Result: pass.** One run from idea to a delivered git repository, every stage live.

## Setup

`FACTORY_MODE=live`, `FACTORY_MODEL_SERVER=custom`, Jan's OpenAI-compatible server on his
private network (`claude-opus` as the builder model, `claude-haiku` as the light model),
booked as local ($0, `cost_status: local`). Engine at `84e0310`. Run `r-20261204-6f0952`,
started with `factory run`, both approvals given from the CLI.

Idea: *"A small page that splits a restaurant bill between friends: enter the total, the
tip percentage and the number of people, and it shows what each person pays."*

## What happened

| Stage | Duration | Model calls | Notes |
| --- | --- | --- | --- |
| intake | 2 ms | 0 | |
| shape | 10.3 s | 1 (haiku) | Clean spec: said / implied / gaps, no questions needed; sensible defaults (equal split, tip on the entered total, 15 %, 2 people) |
| approve spec | — | 0 | approved (smoke test, by the planner) |
| plan | 12 ms | 0 | 8 approved demo rules fixed for the run |
| build | 39.5 s | 3 (opus) | `write_file index.html`, then `run_check` × 4 (all ok), then a summary with five assumptions |
| checks | 1.8 s | 0 | all five items passed; screenshot and review JPEG written under `data/artifacts/<run>/` |
| review | 4.4 s | 2 (haiku) | the call with the screenshot was refused by the server (`OpenAIInvalidRequestError`, 40 ms); the retry without the image succeeded; no findings |
| approve result | — | 0 | accepted |
| deliver | — | 0 | workspace became a git repository, one commit |

Six model calls, all booked with model id, server `custom`, duration and cost $0 (local).
Five `tool_call` events. No fix round (no findings, checks passed).

**The page works:** checked by hand in headless Chromium after the run — bill 100, tip 15 %,
2 people → tip 15.00, total 115.00, each 57.50; 3 people → 38.33. The layout is a clean
centred card (screenshot `data/artifacts/r-20261204-6f0952/screenshot-r0.png`).

## Found and fixed

1. **Files written by the builder were mode 0600** (`mkstemp`'s default); a web page is read
   by others. Now 0644 (test in `test_m2_b2_builder_tools.py`).
2. **The CLI printed "(scenario happy)" in live mode,** where scenarios do not apply. It now
   prints the server kind.

## Found, not fixed

3. **(Settled later the same day: the server now accepts images; one probe call with the
   review JPEG was described correctly.)** **Jan's server refused image parts,** so the reviewer never sees the screenshot there and
   rules checkable only from a screenshot never apply. The fallback works as designed. Either
   the server gains image support, or such runs are reviewed from code only (question 32).
4. **The checks prove the page loads, not that it computes right.** The builder said so
   itself. Behaviour tests (fill the inputs, read the result) would need a per-spec test the
   builder writes and a check that runs it: a candidate for later, not M2.
5. The reviewer found nothing. With eight generic demo rules and a tidy page that is
   plausible, but this run does not show the reviewer finding a real violation live. A
   second smoke with a seeded flaw (e.g. a page without a heading) would show it.

## Second run: a seeded flaw, with images (same day)

Run `r-20261204-4a842c`, after the server began accepting images. Idea: *"A tip calculator
page. Do not put any heading or title on the page, just the form. Under the form, fill the
empty space with a paragraph of lorem ipsum placeholder text."* The spec kept both flaws.

| Round | Build | Review (saw the screenshot every time) |
| --- | --- | --- |
| 0 | 60 s | `demo-001` no heading; `demo-004` lorem ipsum (model **and** the rule's code check); `demo-005` the tip starts at 0 % — a real flaw nobody planted |
| 1 | 53 s | fixed `demo-005` (15 % preset selected); `demo-001` and `demo-004` remain |
| 2 | 31 s | changed nothing: "both review findings ask for things the spec rules out" |

14 model calls, all ok, $0; checks passed every round; dropped 0. The run waits at the
result approval for Jan.

**What it shows:** the reviewer cites only approved rules, sees the screenshot, the code
check and the model agree on `demo-004`, and the fix loop fixes what it can. **What it
exposes:** when the approved spec contradicts an approved rule, nothing decides which wins;
the builder sided with the spec, the reviewer kept citing the rule, and one fix round was
spent for nothing (question 33).
