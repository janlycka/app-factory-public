# M18 live checks (9 December)

Criteria L1 to L4 of `docs/milestones/M18.criteria.md`. Engine at main, `FACTORY_MODE=live`.
Model calls on 11 December were made on Jan's own server only (booked $0); none on 9 December.

## L3: setup warms the list (first half passed)

- `factory flutter setup --refresh`, 03:33 to 03:44 (11 minutes), exit 0.
- Warmed, one at a time, all seven: `shared_preferences` 2.5.6, `path_provider` 2.1.6,
  `url_launcher` 6.3.3, `share_plus` 13.3.1, `mobile_scanner` 7.5.0, `image_picker` 1.2.4,
  `sqflite` 2.4.6. None dropped.
- The arm64 warm build passed (`ready.json` `"arm64": true`).
- Found: setup printed "missing arm64 warmed" after the arm64 build passed, because
  `ready_items` read the `ready.json` setup had just removed. Fixed in the M18 close-out
  (`ready_items(arm64=…)`).
- Second half (a phone app using `mobile_scanner` or `url_launcher` built offline): not
  run yet; it needs a new phone run, so the model server. Run on 11 December, next.

### L3 second half (11 December: the warmed package passed; the run's checks did not)

- Run `r-20261211-bec15a`, a phone app from a typed idea (open a typed web address in the
  browser, keep the last five, "use the url_launcher package"). Shape proposed
  `flutter-android`; approved with that target, builder `opencode` (pinned to Jan's
  server), 2 criteria.
- `url_launcher: 6.3.3` is in the app's `pubspec.yaml` and imported in `lib/main.dart`: the
  version setup warmed. In all three rounds every check up to the build passed (pub-get,
  analyze, both criteria, flutter-test, the offline x86_64 debug build); the APK was kept
  (`apk-x86_64.apk`). **Corrected later on 11 December:** `emulator-run` failed "did not
  start" in every round, so the run's checks never passed. The cause was an engine bug: on
  the loaded machine the cold start took 12.7 s, `am start -W` answered `Status: timeout`,
  and the engine took that as a failure (fixed in `flutter_device.launched`, commit
  6efe2f9, which also hides "isn't responding" dialogs before the install). Build
  171 s, 83 s, 106 s; checks 133 s, 162 s, 168 s.
- Stopped at the result approval (waiting); not accepted, not installed.
- Cost booked: $0 (13 calls, all local: 8 build, 3 review, 1 shape, 1 embedding).

## L1: installed on the factory emulator with a window (emulator half passed)

QR Keeper (`r-20261208-678402`, waiting at the result approval, built before M18):

1. 03:44, before the close-out: refused, "no APK from the checks: run the checks again".
   Runs built before M18 have no kept APK. Fixed in the close-out: the emulator's APK is
   built on request (x86_64, in the sandbox, offline).
2. 05:09: "device not in the list: press Refresh" after an engine restart. Correct: an
   install takes only a device from the last listing.
3. 05:10: "install failed". By hand, adb said `INSTALL_FAILED_UPDATE_INCOMPATIBLE`: the
   emulator held a factory app signed with an earlier setup's debug key. The demo install
   never read adb's stderr, where that line is. Fixed (`6973d9a`): the demo reads stderr,
   and on the factory's own emulator the old app is uninstalled and the install tried once
   more.
4. 08:31:51 to 08:32:37 (46 s): **installed**. The emulator opened with a window and the
   app running, airplane mode off: [screenshot](../screens/M18/l1-emulator-qr-keeper.png).

The phone half (Jan's phone over Wi-Fi debugging) waits for Jan: the phone was not
connected overnight.

## L2: the reading page (not run yet)

## L4: an icon from `openai/gpt-image-2` (not run yet)

Run on 11 December on Jan's own server (`server: custom`, `local: true`, booked $0). It
lists `openai/gpt-image-2` and `x-ai/grok-imagine-image` (`GET /settings/icon-models`,
default `openai/gpt-image-2`).

**Result: failed in the engine; the model itself works.**

- Run `r-20261211-bec15a` (the L3 app, above), waiting at the result approval. The icon
  stage did **not** run on its own: no `icon` stage and no `icon` event in rounds 0 to 2,
  although the build reported 5 of 5 criteria passing each round. Cause (found later on
  11 December): `emulator-run` failed every round (see L3 above), so round 0's checks did
  not pass, and the icon stage runs only on passing round-0 checks (question 106 g). The
  image fallback was fixed in commit 8737e2a. To do: a new phone run on a quiet machine.
- "Draw a new icon" (`POST /runs/r-20261211-bec15a/icon`, model `openai/gpt-image-2`):
  `drawn: false`, "The image call failed; the app keeps Flutter's icon." The model call is
  recorded as `error`, `ImageHTTPError`, 26 ms, $0 local.
- Reproduced by hand (a script with the same base URL and key; only status codes and the
  error text were printed): `POST /chat/completions` with `modalities` and `image_config`
  answers **400**, `local_adapter_error`: "Submit standalone image generation to POST
  /api/v1/images/generations." ADR-021 section 4 falls back to `/images/generations` only
  on 404 or 405 and treats a 400 as a refusal, so the engine stops at the first call. Jan's
  server takes the second request shape only, and the engine never tries it.
- `POST /images/generations` (`size` 1024x1024, `response_format` `b64_json`) by hand: 200
  in 21.7 s, `data[0].b64_json`: a PNG, 1024 x 1024, 8 bit, colour type 2 (RGB), not
  interlaced, 960 629 bytes. Not blank: 898 distinct colours in a 64 x 64 pixel sample,
  top-left pixel (253, 244, 226). Looked at once: a blue compass on a cream background, no
  text. (A test prompt, not the engine's; the file is not kept in the repository.) It would
  pass ADR-021's checks on the returned image.
- Not done: the icon in the app, the build with the icon, the icon on a launcher.
- Fix needed (not made here): `models.draw_image` should also try `/images/generations`
  after a 400 `local_adapter_error` (on a local server it costs $0).

### L3 and L4, 11 December, second try (both passed)

With 8737e2a (image fallback) and 6efe2f9 (emulator-run) on main, on a quiet machine, Jan's
own server only (`server: custom`, `local: true`), builder `opencode`, nothing booked.

- Run `r-20261211-dfc26d`: a typed idea (open a typed web address in the browser, show the
  last five, "use the url_launcher package"). Shape proposed `flutter-android` and one
  criterion; approved with that target and builder.
- **Checks passed in round 0**, `emulator-run` included. Stages, all `ok`, round 0 only: build
  93 s (3 build calls), checks 73 s, **icon 54 s (ran on its own)**, review. The run waits
  at the result approval. Model calls: 8, all local, $0.
- **L4, the icon:** one `icon` model call to `openai/gpt-image-2` failed first
  (`ImageHTTPError`, 25 ms: the 400 from `/chat/completions`), the second succeeded (37.7 s,
  the `/images/generations` fallback). The `icon` event says `drawn: true, jpeg: false`.
  `icon.png`: 1 024 x 1 024, 8 bit RGB, not interlaced, 1 137 921 bytes; not blank (1 615
  distinct colours in a sample), by script.
- **The icon is in the rebuilt APK** (`apk-x86_64.apk`, built after the icon stage): by
  script, the sha256 of `res/mipmap-xxxhdpi-v4/ic_launcher.png` and of
  `res/drawable-nodpi-v4/ic_launcher_foreground.png` both equal `icon.png`'s; the adaptive
  `res/mipmap-anydpi-v26/ic_launcher.xml` is there.
- **On the launcher:** installed on the factory emulator through `POST /runs/{id}/install`
  (device `factory-test`; it asked to replace the earlier QR Keeper, confirmed; status
  `installed`). One screenshot of the app drawer, looked at once: the app ("factory_app") shows
  the drawn icon (an arrow leaving a box, on a cream tile), not Flutter's. The screenshot is
  not in the repository.
- Not covered: Jan's phone (not touched).
