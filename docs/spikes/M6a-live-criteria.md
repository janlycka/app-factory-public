# M6a G10: live criteria on Jan's server (5 December, night)

One live `web-small` run with criteria, on the server in `.env` (`custom`, local,
`claude-opus` builder, `claude-haiku` light; booked at $0). Started by the planner with
Jan's permission for unattended live runs on his own server; the spec approval was given
by a script (`by: agent-g10`) keeping every proposed criterion and no override.

- **Run:** `r-20261204-e4a707`, left waiting at the result approval so Jan can open it in
  the desktop. 163 s from start to the result approval, $0 known, 0 unknown calls.
- **Idea:** a shopping list: type an item, Enter or Add puts it on the list, tick items
  off, the list survives a reload.
- **Shape proposed six criteria, none dropped:** Enter adds a row; Add adds and clears;
  blank input adds nothing; a ticked item stays ticked after reload; items survive a
  reload; a visible `h1`. Selectors were plain CSS (`#item-input`, `#add-button`,
  `ul li input[type=checkbox]:checked`); two used `reload`.
- **Build:** four steps, one attempt. Step 1 wrote `index.html` and ran `page-opens`,
  `console-clean`, `has-content` and `criteria`: **11 of 11** at the first probe (five fixed
  checks + six criteria). Step 2 read the file, step 3 rewrote it (still 11 of 11), step 4
  claimed done: the done check's probe passed, the claim was accepted. No guard signal, no
  refused claim.
- **Checks stage:** all items passed (fixed and criteria). **Review:** no finding, so no
  fix round.
- **Events:** three `build_progress` (steps 1, 3, 4), all 11 of 11.

**Reading.** The whole M6a path works live: shape writes checkable criteria from a spoken
idea, the builder sees them (the `<criteria>` block from review finding 1) and matches
their selectors, the probe and the done check run in the real browser. One easy idea is
not evidence about harder ones; evaluation C measures that.
