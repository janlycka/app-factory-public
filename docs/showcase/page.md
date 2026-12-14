# App Factory

<!-- Text and pictures for the course showcase page. -->

**Say an idea into your phone. Get a small, checked app on your computer.**

![App Factory: the desktop Dashboard with the phone's New idea screen in front](../images/showcase.jpg)

## The problem

Coding agents are quick, but they forget. Each new app starts from zero, so I kept making
the same small corrections, app after app. And when an agent says "done", that is only
its own word. I wanted a helper that remembers what I care about and checks the work
before calling it finished.

## How it works

![Figure 1. One run of App Factory, seen from the user](figure-1-one-run.png)

- You speak an idea into the phone.
- You read a short plan, pick a rough layout and approve it. Nothing is built before that.
- A coding agent builds the app, within set limits on time and cost.
- Tests check the result, and a review holds it against your rules.
- You accept the app, or correct it. Your correction becomes a rule for every app after it.

## Why not just use a coding agent?

For one app, you should: it is quicker and cheaper. App Factory helps when you build many
small apps:

- It remembers your taste, through rules you have approved.
- It does not take "done" on trust. The tests decide.
- You stay in charge: two approvals per app, firm limits on cost, and nothing leaves your
  computer unless you say so.

## Does it work?

On small test sets of our own:

![Table 1. What the tests say](table-1-tests.png)

- On tasks that could not be finished, it accepted a false "done" 0 times out of 9. A
  plain agent loop accepted it 9 times out of 9.
- Stopped in the middle of a build, it picked up and finished 9 runs out of 9.
- It costs more: about 1.7 times the tokens of a plain agent loop. It does not build
  better apps; it builds them under control.

## Limits

- It makes small web tools, and Android apps through an outside builder. No iPhone apps,
  no app stores.
- The review only catches what your rules cover.
- It is made for one person on one computer, and the test sets are small.

## Built with

Claude Code, with Codex as a second reviewer. The engine is Python (LangGraph, FastAPI)
and runs on your own computer; the desktop and phone apps are Flutter. It works with any
OpenAI-compatible model provider, or your own model server.

![How App Factory fits together](architecture.png)

## Try it

The code is open source under the MIT licence: **[link to the repository]**. A scripted
mode lets you click through a whole run without a key or any cost. Try it, take it apart,
and shape it to the way you build. If you make something with it, I would love to hear.
