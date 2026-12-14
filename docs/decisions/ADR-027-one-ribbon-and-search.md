# ADR-027: one ribbon, search over apps and rules, fixed-width cards

Status: accepted, 11 December 2026 (Jan asked for it; M26).

## Decision

1. **One ribbon per screen**, owned by the shell: "App Factory │ <page>", the page's own
   controls, Refresh, the bell. Pages hand their controls to the ribbon; none has its own
   bar. Pushed screens use the same ribbon with a back arrow.
2. **Search is the engine's job.** Apps reuse the library's hybrid search (ADR-015: FTS5
   keywords fused with embeddings) and add a keyword match for apps the library does not
   hold; rules get the same over their own text, with vectors cached per rule text and model.
   Without an embedding model (M24) search is keyword only and says so. One embedding call
   per query at most, booked like every call.
3. **Fixed-width cards** in as many columns as fit, left-aligned, so the look does not change
   with the number of items. Apps can show as a list or a phone-like grid of icons.
4. **A rule opens in a dialog**, with the same functions as its former page.
5. **Every (i) to the right** of what it explains.
