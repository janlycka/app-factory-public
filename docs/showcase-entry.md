# Showcase entry (draft for Jan)

A draft. Jan edits it before it goes up. The picture is his photo of the phone beside the
screen; the recording is one run from spoken idea to finished app
([demo-script.md](demo-script.md), appendix C).

---

## App Factory

**Say an idea into your phone. Get a small app on your computer, built to rules you approved.**

I say an idea into my phone. The engine on my computer turns it into a short plan and
two or three rough layouts. I approve one. Nothing is built before that. Then a coding
agent builds the app in its own folder, code checks it, and a reviewer compares it with my
rules. Problems go back to the builder, at most twice. I see every step on screen, and I
approve the result before anything leaves the machine.

When I correct a result, I say why. The reason becomes a proposed rule. Once I approve it,
every later app is checked against it, as its own step. A run is saved after every step:
if the computer crashes, I press Resume and it goes on from where it stopped, without
paying twice for finished work.

I measured it against a plain agent loop with the same model, on small test sets I froze
before the first run. It does not build better. It builds with control. The builder's
"I am done" is never taken on its word: code checks, and code decides.

## The numbers

- **A false "done" refused.** Three tasks no page can pass, three runs each. App Factory
  accepted a false "done" **0 of 9** times. The plain loop accepted it **9 of 9** times.
- **A gap found and fixed.** At first App Factory finished fewer builds than the plain
  loop: **78% against 89%**. The cause: its own plan could contradict one of its checks.
  One sentence in the builder's instructions changed ("the checks win"). Nothing broke,
  and both now finish **100%**.
- **The review against a pasted list of rules.** 46 test apps. With Claude Haiku 5.5 the
  review got **61%** of cases right, the same rules pasted into a prompt **7%**. With
  Gemini 3.8 Flash: **96% against 87%**. The model matters more than the stage; the stage
  still comes first with both.

## What it does not do

- It builds small web tools, and Android apps through an outside builder. No iPhone, no app stores.
- It costs more tokens than a plain agent: about 1.7 times with a weaker builder model,
  about 5 times with a stronger one.
- It does not guess what you only discover when you see the app. That is what the layouts
  and your corrections are for.
- The review only catches what a rule covers.
- It is made for one person on one computer. It never publishes anything by itself.

It is a Jeep, not a sports car. It is plain, it gets through, and it tells you when it is
stuck.

<!-- Sources, all in docs/evals/regression.md (checked 12 December):
- 0 of 9 / 9 of 9: "Evaluation C version 2", guard-case table, sets 20261206-1336-full-5895eac9
  (claude-opus) and 20261206-1544-full-5895eac9 (claude-haiku); held in 20261207-0951.
- 78% / 89%: C v2 rows 20261206-1544-full-5895eac9, completion 0.78 / 0.89.
- 100% both: "Round 1 (prompt change, M15)", rows 20261207-0951-full-5895eac9, completion
  1.00 / 1.00, broken 0 in both arms.
- 61% / 7%: Evaluation B OpenRouter rows 20261205-1650-full-3d89c162, pass rate 0.61 / 0.07.
- 96% / 87%: Evaluation B round c rows 20261206-2329-full-3d89c162, pass rate 0.96 / 0.87.
- 1.7 times: 20261207-0951, tokens per complete run 94591.17 / 56317.28 (claude-haiku, 7 Dec).
- 5 times: 20261211-0439-full-5895eac9, 93012.06 / 17952.88 (claude-opus, 11 Dec).
-->
