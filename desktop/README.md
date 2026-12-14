# App Factory desktop

The Linux desktop client of the engine's local API (ADR-002 section 10). It runs no agents.

    cd engine && uv run factory serve      # the engine on 127.0.0.1:8765
    just desktop-run                       # or: just desktop-build

The token is read from the settings field, `FACTORY_API_TOKEN`, `$FACTORY_DATA_DIR/api-token`
or `<repo>/data/api-token`; the address from `FACTORY_API_URL` (default
`http://127.0.0.1:8765`). `FACTORY_DESKTOP_LOG=1` logs every received event to stderr.

## First start and the two views

On a fresh install the desktop app opens on a **setup checklist**: a model answers, the
ideas repository can be read, the GitHub token works, the browser check runs, the phone
has sent an idea, and two optional rows (an outside builder, phone apps). Each red row says
what to do. It is always in Settings too.

The desktop starts in an **easy view** that shows decisions, not mechanics. "Show
everything (the full view)" in Settings adds the Runs list, the Details door (diagram,
sequence diagram, trace) and the model per stage.

## House style: the document look

Every screen, dialog and card in the desktop app reads like a document: a title, headings,
body text at one size and margins around a sheet, all taken from `DocumentStyle` in
[`lib/ui/document_page.dart`](lib/ui/document_page.dart). Dialogs are `DocumentDialog`s
([`document_dialog.dart`](lib/ui/document_dialog.dart)), as tall as their text. One ribbon
and the side rail show on every screen, and colours say the state. New screens follow it:
[ADR-028](../docs/decisions/ADR-028-document-house-style.md).
