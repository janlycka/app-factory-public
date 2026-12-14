# ADR-021: Try a built phone app, read its result, dress it with an icon

- **Status:** accepted, 8 December, after review (a fresh reviewer, 17 findings, all
  folded in below). Criteria: `docs/milestones/M18.criteria.md`.
- **Ledger:** L15 (one interface pass after real use). Jan built QR Keeper with the
  factory on 8 December and asked, in this order (his words in quotes):
  1. "the option to test it out on my phone if I wished so … install via adb or wireless
     debugging or emulator (useful for online demo)";
  2. the result approval "must look much nicer - like the print preview in obsidian,
     respecting all the markup … a maximum width to read like a blog or a pdf";
  3. packages with Android code (camera, opening links, share) usable by phone apps
     (planner's option (a), "proceed with everything");
  4. an icon for every built app, "in a similar fashion like we already do", "not
     codex-dependent": "use the selected model we use to build the app as a default model
     and show what it offers as image models, of which the user could select. If
     available, gpt models should be the default."
  Items 3 and 4 go beyond L15 ("an interface pass") and brief section 13; Jan asked for
  them, so they are built, and the scope note is question 105 in `docs/questions-for-jan.md`.
- **Builds on:** ADR-019 (the `flutter-android` target: sandbox, the factory's Flutter
  copy, the emulator guard, `ready.json`), ADR-017 (outside builders), ADR-004 (model
  settings, the local API), ADR-018 (the result approval), ADR-002 (the graph, the
  publish approval). All hold unless this ADR says otherwise. **Amends ADR-002** (a node
  `icon`, section 4) and **widens ADR-019 section 8.1** (the windowed emulator's
  environment, section 1).
- **Read on this machine (8 December):** Jan's model server lists 11 models at
  `GET <base>/models`, each with `architecture.output_modalities`; two give `image`:
  `openai/gpt-image-2` and `x-ai/grok-imagine-image`. The builder's summary is cut at
  `builder.SUMMARY_CHARS` (2000), which cut QR Keeper's report mid-sentence. The factory's
  `adb` server runs with `ADB_USB=0` and `ADB_MDNS=0`, port 5137; Jan's own `adb` is
  `~/Android/Sdk/platform-tools/adb`, server 5037. Setup warms `shared_preferences` and
  `path_provider` only (`flutter_env.WARM_PACKAGES`), and the builder is told that no other
  package with Android code can be built. Every factory app has the application id
  `dev.appfactory.factory_app` (ADR-019 A6).

## 1. Try it: install a built app on a device (Jan's item 1)

**What:** on the result approval, and on an app's page after delivery, a section "Try it
on a device" lists the devices that can take the app now and installs it on the one Jan
picks. Nothing is installed unless he presses Install.

**Install is an approval (hard rule 1).** The app leaves the factory's sandbox for a
device, so install follows the publish pattern (ADR-002 section 8): the route records an
approval of kind `install` (by, device hash, APK sha256) before anything runs, and
`devices.install` calls `runner.require_install_approval(record, run_id, device_hash,
apk_sha256)`, which refuses without a matching approval. Switch-off plugin:
`engine/tests/off_rule1_install.py`, target `engine/tests/test_rule1_install.py`.

**Devices** (`GET /devices`, read-only, refreshed on demand):

- **The factory's emulator** `factory-test` (serial `emulator-5584`), when setup's ready
  list is green.
- **Devices of the user's own `adb`** (USB or wireless debugging). The engine runs the
  `adb` of the user's Android SDK (`$ANDROID_HOME/platform-tools/adb`, else `adb` on
  `PATH`), resolved to an absolute path and refused if `path_refusal` refuses it. Its
  environment is an allow-list: the real `HOME`, a fixed `PATH`, `LANG`, and
  `ANDROID_ADB_SERVER_PORT` unset; no key variables (an `adb` server it starts lives on
  with that environment). It never uses the factory's server (port 5137, `adb-home`), so
  it never claims a phone. Listed with model name, kind (usb, wifi, emulator) and state.
  A serial must match `^[A-Za-z0-9._:-]+$` and not start with `-`; anything else is left
  out. Wi-Fi kinds: `host:port` and the mDNS names `adb-…._adb-tls-connect._tcp`.
  `emulator-5584` seen by the user's server is left out (it is the factory's; an install
  there in the middle of a check would break the check).
- **Connect over Wi-Fi** (`POST /devices/connect`, `{host, port}`): `adb connect
  host:port`. The host must be an IPv4 dotted quad in 10/8, 172.16/12 or 192.168/16; the
  port 1 to 65535. Names, `localhost`, 127/8, public addresses and IPv6 are refused
  before `adb` runs. Pairing codes are not handled (the phone's "Pair device with pairing
  code" step is done once in a terminal; the page says so).

**The APK:**

- The emulator gets the x86_64 debug APK the checks built. A phone gets an **arm64 debug
  APK** built on request in the ADR-019 sandbox, offline (`--target-platform
  android-arm64`, no network). The argv and the sandbox call live in `devices.py`.
- Each APK is copied into the run's artifacts right after its build
  (`apk-x86_64.apk`, `apk-arm64.apk`), with its sha256 in the record; install reads only
  that copy (a regular file, no link, sha256 checked again). The arm64 build would
  otherwise overwrite the checks' APK at `flutter_device.APK`.
- For a delivered app the build is refused unless the app folder's `HEAD` is the run's
  delivered commit and the tree is clean ("the app changed since delivery").
- Setup gains a ready item "arm64 warmed". Without it a phone install answers "run
  factory flutter setup --refresh first".

**Install** (`POST /runs/{id}/install`, `{device, replace}`):

- `device` must be a serial from the last listing; no other string reaches `adb`.
- Allowed when the run waits at the result approval or is delivered, and only for target
  `flutter-android`. Refusals come before any `adb` or Flutter command.
- **One application id (B7, superseded by ADR-029).** Every factory app is `dev.appfactory.factory_app`, so a
  second app replaces the first on a device, data included. The engine remembers, from
  the `install` events, which run was last installed on each device hash. If it is a
  different app, install answers "This replaces <title> on this device (all factory apps
  share one id). Press Install again to replace it." and goes on only with `replace:
  true`.
- Then `adb -s <serial> install -r <apk>` and `adb -s <serial> shell monkey -p
  dev.appfactory.factory_app -c android.intent.category.LAUNCHER 1`. Fixed argv (hard
  rule 3).
- The result: ok, or a fixed reason ("device unauthorized: allow USB debugging on the
  phone", "device not found", "install failed: <first adb line>", "build failed",
  "emulator busy").
- Recorded: an event `install` with the device kind, the model name, the APK's sha256,
  the device's sha256 (never a phone's serial) and the outcome.

**The demo emulator:**

- Installing on `factory-test` starts it **with a window**: the start adds exactly
  `DISPLAY`, `WAYLAND_DISPLAY`, `XDG_RUNTIME_DIR` and `XAUTHORITY` to `device_env`'s
  allow-list (this widens ADR-019 section 8.1, for the demo start only; the check start
  keeps `-no-window` and its environment).
- Airplane mode, which the check turns on, is turned off for the demo, so an online demo
  works.
- The demo session writes its progress file and its process-group mark like a check
  session, but is not in `_SESSIONS` and not stopped by `atexit`: it stays open after
  the engine exits, until Jan closes it (B3).
- A second install onto the demo stops it and starts it again (the guard's `serial ==
  started` stays as it is).
- The machine-wide emulator lock is held while starting and installing. If it is taken
  (a check runs), install answers "emulator busy" at once.
- The next check stage's `recover_all` finds the demo by its mark (`group_is_ours`) and
  stops it before its own start; never by serial. One emulator at a time.

**Desktop:** the device list, Refresh, "Connect over Wi-Fi" (one field `address:port`),
Install per device, the replace question, progress while building and installing, the
result line. Web apps (`web-small`) show nothing here.

## 2. Read it: the result approval as a reading page (Jan's item 2)

- The whole page sits in **one column, at most 720 logical pixels wide**, centred; the
  header bar stays full width. Buttons have their natural width (Accept is not a bar).
- **The builder's report is rendered as Markdown**: headings, paragraphs, `**bold**`,
  `*italic*`, `` `code` ``, fenced code blocks, `-`/`*`/`1.` lists (one level of nesting),
  links shown as their text, images (`![alt](url)`) shown as their alt text; nothing is
  ever loaded from a URL. Markup inside code spans and blocks is left as written. A small
  renderer in `desktop/`, no new package. Body text and list items about 15 px with line
  height 1.5.
- **The report is whole:** the engine keeps the builder's summary up to 12 000
  characters (`SUMMARY_CHARS`), and stores the full text in the run's artifacts
  (`builder-summary.md`). Beyond 12 000 the shown text ends with "… (cut; the whole
  report is in the run's artifacts as builder-summary.md)". The review prompt keeps its
  own cap of 2000 characters (`plugs.REVIEW_SUMMARY_CHARS`), so the review's cost and
  evaluation B's prompt do not change.
- The report's own `Assumptions:` section is not shown in the report; the builder's
  assumptions appear once, under "The builder's assumptions" (as now: at most 10, each at
  most 200 characters).
- **"What App Factory could not see"** is folded, closed by default, with its count.
- The order stays ADR-018's: report, screenshot, checks, criteria, findings, assumptions,
  cost, details, Accept / correct. The screenshot keeps its phone frame, inside the
  column. "Try it on a device" sits between the criteria and the findings.

## 3. Packages with Android code (Jan's item 3)

- `factory flutter setup` warms a **fixed list** besides `shared_preferences` and
  `path_provider`: `url_launcher`, `share_plus`, `mobile_scanner`, `image_picker`,
  `sqflite`. It adds them **one at a time**: `pub get` with the package added, then the
  warm build; a package whose `pub get` or build fails is taken out again, its reason
  printed, and setup goes on with the next. Each step is bounded by setup's existing
  30-minute limit; expect about 2 to 5 minutes per package on this machine.
- The warm build runs for x86_64 and once more for arm64
  (`--target-platform android-arm64`) at the end; the arm64 build passing sets the ready
  item "arm64 warmed".
- `ready.json` keeps `android_plugins` (the implementation packages) and the warm list's
  own names with resolved versions in `packages`.
- The builder's brief names the warmed packages **from `ready.json` `packages`** with
  their versions, instead of the fixed sentence. With no `ready.json` it names none and
  says so. The check `needs a download` stays for anything else.
- What the emulator check cannot do is unchanged: the camera, other apps opening, a share
  sheet are not tested by the criteria; the criteria check that the app offers them.

## 4. Dress it: an icon for every built phone app (Jan's item 4)

**The graph (amends ADR-002).** A node `icon` (kind stage) between `checks` and
`review`, entered only in round 0, on passing checks, for target `flutter-android`; it
has a retry edge and a stop edge like every stage. `graph.GRAPH_NODES`/`GRAPH_EDGES`,
ADR-002's node table and `test_m1_c10_graph_doc.py` change with it. A resumed run whose
`icon` stage finished does not draw again (hard rule 5). A follow-up run keeps the app's
icon.

**Which model.** The engine's ADR-004 model server (the one in Settings, which also
serves the shape and review stages; not an outside builder's own setup). The engine
lists its image models from `GET <base>/models` through the pinned client (hard rule 9),
with a 10 s deadline: a model is an image model when `architecture.output_modalities`
(or a top-level `output_modalities`) contains `"image"`. The default: the first image
model whose id contains `gpt`, else the first. The choice is a setting `icon_model`, on
its own routes: `GET /settings/icon-models` (the list and the current choice) and `PUT
/settings/icon-model` (`{model}`; empty means the default; a value not in the list is
refused, and when `/models` cannot be reached the value is refused with "the model server
did not answer"). `PUT /settings/models` is unchanged. No image model, or no answer:
no icon, the line "Your model server offers no image model; the app keeps Flutter's
icon." No error, no retry.

**The call: `models.draw_image(...)`**, next to `embed`, the one entry point for images
(hard rule 7). It uses the pinned client (`_http_clients`) with `max_retries=0`, calls
`check_budget` first, and goes through `_run_metered` with an adapter that gives cost and
usage. At most two HTTP calls, sharing one 120 s deadline:

1. `POST <base>/chat/completions` with `modalities: ["image", "text"]` and
   `image_config: {"aspect_ratio": "1:1"}`; the image is
   `choices[0].message.images[0].image_url.url`, accepted only as a
   `data:image/png;base64,` URL.
2. Only if the first answers 404 or 405 (or 400 naming `images/generations`, see below): `POST <base>/images/generations` with `size:
   "1024x1024"`, `response_format: "b64_json"`; the image is `data[0].b64_json`.

A 400 is a refusal (it can be the content filter) and does not fall back: the second call
would pay twice. (11 December: a 400 whose body, first 4 KB, names `images/generations`
also falls back, as Jan's local server answers the chat shape; any other 400 still does not.)
A `url` in a reply is never fetched. The response body is capped at
6 MB before base64 decoding. Cost: a local server's call is booked $0 local; an
unreported cost on a paid server is booked unknown and counts at
`caps.UNKNOWN_CALL_WORST_USD`, like every other call. The live check records which shape
Jan's server takes.

**The prompt:** the app-icon rules (one physical object that shows what the app makes;
matte, well made, diffuse light; a compact block; about 90 % of the canvas, inside the
circle that touches its edges; a flat full-bleed background; no text, no letters, no
device frame) plus the spec's title and first paragraph, in a data block (hard rule 6).

**The checks on what comes back:** a PNG (signature, `IHDR`), square, 512 to 2048
pixels, at most 4 MB, bit depth 8, colour type 2, 6 or 3 (with `PLTE`), not interlaced.
Anything else, a JPEG included: "the image model sent no usable icon", recorded, the app
keeps Flutter's icon. The picker says so next to models that send JPEG.

**The files (`flutter_target.ICON_FILES`, not `ENGINE_MADE`):**

- `android/app/src/main/res/drawable-nodpi/ic_launcher_foreground.png`: the image.
- `android/app/src/main/res/mipmap-xxxhdpi/ic_launcher.png`: the image (Android before 8).
- `android/app/src/main/res/mipmap-anydpi-v26/ic_launcher.xml`, exactly:

  ```xml
  <?xml version="1.0" encoding="utf-8"?>
  <adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">
      <background><color android:color="#RRGGBB"/></background>
      <foreground><inset android:drawable="@drawable/ic_launcher_foreground" android:inset="19%"/></foreground>
  </adaptive-icon>
  ```

  `#RRGGBB` is the image's top-left pixel, read with `flutter_device`'s zlib and
  unfilter code.
- The `ic_launcher.png` of `mipmap-mdpi` to `mipmap-xxhdpi` are removed, so Android
  scales the xxxhdpi one. No `assets/` copy.

Their bytes are kept in the run's artifacts with sha256 in the state. After each builder
step the engine compares them and restores any changed or removed one with a byte-level
`write_bytes` (no-follow, like `write_file`); that restore is not "a file back to an
earlier state" for the loop guard (hard rule 11). The hash pass counts them. The phone
brief names them as fixed.

**Built before it is kept.** After writing the files the stage runs `BUILD` once in the
sandbox. If it fails, the icon files are removed again (the originals restored from the
bytes kept before), the reason is recorded, and the run goes on with Flutter's icon. The
checks' APK copied for the emulator is the one from this build.

**Draw a new icon** (`POST /runs/{id}/icon`, `{model}` optional): only while the run
waits at the result approval; it goes through the same function, the same checks and the
same build, and its cost counts against the run's caps. Delivered apps get a new icon by
a follow-up run (not in this milestone).

**On screen:** `GET /runs/{id}/icon` serves the PNG (404 as the screenshot route). The
icon at 96 px next to the title on the result approval, with the model that drew it and
its cost; "Draw a new icon" with the image-model picker. Settings shows the image model
next to the builder and light models.

## 5. Hard rules

- 1: installing on a device needs its own approval, recorded; switch-off
  `off_rule1_install`. The icon never leaves the machine except as part of the model call
  that makes it.
- 3: every `adb` and Flutter argv fixed; the serial and the host are checked values.
- 5: a finished `icon` stage is not repeated on resume.
- 6: spec text in the icon prompt is in a data block.
- 7: the image call goes through `models.draw_image`, with deadline and cost.
- 9: the user's `adb` runs with an allow-listed environment, outside the workspace and
  the sandbox; every Flutter build runs in the ADR-019 sandbox; `/models` and the image
  call use the pinned client.
- 11: the icon restore does not trip the loop guard; any other file put back still does.

## 6. Not included

Pairing with a code; iOS; installing web apps anywhere; icons for web apps; a new icon
for a delivered app outside a follow-up run; a per-app application id; releasing a signed
APK; more packages than section 3's list.

## Since: how it was built (9 December, M18 close-out)

What the builders did differently from the text above, each reviewed and accepted:

- **The install approval** is recorded by the route, after the phone's arm64 build (its
  key needs the APK's sha256) and before any `adb` command. It is stored in
  `approvals.commit_sha` as `<device hash>:<APK sha256>`.
- **The device hash** is an HMAC-SHA256 of the phone's own `ro.serialno` (else the
  transport serial), keyed with `<data>/device-key` (32 random bytes, 0600). One phone
  over USB, Wi-Fi and mDNS is one device for the replace question.
- **"arm64 warmed" is optional:** `ready()` ignores it; only a phone install needs it.
- **`ready.json`** gains `warm` (the warmed names) and `arm64`. `packages` stays the whole
  lock, as before.
- **`factory flutter setup --refresh`** keeps the debug keystore, so an app installed
  before a refresh can still be updated.
- **Scripted engines skip the icon stage** (they have no image server).
- **`nodes.icon_of`** reads the run's icon folder (after the icon stage) before the state,
  so a redraw is seen everywhere.
- **The emulator** accepts the icon build's APK while it is the newest build.
- **The app page's "Try it on a device" and icon** moved to M19 (ADR-022 section 2).
- **Install holds the run's lock** for its whole length; a run that is busy (a redraw, a
  check) answers 409 "run busy" before any `adb` or Flutter command. Each build copies
  and hashes its APK before it lets go of the build lock.
- **The emulator APK is built on request** when the checks kept none that matches (runs
  built before M18): x86_64, in the sandbox, offline, kept as `apk-x86_64.apk`. The
  reason "no APK from the checks" is gone.
- **A switch-off pair for the user's `adb` environment** (hard rule 9):
  `off_rule9_user_adb_env`, target `test_rule9_user_adb.py`.

## Assumptions for Jan

- **B1.** Install uses your own `adb` (port 5037) and never the factory's. *Alternative:*
  the factory's server with USB on, which fought your phone's USB before.
- **B2.** A phone gets an arm64 **debug** build, not a release build. *Alternative:* a
  release build (slower, needs a signing key).
- **B3.** The emulator demo stays open until you close it, even after the engine stops;
  the next check run closes it. *Alternative:* a time limit.
- **B4.** Section 3's five packages. *Alternative:* a longer list (each costs setup time
  and disk).
- **B5.** The icon is drawn once per app after the first passing checks, with the
  server's default image model, without asking. *Alternative:* only on request.
- **B6.** An unreported image cost on a paid server counts at the usual worst case,
  $0.50 a call. *Alternative:* none (one constant for every call).
- **B7.** All factory apps keep one application id; installing a different one asks
  first, because it replaces the app already there, data included. *Alternative:* an id
  per app (`dev.appfactory.<slug>`), which changes every app's skeleton and the emulator
  guard. *Superseded by ADR-029 (M28): every app now has its own id; the question remains
  only between two apps built before M28.*
