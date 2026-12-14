# Spike F (M16): Flutter in the sandbox, the SDK copy, the tests, the emulator

7 December 2026, on Jan's machine (Flutter 3.50.1, Dart 3.14.0, bwrap 0.9.0, OpenJDK
17.0.21, Gradle 9.5.0 and AGP 9.3.1 from the skeleton, Android SDK at `~/Android/Sdk`).
For ADR-019 sections 4, 5, 6, 7 and 8 and "Planner, check" 6 and 7. Scripts are in
`engine/spikes/m16/` (stdlib Python and sh, not engine code):

| Script | What |
| --- | --- |
| `sandbox.py` | the bwrap argv of section 5 as built after this spike (`--show` prints it) |
| `find_writes.py` | runs a tool command with the SDK read-only, binds each file it fails on, repeats |
| `probe_isolation.sh` | what is visible and reachable inside the sandbox (`test -e` only, never reads a secret) |
| `gen_criteria.py` | section 6.2's generator by hand (pure; same criteria, same bytes) |
| `cases_draft.json` | the three cases of ADR-019 17.3, copied from the ADR |
| `empty_main.dart`, `water_app/main.dart` | the empty `FactoryApp` template and a hand-made app for `f-s2-water` |
| `emu.py` | section 8 step by step (`start`, `guard`, `run`, `net`, `stop`); run by the planner (section 7) |

`FH` below is `<repo>/data/flutter` (`flutter_home`). The
spike's workspaces are under `FH/spike/` (git-ignored; 1.1 GB, can be deleted).

## Summary

1. **SDK copy:** `cp -a` 8.1 s, 18,883 files, same list as the source, hashes equal.
   Analytics off in the factory's home (0.6 s and 0.2 s). It is 3.50.1.
2. **Read-only SDK works, but not with single-file binds.** The tool is started from its
   snapshot. It writes 3 files in `bin/cache` itself. `bin/flutter`, which Gradle runs
   during a build, renames a temporary file onto `engine.stamp`. The Flutter Gradle
   plugin builds inside the SDK, and Gradle wants write access to each Android plugin
   in the pub cache. Working form: a tmpfs over `bin/cache` with its folders and the
   snapshot bound back read-only and its 29 small files copied in, plus per-command
   copies of `packages/flutter_tools/gradle` (3.5 MB) and of each Android plugin package
   (a few MB). After create, pub get, analyze, test and build, **0 files** changed in the
   SDK, the pub cache and the Android SDK. No fallback needed.
3. **Isolation proven** inside the sandbox, offline and with network: `.env`, `~/.ssh`,
   `~/.config/gh`, `~/.claude`, OpenCode's data, `factory.sqlite`, `api-token`,
   `workspaces/`, `artifacts/`, Jan's SDK, `~/.pub-cache`, `~/.gradle` and
   `~/.android/adbkey` are all absent. The environment has only the 9 variables set.
   Offline: no DNS, TCP fails with `ENETUNREACH`. With `--share-net`, `pub get` resolves
   and downloads from pub.dev. **But it can also reach the host's loopback** (Jan's adb
   server on 127.0.0.1:5037 accepted a TCP connection).
4. **Create, analyze, test:** create writes 34 files (list below). Analyze prints
   `severity • message • path:line:col • code`; `dart analyze --format=machine` from the
   same SDK gives `SEVERITY|TYPE|CODE|path|line|col|len|message` and is better. The JSON
   reporter's events are recorded below. A failed `expect` inside `testWidgets` ends as
   `result: "error"`, not `"failure"`. A skipped test ends as `result: "success"` with
   `skipped: true`. Compile errors come as non-JSON lines on stdout.
5. **Generated criteria file** for `f-s2-water` (4 tests): red on the empty skeleton
   (4 of 4 `error`), green on the hand-made app (4 of 4 `success`). `flutter analyze`
   finds no issues in it.
6. **Emulator** (run by the planner with Jan present, section 7): the default GPU
   (host Vulkan on llvmpipe) boots, but the emulator dies when a Flutter app starts.
   With `-gpu swiftshader_indirect -feature -Vulkan` it works: boot 22.5 s, install
   6.7 s, `am start -W` 8.9 s, first non-flat screenshot 10.4 s after the start. Both
   qemu properties are `1`, and `emu avd name` is `factory-test`. With airplane mode on,
   the emulator cannot reach the host at 10.0.2.2 (it can with airplane mode off).
7. **Phone check** (planner, Jan present): a factory adb server on 5137, plain or inside
   bwrap, listed no device. Jan's server kept the phone the whole time, and the phone
   showed no prompt. Jan's server did not pick up `emulator-5584`.

## 1. The SDK copy

```
cp -a ~/development/flutter FH/sdk                        8.07 s, 2.3 GB
find . -not -type d | sort    (source vs copy)            18,883 = 18,883, no diff
sha256 of flutter_tools.snapshot, dart, android-x64/flutter.jar, widgets.dart: equal
env -i HOME=FH/home ... FH/sdk/bin/flutter config --no-analytics      0.55 s
env -i HOME=FH/home ... FH/sdk/bin/dart --disable-analytics           0.22 s
FH/sdk/bin/cache/flutter.version.json: frameworkVersion 3.50.1, channel stable,
  frameworkRevision ae9b586f34, engineRevision 4d35714800, dartSdkVersion 3.14.0
```

- Analytics: `FH/home/.dart-tool/dart-flutter-telemetry.config` reads `reporting=0`;
  `.config/flutter/tool_state` is written. `flutter config --no-analytics` says that
  **one opt-out event is sent**. Setup has network, so that one event leaves the machine.
- `git status` of the copy could not be run from this worktree (the agent's git guard
  refuses git in folders outside the worktree). The copy's file list and hashes stand in
  for it. It is not needed, because the fallback is not needed.

## 2. The tool from its snapshot, SDK and pub cache read-only

The snapshot start that works (as `shared.sh`'s last line does it):

```
FH/sdk/bin/cache/dart-sdk/bin/dart \
  --packages=FH/sdk/packages/flutter_tools/.dart_tool/package_config.json \
  FH/sdk/bin/cache/flutter_tools.snapshot --suppress-analytics <args>
```

What the spike found, in order:

| Step | With the SDK read-only | Cause |
| --- | --- | --- |
| `--version` | fails: `bin/cache/lockfile` read-only | the tool's flock |
| `create` | then fails on `bin/cache/libimobiledevice.stamp`, then `libusbmuxd.stamp` | on Linux the iOS USB artifacts are never "up to date" (empty folders), so the tool rewrites their stamps on every command |
| `create` | then runs `dart pub get` for `packages/flutter_tools` and fails without network | **the copy's `packages/flutter_tools/.dart_tool/package_config.json` points into Jan's `~/.pub-cache`**, which the sandbox hides; the tool re-resolves its own packages into the factory's pub cache |
| setup (SDK writable, network) | create 6.31 s; writes `packages/flutter_tools/.dart_tool/{package_config.json,version}` (102 entries now in `FH/home/.pub-cache`) plus the 3 files above | one-time |
| after setup, `create` | works with the 3 files writable, 0.64 s | |
| `pub get`, `pub get --offline`, `analyze`, `test` | work with the 3 files writable; SDK unchanged | |
| `build apk --debug` | fails, `The settings are not yet available for build.` | Gradle writes `.gradle/`, `.kotlin/`, `build/` of the Flutter Gradle plugin, an included build at `packages/flutter_tools/gradle` |
| + a per-command copy of that folder | fails, `Configuring project ':jni' without an existing directory is not allowed ... can't be written to` | Gradle wants each Android plugin's project folder (in the pub cache) writable |
| + per-command copies of the Android plugin packages | fails, `update_engine_version.sh: ... engine.stamp.tmp.162: Read-only file system`, then `engine.realm` | Gradle's `compileFlutterBuildDebug` runs `FH/sdk/bin/flutter assemble`, the shell script |
| + bin/cache files bind-mounted from copies | fails, `mv: cannot move ... engine.stamp.tmp.150 to ... engine.stamp: Device or resource busy` | a bind-mounted file cannot be the target of a rename |
| + **tmpfs over `bin/cache`, files copied in with `--file`** | **works**, 61.99 s, 163 MB APK; 0 files changed in the SDK, the pub cache and the Android SDK | |

So **no SDK file is bound read-write.** Instead, for every sandboxed command:

1. `--tmpfs <sdk>/bin/cache` (after `--ro-bind <sdk>`). Each **folder** in it
   (`artifacts`, `dart-sdk`, `downloads`, `flutter_web_sdk`, `pkg`) and
   `flutter_tools.snapshot` (the one large file) are bound back with `--ro-bind`. Each
   **other file** (29 today: stamps, `lockfile`, `engine.realm`, `*.json`, `.dartignore`,
   the licence) is copied into the tmpfs with `--file <fd> <path>`. These copies are
   writable, can be renamed onto, and are gone at exit. The list is read from the folder
   at each start, so nothing needs keeping up to date.
2. `--bind <scratch>/flutter_tools_gradle <sdk>/packages/flutter_tools/gradle`: a fresh
   copy per command (`copytree`, 3.5 MB, 375 files, modification times kept so Gradle
   finds it up to date).
3. For each Android plugin in the workspace's `.flutter-plugins-dependencies` (written by
   the `pub get --offline` just before): its `path`, resolved, must be a direct child of
   `<pub-cache>/hosted/pub.dev/`; a per-command copy is bound over it (`jni-1.2.1`
   5.8 MB, `shared_preferences_android`). These binds come **after** the pub cache's
   `--ro-bind` (a later bind hides an earlier one).
4. The scratch folder is removed after the command. In the engine it belongs under the
   run's artifacts, never in the workspace.

Whatever code a build runs therefore cannot change the SDK, the tool, the Gradle plugin or
a package that a later build uses. The only shared writable state left is
`<flutter_home>/home` (the Gradle home and the Dart analysis-server cache), as ADR-019
already says.

Cost per command: copying about 10 MB adds well under a second. The build times below
include it.

**Setup has to do more than ADR-019 4.2 says.** The first tool run in the copy must be
done with the SDK writable and network on (setup's step 4 does this), because it rewrites
`packages/flutter_tools/.dart_tool/package_config.json` to the factory's pub cache. The
ready check (4.3) should also check that this file names `<flutter_home>/home/.pub-cache`
and not another cache. Setup's build also fills `packages/flutter_tools/gradle/{.gradle,
build,.kotlin}`, and the per-command copy starts from that warm state.

## 3. The bwrap argv, isolation and network

The argv as `sandbox.py --scratch --show` prints it (FH and the Android SDK shortened;
27 of the 29 `--file` lines left out):

```
/usr/bin/bwrap --unshare-all [--share-net] --die-with-parent --new-session --clearenv
  --tmpfs /tmp --proc /proc --dev /dev
  --ro-bind /usr /usr --symlink usr/lib /lib --symlink usr/lib64 /lib64 --symlink usr/bin /bin
  --ro-bind /etc /etc
  [--ro-bind /run/systemd/resolve/stub-resolv.conf /run/systemd/resolve/stub-resolv.conf]   # pub get only
  --ro-bind ANDROID ANDROID
  --ro-bind FH/sdk FH/sdk
  --bind FH/home FH/home
  --ro-bind FH/home/.pub-cache FH/home/.pub-cache            # --bind in pub get
  --tmpfs FH/sdk/bin/cache
  --file 3 FH/sdk/bin/cache/.dartignore  ...  --file 30 FH/sdk/bin/cache/windows-sdk.stamp
  --ro-bind FH/sdk/bin/cache/{artifacts,dart-sdk,downloads,flutter_web_sdk,pkg} <same>
  --ro-bind FH/sdk/bin/cache/flutter_tools.snapshot <same>
  --bind <scratch>/flutter_tools_gradle FH/sdk/packages/flutter_tools/gradle
  --bind <scratch>/pub_jni-1.2.1 FH/home/.pub-cache/hosted/pub.dev/jni-1.2.1
  --bind <scratch>/pub_shared_preferences_android-2.5.5 FH/home/.pub-cache/hosted/pub.dev/shared_preferences_android-2.5.5
  --bind WS WS --chdir WS
  --setenv HOME FH/home --setenv PUB_CACHE FH/home/.pub-cache --setenv GRADLE_USER_HOME FH/home/.gradle
  --setenv FLUTTER_ROOT FH/sdk --setenv ANDROID_HOME ANDROID
  --setenv PATH FH/sdk/bin:FH/sdk/bin/cache/dart-sdk/bin:/usr/bin:/bin
  --setenv LANG C.UTF-8 --setenv PUB_HOSTED_URL https://pub.dev --setenv FLUTTER_SUPPRESS_ANALYTICS true
  -- FH/sdk/bin/cache/dart-sdk/bin/dart --packages=FH/sdk/packages/flutter_tools/.dart_tool/package_config.json
     FH/sdk/bin/cache/flutter_tools.snapshot --suppress-analytics <fixed args>
```

`probe_isolation.sh` (a `test -e` per path, on the host, then inside, offline and with
network). On the host, all 17 paths exist. Inside, in both modes:

```
absent  .env (repo root)      absent  ~/.ssh           absent  ~/.config/gh     absent  ~/.claude
absent  ~/.local/share/opencode   absent  data/factory.sqlite   absent  data/api-token
absent  data/workspaces       absent  data/artifacts   absent  ~/development/flutter
absent  ~/.pub-cache          absent  ~/.gradle        absent  ~/.android/adbkey
SEEN    FH/sdk/bin/flutter    SEEN    FH/home/.pub-cache    SEEN    WS
ls /             bin dev etc home lib lib64 proc tmp usr   (+ run with --share-net)
ls data          flutter            (the repo folder exists only as the path to FH)
env keys         ANDROID_HOME FLUTTER_ROOT FLUTTER_SUPPRESS_ANALYTICS GRADLE_USER_HOME HOME LANG PATH PUB_CACHE PUB_HOSTED_URL PWD
offline:         DNS pub.dev fails; tcp 1.1.1.1:443 OSError 101 (unreachable); tcp 127.0.0.1:5037 refused
--share-net:     DNS pub.dev resolves; tcp 1.1.1.1:443 connects; tcp 127.0.0.1:5037 CONNECTS
```

- **pub get works from pub.dev** with the SDK read-only: 1.05 s on a warm cache.
  Adding `url_launcher` downloaded new packages in the sandbox (network, pub cache
  writable, SDK read-only).
- **New finding:** `--share-net` exposes **TCP on the host's loopback**, not only
  abstract Unix sockets: Jan's adb server (5037), the factory's own API (127.0.0.1, it
  needs the token) and any other local service. ADR-019 accepts the window because only
  the read-only SDK's code runs in `pub get`. That still holds, but section 5 should name
  loopback TCP too. (bwrap 0.9 has no way to share only the outside network.
  `slirp4netns` and `pasta` would, but they are not in the stack.)
- **New finding: the debug keystore is not in the factory's home.** Java takes
  `user.home` from `/etc/passwd` (the real home folder), not from `$HOME`. Inside the sandbox
  that folder is part of bwrap's throwaway root (writable, gone at exit). So AGP makes a
  new `~/.android/debug.keystore` there for **every build**, and it is lost. That is
  harmless and even good, because nothing can poison the key and the engine uninstalls
  before it installs. But ADR-019 4.1 ("`.android/` (debug keystore, `adbkey`)") and the
  hard-rule-2 note about a writable keystore are wrong.
- **The factory's `adbkey` must not be under `<flutter_home>/home`.** That folder is
  bound read-write into every sandboxed command, so code a build runs could read the key
  that the factory's emulator trusts. Give `adb` and the emulator their own HOME,
  `<flutter_home>/adb-home`, which is never bound into the sandbox.
- Nothing was left running after any command (`--die-with-parent` plus the pid
  namespace). Gradle starts a "single-use daemon" because the JVM options differ from
  the client's. It and the Kotlin daemon die with the sandbox. Checked with `ps` after
  each build: no `java` or `bwrap` left.

## 4. Create, analyze and the test reporter

### `flutter create` (3.50.1)

`create --platforms=android --org=dev.appfactory --project-name=factory_app --empty
--no-pub .` works as written; "Wrote 34 files", 0.64 s. Files (no links):

```
.gitignore  .metadata  .idea/{libraries/Dart_SDK.xml,libraries/KotlinJavaRuntime.xml,modules.xml,
  runConfigurations/main_dart.xml,workspace.xml}  README.md  analysis_options.yaml
factory_app.iml  pubspec.yaml  pubspec.lock  lib/main.dart
android/{.gitignore,build.gradle.kts,settings.gradle.kts,gradle.properties,local.properties,
  gradlew,gradlew.bat,gradle/wrapper/gradle-wrapper.jar,gradle/wrapper/gradle-wrapper.properties,
  factory_app_android.iml}
android/app/{build.gradle.kts,src/debug/AndroidManifest.xml,src/profile/AndroidManifest.xml,
  src/main/AndroidManifest.xml,src/main/kotlin/dev/appfactory/factory_app/MainActivity.kt,
  src/main/res/drawable{,-v21}/launch_background.xml,src/main/res/mipmap-{h,m,xh,xxh,xxxh}dpi/ic_launcher.png,
  src/main/res/values{,-night}/styles.xml}
```

- **`--empty` writes no `test/` folder** (so no `test/widget_test.dart` to remove).
- **Remove list for 6.1:** `README.md`, `.idea/`, `factory_app.iml`,
  `android/factory_app_android.iml`.
- The template's `lib/main.dart` imports **`package:material_ui/material_ui.dart`**, and
  `pubspec.yaml` has `material_ui: ^1.1.0` (Material is a package in 3.50; it resolved to
  1.12.0). The engine's own template `main.dart` (widgets only) is fine. Keep the
  `material_ui` line in `pubspec.yaml` for the builder, and let setup warm it (it does).
- `analysis_options.yaml`: `include: package:flutter_lints/flutter.yaml` and
  `analyzer: exclude: [build/**, android/**]`.
- The `pubspec.lock` that create writes is **JSON-shaped** (`{"packages": {...}}`). The
  first `pub get` rewrites it as YAML. `check_pubspec` must parse both (a YAML parser
  does).
- The skeleton has files outside section 9.2's extension list: `.jar`
  (gradle-wrapper.jar), `.bat`, `.iml` and `gradlew` (no extension). That list is
  reported only, but these will show in the report.

### Entries the tools make (for `flutter_target.ENGINE_MADE`)

After create, pub get, test and build: `.dart_tool/`, `build/`, `.metadata`,
`.gitignore`, `.flutter-plugins-dependencies`, `android/.gradle/`, `android/.kotlin/`,
`android/local.properties`, `android/.gitignore`, and also:

- `android/build/` (Gradle's `reports/problems/problems-report.html`, written by a failed
  build);
- `android/app/src/main/java/io/flutter/plugins/GeneratedPluginRegistrant.java` (written
  by `pub get`; not a dot entry, but engine-made; `android/.gitignore` ignores it).

`.flutter-plugins` is **no longer written** in 3.50.1 (only
`.flutter-plugins-dependencies`). No links anywhere in the workspace.

### Analyze

`flutter analyze --no-pub`, with a file holding one error, two warnings and one info:

```
warning • Unused import: 'dart:io'. Try removing the import directive • lib/bad.dart:1:8 • unused_import
warning • The value of the local variable 'unused' isn't used. Try removing the variable or using it • lib/bad.dart:2:15 • unused_local_variable
  error • A value of type 'String' can't be returned from the function 'f' because it has a return type of 'int' • lib/bad.dart:2:34 • return_of_invalid_type
   info • Don't invoke 'print' in production code. Try using a logging framework • lib/bad.dart:3:12 • avoid_print

4 issues found. (ran in 5.0s)
```

- The bullet is U+2022, and the severity is right-aligned to 7 characters. The first line
  is `Analyzing <folder>...` padded with spaces. A clean run says
  `No issues found! (ran in 7.5s)`.
- **Exit code:** 1 with **only infos** by default. With `--no-fatal-infos`, 0. Infos
  must not fail (A4), so the argv needs `--no-fatal-infos`, or the engine ignores the
  exit code and counts the parsed lines.
- `flutter analyze` has **no machine format** (only `--write=<file>`, the same text).
  **`dart analyze --format=machine`**, run through the same SDK's `dart` in the same
  sandbox (no snapshot, no `bin/flutter`), gives the same four issues:

```
ERROR|COMPILE_TIME_ERROR|RETURN_OF_INVALID_TYPE|<abs path>/lib/bad.dart|2|34|3|A value of type 'String' can't be returned ...
WARNING|STATIC_WARNING|UNUSED_IMPORT|<abs path>/lib/bad.dart|1|8|9|Unused import: 'dart:io'.
WARNING|STATIC_WARNING|UNUSED_LOCAL_VARIABLE|<abs path>/lib/bad.dart|2|15|6|The value of the local variable 'unused' isn't used.
INFO|LINT|AVOID_PRINT|<abs path>/lib/bad.dart|3|12|5|Don't invoke 'print' in production code.
```

  Recommended as the parse source: fixed fields, absolute paths, 4.6 s versus 5.3 s.

### `flutter test --reporter=json`

Events, one JSON object per line (`protocolVersion 0.1.1`): `start`, `suite`
(`suite.path` is the **absolute** path), `allSuites`, `testStart` (`test.id`, `name`,
`suiteID`, `groupIDs`, `metadata.skip`, `metadata.skipReason`), `group`, `print`
(`message`), `error` (`testID`, `error`, `stackTrace`, `isFailure`), `testDone`
(`testID`, `result` = `success | failure | error`, `skipped`, `hidden`), `done`
(`success`).

| Case | What the reporter says |
| --- | --- |
| loading a suite | a test named `loading <absolute path>`, `hidden: true`, `success` |
| **load error** (compile error) | the same loading test ends `error`, `hidden: false`; the error says `Failed to load "<path>": Compilation failed ...` |
| compile error text | **non-JSON lines on stdout** (`test/broken_test.dart:1:23: Error: ...`); the parser must skip lines that are not JSON |
| one broken file among several | another file's loading test also got `error: The Dart compiler exited unexpectedly`, though its tests then ran |
| `expect` failing in `test()` | `error` event with `isFailure: true`, `testDone result: "failure"` |
| `expect` failing in **`testWidgets()`** | `print` event (the framework's exception box), then `error` with `isFailure: false` and `Test failed. See exception logs above.`, then `testDone result: "error"` |
| skipped (`skip: 'not yet'`) | `metadata.skip: true`, `testDone result: "success"`, **`skipped: true`** |

So a criterion passes only when `result == "success" and not skipped and not hidden`, in
the suite whose path is the workspace's `test/factory_criteria_test.dart` (compare
resolved absolute paths). Red first must accept `error` as well as `failure` (every
widget-test failure is `error`).

## 5. A generated criteria file, red and green

`gen_criteria.py cases_draft.json f-s2-water` writes section 6.2's header verbatim and 4
tests (`c01`–`c04`). Values are `String.fromCharCodes(const [...])`, keys are plain
literals. The skeleton's `lib/main.dart` became `empty_main.dart`, and `pubspec.yaml`
gained `shared_preferences`.

| Run (sandbox, SDK read-only) | Result |
| --- | --- |
| `pub get` (network) | 1.05 s |
| `pub get --offline` | 0.66 s |
| `analyze --no-pub` on the skeleton with the generated file | `No issues found!` (8.1 s) |
| criteria file on the **empty app** | exit 1; c01 `error` (`TestFailure: Expected: at least one matching candidate`), c02–c04 `error` (`StateError: Bad state: No element` from `ensureVisible` on a missing key); no load error; 10.9 s |
| criteria file on **`water_app/main.dart`** | exit 0; c01–c04 `success`; 9.1 s |
| `analyze` on the app | `No issues found!` |

The generated file compiles against both apps, so the header's helpers work in 3.50.1 with
`flutter/widgets.dart` only. The other two cases were not run (one was asked for). The
planner still runs them before freezing (17.1).

## 6. Times (seconds)

| Command | Cold | Warm | Note |
| --- | --- | --- | --- |
| setup: create (tool re-resolves its packages) | 6.31 | | SDK writable, network |
| setup: pub get, skeleton + shared_preferences + path_provider | 5.83 | | |
| setup: `build apk --debug` | **378.7** | | downloads Gradle 9.5 and the Maven artifacts: `FH/home/.gradle` grows to **4.1 GB** |
| create | 0.64 | | |
| pub get (network) | 1.05 | | |
| pub get --offline | 0.66 | 0.46 | |
| flutter analyze | 8.08 | 5.28 | |
| dart analyze --format=machine | | 4.60 | |
| criteria test run (4 widget tests) | 10.87 | 6.22 | |
| `build apk --debug`, first in a workspace | 61.99 | | 3 ABIs, APK 163 MB, `build/` 2.0 GB |
| same, nothing changed | | 18.26 | |
| same, after a Dart edit | | 22.42 | |
| **`build apk --debug --target-platform=android-x64`**, clean `build/` | 44.27 | | **APK 77 MB, `build/` 0.8 GB** |
| build that needs an uncached Maven artifact (`url_launcher`) | 17.8 | | fails (below) |

Emulator (planner, section 7): boot 22.5, uninstall 0.7, install 6.7, `am start -W`
8.9, first non-flat screenshot 10.4 after the start.

Section 10's timeouts are all well above 3 × these measures, so **keep them**: create
120, pub get 180, offline 60, analyze 180, test 300, build 900, boot 300 (3 × 22.5 =
68), install 120 (3 × 6.7 = 20). Only "start and first frame 60 s" is tight: 8.9 + 10.4
plus one more second for the stable frame, × 3 = 61. Make it **90 s**. Setup needs at
least 900 s for its build.

**Disk:** the copy is 2.3 GB, but `flutter_home` after setup is **about 6.7 GB** (SDK 2.3,
Gradle home 4.1 of which 0.8 is the Gradle distribution, pub cache 0.25). Each workspace
holds 0.8 GB (x64 only) to 2 GB (3 ABIs) in `build/` after one build.

**"needs a download" cannot be read from Gradle's output.** With an uncached Android
plugin (`url_launcher_android`), Gradle 9.5 fails while formatting its own
`ModuleVersionResolveException`. The plain output is only
`Cannot invoke "java.util.List.get(int)" because "path" is null`. Better: before the build,
compare the Android plugins in `.flutter-plugins-dependencies` with the set setup warmed
(written into `ready.json`). Any other plugin gives `needs a download` without running
Gradle.

## 7. The emulator and the phone check (run by the planner, 7 December)

During the agent's part of the spike, Jan's Galaxy Flip (SM-F776B) was plugged in and
attached to his own adb server (5037). So the agent started no adb server, emulator or
HTTP server; its only `adb` command was one `adb devices` against Jan's server. The
planner then ran the commands below with Jan present.

**Phone check.** Jan's phone stayed on his server (5037) the whole time.

- A plain factory adb server on 5137 (`HOME=data/flutter/adb-home`) listed **no
  device**. Jan's server kept the phone: `shell echo` worked during and after. No "Allow
  USB debugging" prompt appeared on the phone.
- The factory server inside bwrap (`--unshare-all --share-net`, platform-tools
  read-only, `adb-home` read-write) also listed nothing.
- So `ADB_USB=0` was not needed. Keep it anyway (`ADB_USB=0`, `ADB_MDNS=0` in the
  allow-listed environment) as belt and braces.

**Emulator.**

| Step | Result |
| --- | --- |
| default GPU (host Vulkan on llvmpipe) | boots, but the emulator process **dies when the Flutter app starts** (`am start` rc 255, device gone, no crash line in the emulator log) |
| `-gpu swiftshader_indirect -feature -Vulkan` | works; **the emulator must be started with these two flags** |
| boot (`sys.boot_completed` = 1) | 22.5 s |
| guard | `ro.kernel.qemu=1`, `ro.boot.qemu=1`, model `sdk_gphone64_x86_64`, SDK 36, `emu avd name` = `factory-test` |
| uninstall | 0.7 s |
| install (the 77 MB x86_64 debug APK) | 6.7 s |
| `am start -W`, cold | 8.9 s |
| first non-flat `screencap` | 10.4 s after the start, 55,593 bytes, but taken **mid fade-in** (pale) |
| airplane off, host server on 127.0.0.1:8765 | reached via 10.0.2.2 (HTTP 200) |
| airplane on | no response (`nc` gave no HTTP line, `ping` exit 2): **airplane mode blocks the host** |
| Jan's server during both runs | did **not** pick up `emulator-5584`: port 5584 can stay (the risk is noted: it lies in the range a default adb server scans, 5555-5585) |
| stop | `emu kill` left the process group; `killpg` removed it: **keep the killpg step** |

**Rule change for the first frame:** a single non-flat screenshot can catch the fade-in.
"First frame" becomes **two consecutive identical, non-flat screenshots** (or a hash
that is stable over 1 s), polled every second, with the 30 s cap.

Seen by the agent without running anything:

- The SDK's `adb` (37.0.3) knows `ADB_USB`, `ADB_LIBUSB`, `ADB_MDNS`,
  `ADB_LOCAL_TRANSPORT_MAX_PORT`, `ANDROID_ADB_SERVER_PORT` and
  `ANDROID_ADB_SERVER_ADDRESS` (from `strings`).
- The debug APK used is `FH/spike/skel/build/app/outputs/flutter-apk/app-debug.apk`
  (the water app, x86_64 only, 77 MB).

### The commands the planner was given

```sh
FH=<repo>/data/flutter
A=$HOME/Android/Sdk
M=<repo>/engine/spikes/m16     # after this spike is merged
mkdir -p $FH/adb-home
F="env -i HOME=$FH/adb-home ANDROID_ADB_SERVER_PORT=5137 ANDROID_HOME=$A PATH=/usr/bin:/bin LANG=C.UTF-8"

# 0. Baseline: Jan's server and phone
adb devices -l                                   # note the serial (R5GL74GSVKN)
adb -s R5GL74GSVKN shell getprop ro.product.model

# 1. Plain factory server beside Jan's (the ADR's design)
$F $A/platform-tools/adb start-server
$F $A/platform-tools/adb devices -l              # does the factory server list the phone?
adb devices -l                                   # is the phone still "device" on Jan's server?
adb -s R5GL74GSVKN shell echo still-ok
$F $A/platform-tools/adb kill-server
adb devices -l; adb -s R5GL74GSVKN shell echo ok-after

# 2. The same with USB switched off
$F ADB_USB=0 ADB_MDNS=0 $A/platform-tools/adb start-server
$F $A/platform-tools/adb devices -l              # expect: empty
adb -s R5GL74GSVKN shell echo still-ok
$F $A/platform-tools/adb kill-server

# 3. The factory server in bwrap, no /dev/bus/usb, no /sys (cannot see USB at all)
bwrap --unshare-all --share-net --die-with-parent --new-session --clearenv \
  --tmpfs /tmp --proc /proc --dev /dev --ro-bind /usr /usr --symlink usr/lib /lib \
  --symlink usr/lib64 /lib64 --symlink usr/bin /bin --ro-bind /etc /etc \
  --ro-bind $A/platform-tools $A/platform-tools --bind $FH/adb-home $FH/adb-home \
  --setenv HOME $FH/adb-home --setenv PATH /usr/bin:/bin \
  -- $A/platform-tools/adb -P 5137 nodaemon server &
SRV=$!
$F $A/platform-tools/adb devices -l              # expect: empty
adb -s R5GL74GSVKN shell echo still-ok
kill $SRV; wait $SRV

# 4. The emulator run (item 6). emu.py refuses while a phone is on USB unless --phone-ok.
#    It uses HOME=FH/adb-home (section 3), so the factory's adbkey is made there.
python3 -I $M/emu.py start --phone-ok          # boot time; log in FH/spike/emulator.log
adb devices -l                                 # does Jan's server now show emulator-5584?
python3 -I $M/emu.py guard                     # serial, ro.kernel.qemu, ro.boot.qemu, emu avd name
python3 -I $M/emu.py run $FH/spike/skel/build/app/outputs/flutter-apk/app-debug.apk
                                               # airplane on, uninstall, install, am start -W, screencap until not flat
python3 -I $M/emu.py net                       # 127.0.0.1:8765 server on the host; toybox nc/ping/curl to
                                               # 10.0.2.2 from adb shell, airplane off then on; server stopped by pid
#    if 10.0.2.2 answers with airplane on: stop, then start again with
#    python3 -I $M/emu.py start --phone-ok -feature -Wifi -feature -MobileData   and repeat `net`
python3 -I $M/emu.py stop                      # emu kill, killpg by the saved pgid, adb kill-server on 5137
adb devices -l                                 # Jan's server: phone still there, no emulator
```

Without the phone plugged in, step 4 alone (without `--phone-ok`) is item 6 and needs no
one present.

## What contradicts ADR-019, and the smallest change

All of these, plus the planner's emulator and phone results, are folded into ADR-019
(section "Spike F (7 December)") and `docs/milestones/M16.criteria.md` (K1, K3, K4, K5,
K6, K8, C1, G3, W7, F) on 7 December.

1. **Section 5, "`--bind <file> <file>` each SDK file spike F finds written":** that does
   not work (a rename onto a bound file fails, and the build writes into the Gradle plugin
   and the plugin packages). Replace the line with: "`--tmpfs <sdk>/bin/cache`, each
   folder in it and `flutter_tools.snapshot` `--ro-bind` back, each other file copied in
   with `--file`; a per-command copy of `<sdk>/packages/flutter_tools/gradle` and of each
   Android plugin package (from `.flutter-plugins-dependencies`, only direct children of
   `<pub-cache>/hosted/pub.dev`), bound after the pub cache, in a scratch folder under the
   run's artifacts, removed after." The hash-list fallback is not needed.
2. **Section 4.1's `home/` row:** drop "debug keystore" (AGP writes it into the
   sandbox's throwaway root, a new one per build) and move `adbkey` out. `adb` and the
   emulator get `HOME=<flutter_home>/adb-home`, never bound into the sandbox (8.1 too).
   Section 15, rule 2: drop "and debug keystore".
3. **Section 4.2:** setup's first tool run (create, SDK writable, network) re-resolves
   `packages/flutter_tools` into the factory's pub cache. Add to the ready check (4.3):
   the copy's `packages/flutter_tools/.dart_tool/package_config.json` names
   `<flutter_home>/home/.pub-cache`. `ready.json` also lists the warmed Android plugins.
   Setup's build takes about 380 s; give it 900 s or more.
4. **Assumption A2 and 4.1:** "2.3 GB" becomes "about 7 GB (SDK 2.3, Gradle cache 4.1)",
   and setup takes "about 7 minutes". Each workspace holds up to 2 GB of build output.
5. **Section 5, network:** besides abstract Unix sockets, `--share-net` exposes **TCP on
   the host's loopback** (Jan's adb server on 5037 connected). The same reasoning applies
   (only the read-only SDK's code runs). Name it.
6. **Section 7.1, build:** `flutter build apk --debug --no-pub
   --target-platform=android-x64` (the emulator is x86_64): 44 s instead of 62 s, a
   77 MB APK instead of 163 MB, 0.8 GB `build/` instead of 2.0 GB.
7. **Section 7.1, analyze:** add `--no-fatal-infos` (else exit 1 on infos only), and parse
   `dart analyze --format=machine` from the same SDK (`<sdk>/bin/cache/dart-sdk/bin/dart
   --suppress-analytics analyze --format=machine`, same sandbox) rather than the bullet
   lines. Pipe-separated: `SEVERITY|TYPE|CODE|path|line|col|len|message`.
8. **Section 7.1, test parsing:** skip non-JSON lines. Passed = `success`, not
   `skipped`, not `hidden`. A widget test's failed expectation is `error`, not
   `failure`. A load error is the `loading <path>` test ending in `error`.
9. **Section 7.1, `needs a download`:** decide it before the build, from
   `.flutter-plugins-dependencies` versus the warmed set. Gradle's own message is broken
   in 9.5.
10. **Section 6.1:** the remove list is `README.md`, `.idea/`, `factory_app.iml`,
    `android/factory_app_android.iml`. `--empty` writes no `test/widget_test.dart`.
    Keep `material_ui` in `pubspec.yaml`.
11. **Section 9.2, `ENGINE_MADE`:** add `android/build/`. Drop `.flutter-plugins` (no
    longer written). Treat `android/app/src/main/java/io/flutter/plugins/
    GeneratedPluginRegistrant.java` as generated. Extensions: the skeleton brings `.jar`,
    `.bat`, `.iml` and `gradlew`.
12. **Section 8.1, the start:** add `-gpu swiftshader_indirect -feature -Vulkan` (the
    default host-Vulkan GPU kills the emulator when a Flutter app starts). Port 5584
    stays: Jan's server did not pick it up. Add `ADB_USB=0` and `ADB_MDNS=0` to the
    allow-listed environment.
13. **Section 8.3, first frame:** two consecutive identical, non-flat screenshots (one
    non-flat screenshot can catch the fade-in); start and first frame timeout 90 s.
14. **Section 8.4:** `emu kill` leaves the process group alive; `killpg` is needed, not
    optional.
15. **Section 5, `check_pubspec`:** `pubspec.lock` from `flutter create --no-pub` is
    JSON-shaped; parse it as YAML (which reads both).
