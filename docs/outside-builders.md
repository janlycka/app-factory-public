# Outside builders: OpenCode and Claude Code

App Factory has its own small builder. You can also let an outside coding agent write the
code: OpenCode, or Claude Code on your own subscription. You pick the builder for each
idea, when you approve its spec. The short version is in the
[README](../README.md#three-ways-to-build).

## What changes

The built-in builder can only touch its own folder and run a fixed list of checks. An
outside builder brings its own tools, so those two hard rules (2 and 3) do not hold inside
it. App Factory checks its result, not its steps. You see this warning when you pick one.
[ADR-017](decisions/ADR-017-outside-builders.md) section 8 says rule by rule what still
holds.

## What App Factory still does around an outside builder

- It starts it in the app's folder, with none of App Factory's keys, and kills it at the
  run's time cap.
- Before each try, the folder must hold no links, hidden files or agent instruction files.
  After it, any the builder left are removed and listed.
- It tests the app after every try. The builder saying "done" is a claim; the tests
  decide. A fix round is a new try with the problems found.
- It records only totals: time, exit code, and the calls, tokens and cost the builder
  reports. A cost it does not report counts as unknown, at the worst case.
- When App Factory's own model server is local, it points OpenCode at that same server.
  Otherwise OpenCode uses its own setup, and App Factory cannot see where its calls go.

## Cost

- OpenCode is free. Its model calls cost money, unless the model runs on your own server.
- Claude Code runs on your own subscription. It reports what the calls would cost on the
  API. App Factory counts that against the run's cost cap, but it is not what you pay.

## What it can build

The built-in builder makes small web tools only. An outside builder can also make an
Android phone app: see [phone apps](phone-apps.md).

## Setting one up

- OpenCode: [`opencode.md`](opencode.md).
- Claude Code: install it and sign in as usual. The setup checklist in the desktop app
  says whether App Factory can find it.

## How well they did

See "Three ways to build" in the README and
[evaluation C](evals/regression.md) ("With OpenCode as the builder", "With Claude Code as
the builder").
