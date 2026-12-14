# ADR-028: the document look is App Factory's house style; colours by state

Status: accepted, 11 December 2026 (Jan, M27).

1. **Everything reads like a document.** Pages, dialogs and cards take their type sizes,
   spacing, margins, sheets and widths only from `DocumentStyle` (`desktop/lib/ui/
   document_page.dart`): a title, headings, body text at one size, margins around a sheet.
   Dialogs are `DocumentDialog`s, as tall as their content. New screens follow it; a screen
   with its own sizes is a bug.
2. **One ribbon, one rail, always.** "App Factory │ page" in one text style; the side rail on
   every screen.
3. **Colours say the state**, in pastel, from `status_colors.dart` only: green done, blue
   needs you, yellow building, red stopped, grey retired (a rule) or another state (an app
   or a run; the legend says "other" there). A card shows its colour as a stripe
   and a tint; a tile as a dot.
4. **Lists are calm**: cards of one size per list, in as many columns as fit.
5. **A run shows its chart** on its own page, in the easy view too: the flow is the quickest
   way to see where a run is.
6. **A run is one page in two panes** (Part 2): its document on the left (status, chart,
   what happened, Details with Stages and Trace), the chosen view on the right, scrolling
   inside itself. The separate Details screen is retired, and the easy view shows it too:
   this replaces ADR-023's hidden Details door.
