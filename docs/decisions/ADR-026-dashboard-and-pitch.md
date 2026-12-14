# ADR-026: a dashboard with outstanding items, and a pitch per app

Status: accepted, 11 December 2026 (Jan asked for it; M23).

## Context

On the first live run from the phone, Jan needed several clicks to reach the spec
approval, and nothing told him it was waiting. He asked for a dashboard, actions where the
app is, notifications, no navigation animations, and a Pitch button that makes a PDF like
his `/pitch` skill.

## Decision

1. **The engine says what is outstanding.** One list (`GET /outstanding`) built from the
   record: approvals waiting, resumable stopped runs, phone requests, proposed rules, an
   unopened pitch, red setup rows. Each item has a fixed title set by code and points to
   one page. The dashboard, the bell, the Apps list and the app page all show the same
   items, so one click reaches each.
2. **System notifications through `notify-send`** when it is installed, for items new in
   this session; no new dependency, and a setting to turn them off.
3. **The pitch is the skill's brief inside the engine, not the skill.** The engine gathers
   the facts itself and gives them to the builder-slot model as data; the model returns two
   SVGs and gets no tools. One revise call sees the PNG previews when the model takes
   images (the skill's "look and iterate"). Caps on calls, time and cost, as for a run.
4. **Model SVG is cleaned by a fixed allow-list** before rendering (rule 6): no scripts,
   foreign objects, images, links or outside `url(...)`. Rendering is offline in the
   engine's Playwright Chromium (already a dependency), so no cairosvg or pypdf.
5. **The pitch is committed into the app's repository** under `docs/pitch/` as an
   `App Factory pitch` commit, which a follow-up accepts as its head. Nothing is pushed:
   it reaches GitHub with the app's next approved push (rule 1, brief section 4 step 11).
6. **Share on Linux without a package:** copy the PDF to the clipboard as a file
   (`wl-copy` or `xclip` with `text/uri-list`), or show it in the file manager
   (`xdg-open`). Download writes to `~/Downloads` and never overwrites.

## Consequences

One more paid call path (the pitch), capped and booked. Follow-ups accept a second kind of
engine commit. The desktop's first screen changes from Apps to the dashboard.
