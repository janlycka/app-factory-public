# Phone apps (Flutter)

App Factory can build an Android phone app in Flutter instead of a small web page. This
page says how that works and what you need to set up once. The short version is in the
[README](../README.md#phone-apps-flutter).

**Status (M16, M18):** OpenCode built a gym tracker that passed its checks on the factory
emulator. A later run built a phone app with `url_launcher` offline, and a separate install
test opened an app in the windowed factory emulator.
[M16 live check](spikes/M16-live-flutter.md), [M18 live checks](spikes/M18-live.md)

## How a phone app is asked for

Say "Flutter", "Android" or "phone app" in the idea, and App Factory plans an Android phone
app in Flutter instead of a web page. You confirm this when you approve the spec. To build
the other kind, start a new idea and say so: the checks were written for the kind the spec
was made for.

## What happens differently

- Only an outside builder (OpenCode or Claude Code) builds a phone app. The built-in
  builder is greyed out.
- Before the build, App Factory itself turns the spec's checks into Flutter widget tests,
  in a file the builder may not change. They must fail on an empty app first. A changed
  file is put back; a second change stops the run.
- Every Flutter command runs in a sandbox (bubblewrap). App Factory uses its own copy of
  Flutter and its own package caches, read-only for the build. Only `pub get` has the
  network; analyze, the tests and the build run offline. Your own Flutter, `~/.pub-cache`
  and `~/.gradle` are never used.
- The checks install the app only on the factory's own emulator, in airplane mode, and
  only while they run. The app's first screen is the screenshot the review sees.
- To try the app on a phone connected over USB or wireless debugging, or on a windowed
  emulator, choose the device and press **Install** under **Try it on a device** in the
  result approval or on the app's page. Each install is a recorded approval. A real phone
  gets an arm64 debug APK built offline on request.
  [ADR-021](decisions/ADR-021-try-read-dress.md)
- A phone-app run may take 90 minutes and cost $10 (`FACTORY_FLUTTER_MAX_SECONDS`,
  `FACTORY_FLUTTER_MAX_COST_USD`). Every check is a build, which takes minutes. Claude
  Code's cost is what its calls would cost on the API, not what you pay.

## What you need, once

- an outside builder: OpenCode or Claude Code ([outside builders](outside-builders.md));
- `bwrap` (bubblewrap), for example `sudo apt install bubblewrap`;
- Flutter 3.50 or later, and the Android SDK (`ANDROID_HOME`, or `~/Android/Sdk`) with the
  emulator;
- `/dev/kvm` that you can use;
- the emulator `factory-test`. App Factory never makes it. Make it with:

```bash
sdkmanager "system-images;android-36;google_apis;x86_64"
avdmanager create avd -n factory-test -k "system-images;android-36;google_apis;x86_64" -d pixel_7
```

- then, with the network on, from `engine/`: `uv run factory flutter setup`. It copies your
  Flutter into `data/flutter` and fills its caches. This takes about 10 minutes and 7 GB.
  It also warms url_launcher, share_plus, mobile_scanner, image_picker and sqflite, and an
  arm64 build for real phones.
- room on disk: each phone app's folder then holds 0.8 to 2 GB of build output.

The spec approval says what is still missing, and Approve stays off until it is there.

## What it does not do

App Factory builds Android debug APKs for testing. iPhone apps, release builds and store
publishing are outside its scope.
