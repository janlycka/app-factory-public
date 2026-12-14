# App Factory phone app

Record an idea by voice or text, let a model shape it into a name and a
pitch, and send it to App Factory's ideas repository on GitHub. For an
idea the factory built, send a fix or ask for a feature. The engine on the
computer reads the ideas repository and starts a run for each new idea
(`docs/decisions/ADR-007-ideas-intake.md`, `docs/decisions/ADR-020-phone-app.md`).

Dictation runs on the phone (Whisper small, a one-off download of about
377 MB); only the text goes to the model. Nothing about the repository,
the token or the model is built in: all of it is set on the setup page at
first start, or later in Settings.

## Setup notes

The same words as on the app's setup page:

1. Create a private repository on GitHub with a README.
2. Make a fine-grained token: only that repository, Contents read and write.
3. On the computer, before the first idea, set in the engine's .env FACTORY_IDEAS_REPO=<owner>/<name>, a read-only GITHUB_TOKEN for it, and FACTORY_IDEAS_SINCE=idea-000; or start the engine once after "Set up this repository" and before sending the first idea. Otherwise the first idea becomes the engine's starting point and is never pulled.
4. Install the app, open it, fill the three rows.

On first start the app opens on **Set up App Factory**, with three rows:

- **Ideas repository:** `owner/name`.
- **GitHub token:** a fine-grained token (it starts with `github_pat_`; a
  classic token is refused, because it reaches every repository).
  **Check** says whether the token reaches the repository and can write.
  When the repository has no `ideas.db` yet, **Set up this repository**
  commits an empty one on `main`.
- **Model for shaping:** OpenRouter (with its key), or an own server with
  an OpenAI-style API (`https://`, or `http://` on your own network; a key
  only if it needs one), and the model id. **Test connection** sends one
  small request and shows the server's own reason if it fails.

Then the app asks for the microphone, then offers the speech model, one at
a time. **Later** skips the setup page; home then says what is still
missing, and ideas can be kept as drafts until it is set.

The token and the model key stay in the phone's encrypted storage and are
never shown again. The model key is cleared when the server changes. The
app's data is excluded from cloud backup and device transfer.

## Build and test

```
flutter analyze
flutter test
flutter build apk --release --target-platform android-arm64
```

`just check` at the repository root runs `flutter analyze` and
`flutter test` here. The live tests skip themselves without their keys.
