# ADR-033: a delivered app marks its idea done in the ideas repo

Date: 14 December 2026. Status: accepted (Jan chose option 1, 14 December: "the factory
should mark the idea done in ideas.db, like in 1, do as you suggest"). Milestone M56
(`docs/milestones/M56.criteria.md`). Amends ADR-007 sections 1 and 7 and ADR-013 section 4
("the engine only reads the ideas repository"), narrowly.

## Context

An idea from the phone becomes a run (ADR-007); the run delivers the app into its local
workspace. The idea in `ideas.db` stayed `pending`, so Jan's catalogue, the phone and
`/start-idea` kept listing a built app as open, and its icon never reached the catalogue.
Until now the engine only read the ideas repository: `GitHubIdeasSource` issues GET
requests only, and `.env.example` asks for a read-only token.

## Decision

**What is written.** One commit on `main` of the configured ideas repository
(`FACTORY_IDEAS_REPO`), holding exactly two files:

- `ideas.db` with only the idea's row changed: `status` set to `done`, and `updated_on` set
  to the day (local date, `YYYY-MM-DD`) when the table has that column. Every other row and
  column is byte-for-byte what it was at the head that was read. The row is the one whose
  id, normalised as the intake reads it (`idea-2` is `idea-002`), is the recorded idea id
  and whose `path` is the spec path recorded at intake (when the table has a `path`
  column); exactly one row must match, and it is updated under the id it is stored with.
- `icons/<idea-id>.png`: the app's newest drawn icon (`<artifacts>/<run>/icon/icon.png`,
  over the app's runs newest first). It is read as the icon route reads it
  (`api.read_icon`: each part opened with `O_NOFOLLOW`, no hard link, at most 4 MB), must
  be a PNG the icon stage would take (`icons.png_problem`), and must be the very bytes the
  icon stage recorded (`icon.json`: `drawn`, and its `sha256`). Anything else is not sent:
  a run without such an icon (a web app) writes `ideas.db` alone.

The commit message is fixed: `<idea-id>: done`, a blank line, `From App Factory, run
<run-id>.` No idea, spec or builder text is in it. When the idea is already `done`,
`ideas.db` is left as it is (its `updated_on` too, whatever day it was marked); with the
same icon the tree does not change and nothing is committed (recorded as done).

**Which idea.** The repository and the idea id come from the run's recorded intake only:
the `ideas_in` row that started the run (`source` `github:owner/name`, `idea_id`). The run
is asked only when that source is the configured repository and the id is `idea-NNN`. No
text from the idea, the spec, the workspace or the builder can name another repository,
idea or path (hard rule 6). A folder source (`FACTORY_IDEAS_DIR`, the scripted demo) is
never written.

**The approval (hard rule 1).** Its own question, not folded into the result approval:
"Mark the idea done in the ideas repo". It is asked after delivery, once per run (table
`mark_done`, created when missing, no new schema version; states `asked`, `writing`, `done`,
`failed`, `declined`). It lives outside
the graph, like `publish` and `install` (ADR-021): the run is `delivered` before it is
asked and stays `delivered` whatever the answer. Approve records an approval of kind
`mark_done` for `<source>#<idea-id>` and then writes; `mark_done.require_approval` refuses
the write without it (switch-off `off_mark_done`). Decline (the desktop's "Not now")
records the decision, closes the question and writes nothing; it is not asked again. The
decision, its approval row and its `approval_given` event are recorded in the same
transaction that claims the question (`Record.claim_mark_done`), and the write starts only
after that commits: an answer refused because another got there first leaves nothing
recorded. A failed write leaves the question open (`failed`, with its reason), so it can
be approved again. A `writing` row older than three minutes (a process that died
mid-write) counts as failed. Each write owns its `writing` row by an attempt id (column
`attempt`): a write whose row was taken over as stale cannot record its end over the
attempt that took it over.

**Where it is shown.** As an outstanding item of kind `mark_done` (`GET /outstanding`, the
app's items): the desktop's To do lists, the bell and the app's page show it like the other
items, and it opens a dialog with Approve / Not now. The dialog offers them only after the
state has loaded and shows an open question naming the idea id and the repo; a state that
did not load offers Reload and Close. The run's page shows the result in one
line. `GET /runs/{id}/mark-done` gives the state; `POST /runs/{id}/mark-done` with
`{"decision": "approve" | "decline"}` answers it (409 with a fixed reason when it cannot be
answered).

**Runs delivered before M56** (Speedometer's) have no question recorded. The app's page
(only there, not the dashboard) offers the same item for each such run that came from the
configured repository; answering it once records it like any other.

**The write.** `mark_done.publish_mark_done` is the one entry point: a 60-second
wall-clock deadline over both attempts, and one retry when `main` moved. Each request runs
under `models.call_with_deadline` with what is left (an absolute bound; httpx's own
timeouts are per phase and per chunk), and that is also its httpx timeout (at most 20 s). The writer
(`GitHubIdeasWriter`) uses GitHub's git data API, the same steps as Idea to Repo's own
writes (`docs/ideas-db.md` there; the protocol is followed, no code is copied):
`GET git/ref/heads/main`, `GET git/commits/<head>`, `GET contents/ideas.db?ref=<head>`
(raw, streamed, at most 20 MB), the change with SQLite on a temporary copy,
`POST git/blobs` (each file), `POST git/trees` on the head's tree, `POST git/commits` with
the head as its only parent (its sha is recorded on the `writing` row before `main` is
moved), `GET git/ref/heads/main` again, and `PATCH git/refs/heads/main` with
`force: false` only when `main` is still the head that was read. `main` moved since (on, or
back) is a conflict: the retry reads `ideas.db` again on the new head, so a row the
Dreamer or the phone added meanwhile is kept.

GitHub's `force: false` refuses only an update that is not a fast-forward: a `main` moved
back to an ancestor of the head that was read (a commit removed) would be moved forward
again by our commit, bringing the removed commit back. The second read narrows that to
the time between it and the `PATCH`; it does not close it. GraphQL's
`createCommitOnBranch` with `expectedHeadOid` would close it (the same host, through the
same client), but it is a second protocol for one write and is left for later.

The `PATCH` keeps 10 seconds of the deadline back. When its reply is lost (a timeout, a
transport error) or refused (409, 422, 5xx), `main` is read again: our commit there is
success; another head is a conflict (retried); the same head keeps the failure. When that
read fails too, the failure says "not confirmed" and the recorded commit shows what may
have landed. The contents API was not used: it makes one commit per file, and the
criteria ask for one commit.

`ideas.db` is changed with the same guards as the reads (ADR-007 F1): `trusted_schema=OFF`,
the step budget and the 10-second limit; `ideas` must be one plain table; a file holding
any trigger is refused (an `UPDATE` would run it); exactly one row must match. The change
is `UPDATE OR ABORT` (a constraint's `ON CONFLICT REPLACE` could otherwise delete another
row) and the table's row count must be the same after it.

**The token (hard rule 9).** The same `GITHUB_TOKEN`, read from the env file only, sent
only to `https://api.github.com` through `ideas.github_client` (the host guard of
`off_rule9_github_host`). It now needs **Contents: read and write** on the ideas repository
alone; `.env.example` says so. It is never in a workspace or a child's environment
(`config.child_env`, ADR-007 section 7).

## What stays forbidden

- Any other write to the ideas repository: no spec file, no `bugs` row, no other column or
  idea, no branch other than `main`, never a forced ref update, never a delete.
- Writing without the run's own `mark_done` approval, or for a run whose recorded source is
  not the configured repository.
- Taking the repository, idea id, path or message from idea, spec, file or builder text.
- Marking from the phone, or automatically after delivery (no approval by default).

## Consequences

- Jan's catalogue shows the built app as done with its icon, one approval per app.
- The token needs write access to the ideas repository: a leaked token could change it.
  It stays scoped to that one repository.
- A new outstanding kind; an older desktop shows it and cannot open it ("Update it").
- A new table `mark_done` without a schema version bump (still 8): an older engine opens
  the same record and ignores the table. Its `attempt` column is added when missing.
- A rewind of `main` in the moment between the second read and the `PATCH` can still be
  undone (see The write).
