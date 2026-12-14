# M16 live check L1: a gym tracker on the emulator (8 December)

Criterion L1 of `docs/milestones/M16.criteria.md`. Main at b275eed (all of M16 merged,
close-out fixes included). `FACTORY_MODE=live`, the engine's model server from `.env`
(Jan's local server, `claude-opus` / `claude-haiku`; the engine read it, nobody printed
it), OpenCode v2.4.5 pinned by the engine to that server. No paid call: every model call
was booked local at $0. Driven through the engine's command line (the desktop calls the
same API).

## Setup

`factory flutter setup --refresh`: 4 min 50 s; the ready list `sandbox`, `Flutter copy`,
`Android SDK`, `AVD`, `KVM` all ok; `ready.json` written.

## The run, r-20261208-2299a9

Idea: "A phone app to track my gym workout: I enter the exercise, the weight and the reps,
it lists the sets of today's workout and shows the total volume. A button clears the
workout."

A first try (r-20261208-b268b0, 01:19) stopped at once with `cap:retries`: three shape
calls each reached the 60 s deadline, as Jan's server was not answering. It worked after
Jan changed the server's account (its address changed too).

- **Spec approval.** Shape (18.4 s) proposed the target `flutter-android` from the idea's
  words, five phone criteria with widget keys (`exercise-field`, `weight-field`,
  `reps-field`, `add-set`, `set-row-`, `total-volume`, a confirm before Clear) and one
  question (keep the sets after closing the app? default no). The builders offered: the
  built-in one greyed with "The built-in builder builds web pages only.", OpenCode (the
  default) and Claude Code, each with its warning. Approved with OpenCode, all five
  criteria, the default answer.
- **Stages** (01:27:55 to 01:30:25, 2 min 30 s): plan 0.8 s; criteria tests (generated,
  red first in the artifacts folder) 7.3 s; build (one OpenCode invocation, probe) 56.9 s;
  checks 76.4 s; review 5.9 s. Cost $0 known, 0 unknown.
- **Checks, round 0, all passed:** pub-get 0.3 s; flutter-analyze 0.8 s (0 errors,
  0 warnings, 1 info); criteria c01 to c05 passed (3.1 s for the criteria file);
  flutter-test passed (no builder tests); flutter-build-debug 29.4 s; emulator-run 42.7 s
  (boot with `-gpu swiftshader_indirect -feature -Vulkan`, guard, airplane mode read back,
  install, start, a settled screenshot). No feedback lines, no fix round.
- **Protected files:** 0 restores; OpenCode did not touch the criteria tests.
- **Review:** the reviewer got the screenshot and the phone rules (demo-011 to demo-013
  offered); 0 findings.
- **Result:** the run waits at the result approval (left for Jan).

![The gym tracker on the emulator](../screens/M16/l1-gym-tracker.png)

The screenshot shows the app as built: "Today's workout", "Clear workout", fields for the
exercise, weight (kg) and reps, "Total volume: 0 kg" and an "Add set" button at the
bottom, in airplane mode (status bar). The weight and reps fields start filled with 20 and
10, a choice the spec did not make.

## The phone

Jan's phone was not plugged in during this run, so this run does not show that nothing is
addressed to it. The spike's phone check (7 December, `docs/spikes/M16-flutter-sandbox.md`
section 7, with the Galaxy Flip plugged in) showed it for the same server, home and
sandbox the engine now uses; the engine's guard reads the serial, both qemu properties and
the AVD name before any device-changing command (G1). To repeat with the phone plugged in
at the next live run.

## Result

L1 passes, except the phone part, which rests on the spike's check.
