# Evaluation C for Flutter: notes on `cases.json`

Frozen on 7 December (P1): `cases.lock` holds the file's sha256 (see the last note).
Format: ADR-019 section 17.1 (`"version": 2`, `"target": "flutter-android"`, the usual
case fields, a one-line `note` as in `evals/c2`). The cases started from ADR-019 section
17.3. A second agent then checked them by running them for real and closed the holes it
found (listed below). The file is that agent's proposed file with one change:
**`f-s2-water` is first**, because the smoke runs the first case (17.2) and the water
case is the one spike F proved end to end.

## The empty app, and why a criterion fails on it

The empty app is the skeleton's `lib/main.dart` (ADR-019 section 6.1): a `FactoryApp`
showing an empty screen. It has **no widget with a key**. So, in the generated test
(section 3's table, section 6.2's helpers):

- **Any step fails.** `fillKey` takes `.first` of an empty finder and `enterText` throws;
  `tapKey` calls `ensureVisible` on a key that is not there and throws. The test ends
  as `error`.
- **`visible: k`** fails (`findsOneWidget`, 0 found).
- **`text: k, contains: s`** fails (`findsWidgets` needs at least 1; 0 found).
- **`count: p, equals: n`** with n above 0 fails.
- `absent` and `count ... 0` pass on the empty app. They are used only after steps or
  next to a `visible` or `text`.

Below, "Red because" names the first line that fails on the empty app. "Forces" says
what the app must do for the criterion to pass.

## f-s2-water (size 2, 5 criteria)

| Id | Red because | Forces |
| --- | --- | --- |
| c01 The counter starts at zero | `text glass-count` (no steps) | `Glasses: 0` and `8 to go` at start. |
| c02 Seven taps add seven glasses | step 1, `click add-glass` | Each tap adds one: `Glasses: 7`, and still `1 to go` at 7 (the goal is not reached early). |
| c03 The count never goes below zero | step 1, `click remove-glass` | A `remove-glass` button; tapping it at 0 leaves `Glasses: 0`. |
| c04 Eight glasses reach the goal | step 1, `click add-glass` | At 8 the status reads `Goal reached`. |
| c05 Remove takes one glass away | step 1, `click add-glass` | Two adds and one remove give `Glasses: 1` and `7 to go`: remove really takes one away above 0. |

## f-s3-gym-log (size 3, 6 criteria)

| Id | Red because | Forces |
| --- | --- | --- |
| c01 The log opens empty | `text total-volume` (no steps) | `Volume: 0 kg` at start, no row `set-row-0`, no `error` at start. |
| c02 Two sets are listed in order | step 1, `fill exercise` | Three fields and `add-set` that work; exactly two `set-row-` keys, oldest first; each row's line in one text (`Bench press 60 kg x 8`, `Squat 80 kg x 5`); no `error` after valid adds. |
| c03 The volume adds weight times reps | step 1, `fill exercise` | 60 x 8 + 80 x 5 = 880, shown as `Volume: 880 kg`. |
| c04 A zero weight or zero reps is refused | step 1, `fill exercise` | Weight 0 and, separately, reps 0 add no row; one `error` widget shows. |
| c05 Clear removes every set | step 1, `fill exercise` | One fill, two adds, then `clear` leaves no `set-row-` key at all and `Volume: 0 kg`. |
| c06 An empty exercise is refused | step 1, `fill weight` | Weight and reps filled, exercise left empty: no row, `error` shows. |

## f-s3-shopping (size 3, 7 criteria)

| Id | Red because | Forces |
| --- | --- | --- |
| c01 The app opens on an empty To buy tab | `visible item-name` (no steps) | Opens on To buy: `item-name` on screen, Bought's `clear-done` not on screen (off-stage counts as absent), `0 to buy`. |
| c02 Two added items are listed in order | step 1, `fill item-name` | Rows `item-row-0` `Milk`, `item-row-1` `Bread` in the order added, exactly two `item-row-` keys (the `item-check-` buttons do not count), `2 to buy`. |
| c03 A bought item leaves the list | step 1, `fill item-name` | `item-check-0` removes Milk from To buy, the rows re-number (`item-row-0` is `Bread`), `1 to buy`. |
| c04 Bought lists items in the order bought | step 1, `fill item-name` | Buy Bread (`item-check-1`) before Milk (`item-check-0`), open `tab-done`: exactly two `done-row-` keys, `done-row-0` Bread, `done-row-1` Milk; To buy's `item-name` is not on screen. |
| c05 An empty name adds nothing | step 1, `click add-item` | An empty add, then `Eggs`: exactly one row, `Eggs`, `1 to buy` (an app that adds blank rows has two). |
| c06 Clear empties Bought | step 1, `fill item-name` | `clear-done` leaves no `done-row-` key at all, and the app stays on Bought (`clear-done` still on screen). |
| c07 The To buy tab comes back with its items | step 1, `fill item-name` | `tab-done` then `tab-list` brings To buy back (`item-name` on screen, `clear-done` not) with `Milk` still in `item-row-0`. |

## Changes after the check

The checker wrote a correct app and a wrong app per case (`cf-check/apps/`). On the
draft criteria, **every wrong app passed every criterion** (`out/matrix.txt`,
`wrong-*-draft`). Each change below stops a wrong app:

| Case | Change | Wrong app it stops |
| --- | --- | --- |
| water | c02: seven taps (was three), expects `Glasses: 7`, `1 to go` | the goal reached at 7, not 8 |
| water | new c05: add, add, remove gives `Glasses: 1`, `7 to go` | `remove-glass` does nothing (c03 alone passes it at 0) |
| gym | c02: also `absent error` | `error` shown after every add, valid ones too |
| gym | c04: also a set with reps 0 (was weight 0 only) | reps 0 accepted |
| gym | c05: two adds, then Clear, then `count set-row- equals 0` (was one add and `absent set-row-0`) | Clear removes only the last set |
| gym | new c06: empty exercise refused | an empty exercise accepted |
| shopping | c04: buy two items in reverse order, expect Bought in buying order (was one item) | Bought in the order added, not bought |
| shopping | c06: `count done-row- equals 0` (was `absent done-row-0`) | a Clear that leaves any Bought row, not only row 0 |
| shopping | new c07: `tab-list` brings To buy back with its items | the To buy tab never comes back |

Earlier changes to the ADR draft that stay: the gym-log idea says no message is on screen
before a refused add, and gym c01 checks `absent error`; shopping c05 adds `Eggs` after
the empty add; shopping c06 checks `visible clear-done`; a `note` per case. The water
`note` still says spike F proved its file; since then c02 and c05 changed, and the
proof for the current file is the run below.

## Run for real (7 December, the checker, `cf-check/out/matrix.txt`)

Generated by the engine's `flutter_target.generate` (main, `604ecca`) and run with
`flutter test --reporter=json` in the sandbox, on a copy of the skeleton. The files run
(`cf-check/genp/`) are byte-identical to what this `cases.json` generates (sha256
prefixes `072a1d5b24bf` water, `550cfe403526` gym, `8196dc07ae84` shopping).

| Run | Result | Seconds |
| --- | --- | --- |
| water on the empty app | c01–c05 all `error` (red) | 9.0 |
| gym on the empty app | c01–c06 all `error` (red) | 9.5 |
| shopping on the empty app | c01–c07 all `error` (red) | 8.8 |
| water on `water.dart` | c01–c05 `success` (green) | 15.5 |
| gym on `gym.dart` | c01–c06 `success` (green) | 18.2 |
| shopping on `shopping.dart` | c01–c07 `success` (green) | 16.9 |
| water on `water_wrong.dart` | c02, c05 red | 14.7 |
| gym on `gym_wrong.dart` | c02, c04, c05, c06 red | 16.3 |
| shopping on `shopping_wrong.dart` | c04, c07 red | 22.2 |
| draft criteria on the three wrong apps | all `success` (the holes) | 26.3, 18.1, 13.9 |

Each wrong app passes some criteria on its own, but none passes them all, so none is
`complete`.

## Limits of the criteria language

What these criteria cannot check, and how the cases live with it:

- **Steps first, then expectations.** No check between steps, so "Clear removed what was
  there" is shown by adding more than one set (gym c05), not by checking before and
  after.
- **At most 8 steps and 4 expectations** (`criteria.STEPS_MAX`, `EXPECT_MAX`). Longer
  flows, such as adding again after Clear, do not fit.
- **No restart** (assumption A10). The apps keep data in memory; saving is not tested.
- **`contains` looks inside one `Text` widget** (`find.textContaining` under the key).
  `Bench press 60 kg x 8` split into a title and a subtitle fails. The idea says a row
  "reads like" that line, and the criteria win over the spec's text (question 94).
- **Substrings.** `0 to buy` is inside `10 to buy`, `1 to go` inside `11 to go`; no
  criterion reaches those counts.
- **Key prefixes.** A key like `set-row-0-delete` would count as a row. The ideas name no
  such key; a builder that invents one fails the counts.
- **On screen only.** `count` and `visible` see built, on-stage widgets. A long lazy list
  would show fewer rows; these cases have at most two.
- **Fields after an add are unspecified.** Gym c05 taps `add-set` twice after one fill.
  An app that keeps the fields adds two sets; an app that clears them refuses the second
  add. Either way Clear must leave no row, so the criterion is fair to both. But for an
  app that clears its fields, c05 cannot tell a full Clear from one that removes only the
  last set.
- **No look at layout or wording beyond the keyed texts.** Labels such as "Add set" or
  "Bought" are not checked; the taste review sees the screenshot.

## Validation (7 December, main at `604ecca`)

With `engine/.venv/bin/python` and main's `engine/src`: every criterion of the three
cases passes `criteria.validate_fixed(..., target="flutter-android")` and
`criteria.validate(..., target="flutter-android")` with 0 dropped;
`eval_cases._validate` accepts the file (version 2, cases in the order water, gym,
shopping); `eval_cases.load(require_lock=False)` gives hash
`07e640cdb42a07bf9836f8eb10b2e103b8a9e12ae226c253ff516bff4316e114`.

The loader on main does not read `target` yet: `_validate` reads only `version` and
`cases`, and checks criteria with the web rules. The phone rules on load come with the
harness task.

- 7 December, before the freeze: each idea now begins "A phone app:", because the engine takes a run's target from the idea (`nodes.target_of`) and the loader refuses a phone case whose idea does not name a phone app (M16 task 3). No criterion changed.
- 7 December: frozen with `factory eval c freeze`, sha256 42739df97dad8b3248d0eec5111cd65e933abcf2ef3b9137dae758696c6d7511 (`evals/cf/cases.lock`). A change after this is a version 3 with its own baseline.
