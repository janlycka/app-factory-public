# M17 live check: the phone app on Jan's phone (8 December)

Criteria L1 to L3 of `docs/milestones/M17.criteria.md`. Phone: Samsung Galaxy Z Flip6
(SM-F741B), over Wi-Fi debugging. App built from main (`flutter build apk --release`),
installed with `adb install -r` at 0a372c2 and reinstalled at ddfa064 (the new icon; same
code), settings kept. Engine: `FACTORY_MODE=live`, its model server from `.env` (Jan's
local server; the engine read it, nobody printed it). No paid call. Ideas repository: a new
private `someone/test-ideas` with a README. No idea's text is quoted here, only ids and
titles.

## L1: one idea arrives as a run (passed)

- **Setup on the phone.** On first start the app opened on "Set up App Factory". Jan
  entered the repository and a fine-grained token (Contents read and write, that
  repository only), Check, "Set up this repository", and a model (own server,
  `anthropic/claude-haiku-5.5`).
- **Check with a read-only token says it cannot write.** Jan set the token's Contents
  permission to read-only on GitHub and pressed Check: "cannot write" (about 13:53 UTC).
  He set it back to read and write; Check passed again, and the app sent again.
- **The engine's token.** `FACTORY_IDEAS_REPO=someone/test-ideas`, `GITHUB_TOKEN`,
  `FACTORY_IDEAS_SINCE=idea-000`. *Deviation:* the engine used the same token as the
  phone, so it could write, where L1 asks for the engine's own read-only token. The
  engine only reads (it polled fine while the token was read-only, 13:51:58). A second,
  read-only token for `.env` is left to Jan.
- **idea-001** (title "Text Chunker", `personal/text-chunker.md`): pulled 12:35:56 UTC,
  started by hand (`factory ideas start`, autostart was still off) 12:36:09 as
  `r-20261208-e9e3fc`, which waited at the spec approval at 12:36:43.
- **idea-002** (title "QR Keeper", `personal/qr-keeper.md`), with
  `FACTORY_IDEAS_AUTOSTART=1` and `factory serve` polling every 60 s: sent from the phone
  at 13:56, pulled at 13:56:40 UTC and started by the engine (`started_by` auto) as
  `r-20261208-678402`; shape took 17.3 s; waiting at the spec approval at 13:57:09, about
  one minute after sending (two allowed). Shape asked one question and proposed criteria.
- **Commit:** the engine read `main` at `586bcc3c197fd732a58fb62ab9a1d9871fbcb270` (the
  commit holding both ideas).

## L2: things only seen on the phone (passed, one point unrecalled)

- **First start:** the setup page came first and the questions came at start-up; Jan:
  "it asked me at startup and worked fine".
- **Readable on the Flip:** yes (Jan). The screenshots show the rows in full width and
  nothing under the navigation bar; the + button is clear of it.
- **The keyboard after Send:** Jan does not recall; he noticed nothing annoying.
- **Screenshots** (the server address and the idea's text blurred):
  [settings](../screens/M17/l2-settings.png), [home](../screens/M17/l2-home.png).
- **The microphone.** The first dictation said "The microphone gave only silence. Is
  another app or a Bluetooth headset using it?" Jan was in a Discord call, which holds
  the microphone; Android gives other apps zeros. The message was right; not a bug.
- **For the design pass (L15):** the house style (7 Dec) wants Settings as a list of
  categories, each opening its own page. The phone's Settings is one long page
  (Ideas repository, AI, Dictation).

## L3: a feature for a delivered app (not run)

A "should". Neither run has been delivered as an app yet; both wait at the spec approval.

## The icon

Jan chose an App Factory icon during the check (ADR-020 A2's alternative):
`icon_2026-12-08.png`, on the phone's launcher and the desktop window.
