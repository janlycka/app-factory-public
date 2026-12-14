# Install checklist: a second computer

For Jan's second computer. Each step says what to do, what you should see, and what to do
if you do not see it. Parts 1 to 5 need no key and cost nothing. Part 6 (the phone app)
needs a GitHub account and a model. Part 7 (phone apps built by the factory) is optional.

Tried on 12 December 2026 in a fresh clone with an empty home folder, on Ubuntu 24.04
(final pass 3.5): parts 2, 3 and 5 were run as written; part 4's desktop app was built
but not opened; part 6's APK was built but not installed; the live parts of 6 and part 7
were not run. What it found is fixed in the README; the notes below say where a fresh
computer can still differ.

## 1. Check what the computer has

Run each line. Each should print a version.

```bash
git --version
uv --version
python3 --version       # not needed: uv fetches Python 3.12 if it is missing
```

- **No uv:** install it from [docs.astral.sh/uv](https://docs.astral.sh/uv/), then open a
  new terminal so it is on `PATH`.
- For the desktop app (part 4) you also need Flutter 3.50 or later and the Linux desktop
  tools. `flutter doctor` should show a green "Linux toolchain" row. If it does not:
  `sudo apt install clang cmake ninja-build pkg-config libgtk-3-dev`.
- Room on disk: about 2 GB for parts 1 to 5, 7 GB more for part 7.

## 2. Clone and set up the engine

```bash
git clone <the repository> app-factory
cd app-factory/engine
uv sync
uv run playwright install chromium
```

**You should see:** `uv sync` ends with a list of `+ package==version` lines; Playwright
ends with "Chrome Headless Shell ... downloaded".

**If not:**
- `uv sync` cannot find Python 3.12: run `uv python install 3.12`, then `uv sync` again.
- Later, the checks say Chromium will not start (missing system libraries on a fresh
  Ubuntu): run `uv run playwright install-deps chromium` (it asks for your password).

Do not copy `.env` or `data/` from the first computer. Start clean; part 6 makes a new
`.env`.

## 3. A first run, without a key

Still in `engine/`:

```bash
uv run factory run "a todo app" --auto-approve
```

**You should see**, after about 10 seconds:

```
[scripted] run r-<date>-<id>: started (scenario happy)
[scripted] run r-<date>-<id>: status delivered
```

The app is in the top folder: `../data/workspaces/<run id>/index.html`, with a
`README.md` beside it. Open the HTML file in a browser.

Then the same with the two stops answered by hand:

```bash
uv run factory run "a todo app"            # ends: waiting for spec approval
uv run factory show <run id>               # the steps, cost 0.0000 USD, a question
uv run factory answer <run id> spec --approve
uv run factory answer <run id> result --correct "Add a heading" --reason "No title"
```

**You should see:** `waiting for spec approval`, then `waiting for result approval`, then
`status delivered`. `factory runs` lists every run.

**If not:**
- It says `live` or asks for a key: a `.env` is in the top folder. Run with
  `FACTORY_MODE=scripted` in front, or move the `.env` away for now.
- A run stops with a check error about the browser: see part 2, `install-deps`.

## 4. The desktop app

Two terminals, each from the top folder:

```bash
cd engine && uv run factory serve       # terminal 1
cd desktop && flutter run -d linux      # terminal 2
```

**You should see:** terminal 1 prints `serving the local API on 127.0.0.1:8765`. The
desktop app opens on a setup checklist. In scripted mode, without a `.env`:

| Row | Expected now |
| --- | --- |
| A model answers | red: "Add FACTORY_MODE=live to .env" (part 6) |
| The ideas repository can be read | red (part 6) |
| The GitHub token works | not checked yet |
| The browser check runs | green |
| The phone has sent an idea | red (part 6) |
| An outside builder was found | optional; green only if `opencode` or `claude` is on `PATH` |
| Phone apps can be built | optional (part 7) |

You can already click through a scripted run: New idea, approve the spec, approve the
result.

**If not:**
- `flutter run` says no Linux device or a missing compiler: see part 1, the apt line.
- The app says it cannot reach the engine: terminal 1 must still be running. If port 8765
  is taken on this computer, start the engine with `uv run factory serve --port 8799` and
  the app with `FACTORY_API_URL=http://127.0.0.1:8799 flutter run -d linux`.
- The app finds no token: start it from inside this clone (it reads `data/api-token` of
  the clone it is in), and start the engine first.

To keep a built copy instead of `flutter run`: `flutter build linux`; the app is then
`desktop/build/linux/x64/release/bundle/app_factory_desktop`.

For its icon in the dock and the app list (without it Ubuntu shows a plain gear), add a
launcher named after the app's Linux id, from the top folder of the clone:

```bash
B=$PWD/desktop/build/linux/x64/release/bundle
cat > ~/.local/share/applications/dev.appfactory.desktop.desktop <<EOF
[Desktop Entry]
Type=Application
Name=App Factory
Comment=Turns a spoken idea into a built app
Exec=$B/app_factory_desktop
Path=$B
Icon=$B/data/flutter_assets/assets/icon.png
StartupWMClass=app_factory_desktop
Terminal=false
Categories=Development;
EOF
```

The launcher starts the app only; start the engine first, as in terminal 1.

## 5. The tests (optional)

From the top folder:

```bash
export PATH=$PWD/engine/.venv/bin:$PATH
just test        # engine tests, about 20 minutes
just check       # everything, about half an hour, needs Flutter
```

**You should see:** pytest ends with about 3,570 `passed`, 1 `skipped` and no `failed`. `just check` ends without an
error line.

**If not:** note the first failing test's name and the last lines of its output. Live
tests skip themselves without keys; a skip is not a failure.

## 6. Live mode and the phone app

This part needs a model (your own server or an OpenRouter key) and a GitHub account.

**The engine's `.env`.** In the top folder: `cp .env.example .env`, then set
`FACTORY_MODE=live`, the model server and models (README, "For real"; your own server:
[`local-model-setup.md`](local-model-setup.md)), and the ideas lines:

```bash
FACTORY_IDEAS_REPO=<owner>/<name>
GITHUB_TOKEN=<a fine-grained token: that repository only, Contents read-only>
FACTORY_IDEAS_SINCE=idea-000
```

Use the same ideas repository as on the first computer, or a new private one with a
README. Restart the engine.

**You should see:** in the desktop's setup checklist, "A model answers", "The ideas
repository can be read" and "The GitHub token works" turn green. **If not:** each red row
says what is missing. A model row that stays red: Settings, Connection, "Test the
connection" shows the server's own reason.

**The phone app** is in `phone/`. Build it (needs the Android SDK; see part 7's first
lines, without the emulator):

```bash
cd phone
flutter build apk --release --target-platform android-arm64
```

**You should see:** `Built build/app/outputs/flutter-apk/app-release.apk`. The first build
downloads Gradle and takes several minutes. Install it with `adb install -r` on the phone
(USB or wireless debugging), or copy the file to the phone. If the phone already has App
Factory's phone app from the first computer, keep it: it does not depend on the computer.

The APK is signed with this computer's debug key (`~/.android/debug.keystore`), and each
computer makes its own. So an APK from the second computer will not install over one from
the first: `adb` says `INSTALL_FAILED_UPDATE_INCOMPATIBLE`. Either keep the installed app,
or copy `~/.android/debug.keystore` from the first computer before building. Uninstalling
the old app works too, but deletes its settings and drafts.

On the phone, at first start, "Set up App Factory" asks for three things:
- **Ideas repository:** `owner/name`, the same as in `.env`.
- **GitHub token:** a second fine-grained token, that repository only, Contents read
  **and write**. If the repository has no `ideas.db`, press "Set up this repository".
- **Model for shaping:** OpenRouter with its key, or your own server, and a model id.
  "Test connection" must answer.

Then send one idea from the phone.

**You should see:** within a minute (`FACTORY_IDEAS_POLL_SECONDS`, 60 by default) the idea
appears in the desktop app, and "The phone has sent an idea" turns green.

**If not:**
- The phone's "Check" fails: the token is not fine-grained, or lacks write access, or is
  for another repository.
- The idea never arrives: the engine was started after the first idea and took it as its
  starting point. Check `FACTORY_IDEAS_SINCE=idea-000` in `.env`, restart, send another.
- The ideas row is red: `GITHUB_TOKEN` in `.env` does not reach that repository.

## 7. Optional: phone apps built by the factory

Only if the factory itself should build Android apps. Everything is in
[`phone-apps.md`](phone-apps.md); the short version:

1. An outside builder: OpenCode or Claude Code ([`outside-builders.md`](outside-builders.md),
   [`opencode.md`](opencode.md)).
2. `sudo apt install bubblewrap`. Check: `bwrap --version`.
3. The Android SDK with the emulator, under `~/Android/Sdk` or `ANDROID_HOME`. Accept the
   licences: `flutter doctor --android-licenses`.
4. `/dev/kvm` you can use. Check: `ls -l /dev/kvm` and that you are in its group
   (`groups` lists `kvm`). If not: `sudo usermod -aG kvm $USER`, then log out and in.
5. The emulator `factory-test` (App Factory never makes it):

   ```bash
   sdkmanager "system-images;android-36;google_apis;x86_64"
   avdmanager create avd -n factory-test -k "system-images;android-36;google_apis;x86_64" -d pixel_7
   ```

6. With the network on, from `engine/`: `uv run factory flutter setup`. About 10 minutes
   and 7 GB.

**You should see:** the setup ends without an error, and the desktop's "Phone apps can be
built" row turns green.

**If not:** the row says what is missing. A spec for a phone app also lists it, and its
Approve stays off until it is there.
