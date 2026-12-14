# ADR-020: The phone app lives in this repository (L12)

- **Status:** proposed, 8 December; a fresh read-only review (20 points) and the planner's
  decisions folded in the same day (see "Review (8 December)" at the end).
- **Ledger:** L12 ("The phone app lives in this repository"). Its keep, remove, settings
  and done-when lists are the specification. Jan, 8 December: "take the code from
  idea-to-repo and change it so that it doesn't reference my personal repos. then maybe
  label it app factory".
- **Brief:** sections 11 (one repository, `phone/` is Flutter; porting rule), 12 (his
  themes, icon recipe and pipeline stay home), 13 (phone changes are the last cut; run
  status and approvals on the phone are not in it), 14.
- **Builds on:** ADR-007 (the intake reads the ideas repository), ADR-013 section 4 (fixes
  and features from the `bugs` table). Neither changes. The reviewer checked the commit
  format of section 5 against the intake field by field.
- **Criteria:** `docs/milestones/M17.criteria.md`.
- **Read (8 December, read-only):** Idea to Repo at commit `f6dc56b` ("Open issues on each
  idea, from ideas.db's issues table"): 39 Dart files in `lib/` (11 078 lines), 18 files in
  `test/`, `pubspec.yaml`, `android/`, `assets/`, `tool/`, `README.md`, `idea-to-repo.md`.
  Its working tree has uncommitted changes; none of them is used here. On this machine a
  copy of `f6dc56b` runs `flutter analyze` in 3 s (warm) and `flutter test` in 83 s (95
  tests, 4 skipped).

## 0. Stop date and cuts

- **Stop date.** If C1 to C12 of `M17.criteria.md` are not merged by **Friday 11 December
  in the evening**, L12 stops and the factory uses Idea to Repo as it is, with the engine
  reading its repository (brief 13, the last item of the cut order). What is merged by
  then stays in `phone/` unused; nothing in the engine depends on it.
- **Cuts for time (planner, 8 December):**
  - the house-style pass (A10) covers only the new setup screen and code that is touched
    anyway; the other kept screens stay as copied;
  - Settings stays **one page with three sections** (Ideas repository, AI, Dictation), not
    a list of categories;
  - the ideas repository must be **created on GitHub with a README** (so it has a first
    commit and a `main` branch). The phone never handles an empty repository: no
    `PUT contents`, no 409 path, no `noMain` state. `ideas.db` is created through the same
    git-data commit on `main` as every other change (section 5).
- **Kept although it costs time:** the own model server with plain `http` to a private
  address. Jan's own server is exactly that.

## 1. The copy

- **From:** `git -C <path to idea-to-repo> archive f6dc56b -- lib test android
  pubspec.yaml pubspec.lock analysis_options.yaml`, unpacked into `phone/`. Never from the
  working tree. Idea to Repo is not changed.
- **Not copied:** `assets/icon/source.png` and `tool/make_icons.py` (his icon recipe stays
  home, brief 12), `docs/`, `README.md`, `idea-to-repo.md` (his idea text, hard rule 10),
  `.github/`, anything under `build/`. A new `phone/README.md` is written (section 3,
  "Setup notes").
- **A separate Flutter app** with its own `pubspec.yaml`, next to `desktop/`. It shares no
  Dart code with the desktop and none with the engine.
- **Names:**

  | What | Idea to Repo | App Factory |
  | --- | --- | --- |
  | Dart package (`pubspec.yaml` `name:`) | `idea_to_repo` | `app_factory_phone` |
  | `pubspec.yaml` `description:` | "Browse the ideas list, turn a pending idea into a GitHub repo, mark ideas done." | "Record an idea by voice or text and send it to App Factory's ideas repository." |
  | Android label (`AndroidManifest.xml`) | `Idea to Repo` | `App Factory` |
  | `MaterialApp.title`, home app bar | `Idea to Repo` | `App Factory` |
  | Application id and namespace | `com.janlycka.idea_to_repo` | `dev.appfactory.phone` |
  | Kotlin package folder | `kotlin/com/<owner>/idea_to_repo/` | `kotlin/dev/appfactory/phone/` |
  | Method channels | `idea_to_repo/downloads`, `idea_to_repo/model_files` | `app_factory/downloads`, `app_factory/model_files` |
  | Root widget | `IdeaToRepoApp` | `AppFactoryPhone` |
  | GitHub `User-Agent` | `idea-to-repo` | `app-factory-phone` |
  | OpenRouter `X-Title` | `Idea to Repo` | `App Factory` |
  | Speech model saved to a file | `idea-to-repo-speech-model.zip` | `app-factory-speech-model.zip` |
  | Download title | `Idea to Repo: speech model` | `App Factory: speech model` |
  | Commit trailer | `From Idea to Repo.` | `From the App Factory phone app.` |
  | Spec metadata line | `from the Idea to Repo app` | `from the App Factory phone app` |

  The id `dev.appfactory.phone` differs from the factory's own built apps
  (`dev.appfactory.factory_app`, ADR-019 section 6.1), so the emulator guard never mixes
  them up. Idea to Repo and App Factory can be installed side by side; they share no
  storage. **Note for L14:** `appfactory.dev` is a domain nobody here owns. Before a public
  release the id should move to a domain the publisher controls; changing it later means a
  new app on the phone (settings and drafts do not carry over).
- **The source comment.** Every copied file (Dart, Kotlin, test) starts with one line:
  `// Source: Idea to Repo, <path at f6dc56b> (commit f6dc56b).` A file changed after the
  copy keeps the line and adds `Changed for App Factory.` The line names no owner, so it
  never contains a personal repository name. Files written new carry no such line.
  The three Kotlin files' line names `<old package>` in place of the folder on purpose:
  the real path at `f6dc56b` holds Jan's name (close-out 8, 8 December).
- **Comments that name his things are rewritten plainly.** Comments in the copied code
  name his other apps as the place an idea came from ("as in calendar-app", "Ported from
  updraft", "From visual-explainer", "speak-draw", "sentence-completer"), his hardware
  ("Corsair HS80 on the Flip6") and him ("Jan's rule (1 Dec 2026, issue #6)", "(Jan, 30 Nov
  2026)"). Each is rewritten to say what the code does and why, without the name ("Android
  hands over silence from some Bluetooth headsets", "the navigation bar never covers page
  content"). The source line keeps the honest provenance: Idea to Repo.
- **Launcher icons:** `phone/android/app/src/main/res/mipmap-*/ic_launcher.png` are copied
  from a fresh `flutter create` (Flutter's default icon). Idea to Repo's adaptive icon is
  deleted: `mipmap-*/ic_launcher_foreground.png` (five files),
  `mipmap-anydpi-v26/ic_launcher.xml`, `values/ic_launcher_background.xml`.
  *Since 8 Dec 2026:* Jan chose A2's alternative, an App Factory icon (`icon_2026-12-08.png`
  in the repository root: a steel cog and two test tubes, a green and a violet one, mixing
  in an orange starburst). The phone has its own adaptive icon from it
  (`drawable-nodpi/ic_launcher_foreground.png`, background `#F3ECEB`) and new mipmaps; the
  desktop window uses it too. Only the PNGs are committed.
  *Since 12 Dec 2026:* a new icon, `icon_2026-12-12.png`: a smoked-glass speech bubble on a
  steel frame holding a 2×2 grid of glowing app tiles (blue, black, light grey, green) on deep
  navy. Phone adaptive background `#010E2F`; the desktop window's `assets/icon.png` is it at
  512 px. The 8 Dec icon stays in the root as history.
  *Since 13 Dec 2026:* `icon_2026-12-13.png` (Jan chose design 5 of ten): the Dashboard as
  a navy window with three plain shapes, a glass rail on the left, a glass card with a blue
  and violet glow at the top, a white card below; no detail, so it reads at 32 px. Phone
  adaptive background `#14213D` (the app's navy), the foreground the icon at two thirds.
  The tilted version of a detailed design (design 7) is kept as
  `icon_2026-12-13_backup-tilted.png`.
  *Since 14 Dec 2026:* `icon_2026-12-14.png` (Jan chose version A): design 5 with its top
  card in ink (`#070B16`, solid, a faint edge), as the Dashboard's production line since M61.
- **Manifest:** `android:allowBackup="false"` and `android:dataExtractionRules` pointing to
  `res/xml/data_extraction_rules.xml`, which excludes every domain from both cloud backup
  and device transfer (Android 12 and later ignore `allowBackup` for device transfer). The
  `https` VIEW query goes with `url_launcher`. `android:usesCleartextTraffic="true"` is set
  for the own server (section 4; the code refuses plain `http` to any public address).
- **The copy is committed reduced, not raw** (task 1, section 10): copied, renamed, every
  removal made, compiling and green. Every later change is an addition to that.

## 2. Every `lib/` file

Keep list (L12): **K1** record an idea by voice or text; **K2** shape it into a name and a
pitch; **K3** commit it to an ideas repository; **K4** send a fix or feature for an
existing app. Remove list: **R1** the repo-maker trigger; **R2** collaborators; **R3** the
Dreamer; **R4** any hard-coded repository name, owner, key or theme. **X** marks a feature
that is on neither list and goes because the engine never reads it (assumption A4). **N**
marks a comment that names his other apps, hardware or him, rewritten as in section 1.

| # | File (lines) | Decision | Serves | What changes |
| --- | --- | --- | --- | --- |
| 1 | `config.dart` (6) | remove | R4 | Keys compiled in with `--dart-define` (`GITHUB_TOKEN`, `OPENROUTER_API_KEY`). No key in any build (hard rule 9, L14). |
| 2 | `github/github_api.dart` (128) | keep, change | K3 | `User-Agent`. New guard: an allowlist of method and path for the configured repository, redirects not followed (section 8). `redirectedText` goes (only the factory's job logs used it). |
| 3 | `github/github_status.dart` (106) | remove | R1 | githubstatus.com check for the repo factory's Actions runs. |
| 4 | `github/house_themes.dart` (242) | remove | R4 | Reads `themes.db` from `someone/themes-app`. |
| 5 | `github/ideas_repo.dart` (509) | keep, change | K3, K4 | Keeps `pull`, `add`, `reportBug`, `readText`, `_commit` (read the head of `main`, new blob, tree, commit, move `main` with `force: false`, start over on 422, four tries). Goes: `change` (status), `rename`, `addInfo`, `setReferences`, `refs`, `issues`, `embeddings`, `saveEmbeddings`. New: `createIdeasDb` through `_commit` (section 5); a clock (`DateTime Function() now`) passed to every `todayString`. Trailer renamed. The Dreamer comment goes (R3). |
| 6 | `github/repo_factory.dart` (369) | remove | R1, R2 | Dispatches `someone/repo-maker`'s workflow, invites `janlyckabox`. |
| 7 | `ideas/bug.dart` (88) | keep, change | K4 | `RepoIssue` goes (the `issues` table is the repo factory's). Comments name neither the Dreamer nor the factory (R3). The state shown is "Sent" for every status. |
| 8 | `ideas/catalog.dart` (947) | keep, change | K1, K3, K4 | Keeps the list, search, the category filter, `refresh`, `add`, `reportBug`, `bugsOf`, busy and error state. Goes: `makeRepo`, `owner`, `repoUrl`, `updateSpec`, `syncIssues`, `issuesFailed`, `busyNotice`, `factoryLog`, `setStatus`, `rename`, `addInfo`, `setReferences`, `refs`, `finishedApps`, `issuesOf`, `similarTo`, embeddings. Gains the clock, passed to `todayString` for the bug section's date. About 300 lines stay. |
| 9 | `ideas/embeddings.dart` (213) | remove | X | "Probably already logged": an OpenRouter-only embeddings call and a table in `ideas.db`. |
| 10 | `ideas/idea.dart` (119) | keep, change | K3 | Comments only: the Dreamer, `personal/idea-to-repo.md` as the example path, "(Jan, 30 Nov 2026)" (N). Reads the same columns. |
| 11 | `ideas/ideas_db.dart` (574) | keep, change | K3, K4 | Keeps `readIdeas`, `addIdea`, `nextIdeaId`, `uniqueSlug`, `readBugs`, `addBug`, `_withFile`, `todayString` (already takes `now`). Goes: `applyChange`, `applyRename`, `renameSpec`, `recordAddition`, `recordRefs`, `readRefs`, `readIssues`, embeddings, `_flagUpdate`. New: `emptyIdeasDb()` (section 5) and `dumpSql()` for the golden (section 5). `uniqueSlug` treats `readme`, `claude`, `agents` as taken (the intake refuses those file names, hard rule 6). |
| 12 | `ideas/reference.dart` (58) | remove | X | References to other ideas and finished apps (`someone/box-app` as the example). |
| 13 | `main.dart` (191) | keep, change | all | Wires the kept parts only: no `RepoFactory`, `GitHubStatus`, `HouseThemes`, `Embedder`, built-in keys. The refiner is built from the model settings (section 4). Name, title, download title. First start (section 3). `keepClearOfSystemBars` stays; its "Jan's rule" comment and the calendar-app, visual-explainer and speak-draw comments are rewritten (N). |
| 14 | `new_idea/drafts.dart` (151) | keep, change | K1 | Comment "(Jan, 30 Nov 2026)" only (N). |
| 15 | `new_idea/idea_draft.dart` (115) | keep, change | K2, K4 | `AdditionDraft` goes. Example names in comments ("Idea to Repo", `idea-to-repo`) become invented ones. |
| 16 | `new_idea/idea_refiner.dart` (449) | keep, change | K2, K4 | Server, key and model from the settings, nothing built in (section 4). `refineAddition` goes. `'temperature': 0` goes from all three requests (Claude 5.x takes none; house style "Frequent bugs"). Prompts in a neutral person ("the person", "they"), not "a man" and "he". The OpenRouter-only error text names the server in use. The calendar-app comment (line 2) is rewritten (N). |
| 17 | `new_idea/mic_button.dart` (163) | keep, change | K1 | The calendar-app comment (line 1) only (N). |
| 18 | `new_idea/new_idea_screen.dart` (1276) | keep, change | K1, K2, K3, K4 | Keeps the new-idea mode and the report mode (fix or feature). Goes: the add-info mode, "Probably already logged" and its card. Send is offered only when the settings are complete (section 3); without them the idea is kept as a draft and a line says what is missing, with a button to Settings. The calendar-app comments (lines 3, 159, 694) are rewritten (N). Its SnackBars stay unless the line is touched anyway (cut, section 0). |
| 19 | `new_idea/spec_markdown.dart` (335) | keep, change | K3, K4 | Keeps `specMarkdown`, `longDate`, `bugSection`, `featureDescription`, `appendSection`. Goes: `additionSection`, `referencesSection` (with its `<path to project-maintainer>` line), `referencesUpdate`, `demotedBrief`. Metadata line renamed. `## His words` becomes `## In their words` (A9; the engine reads the whole file and parses no heading). Dates come from the idea's `loggedOn` and the caller's `todayString`, both driven by the injected clock. |
| 20 | `settings/settings.dart` (236) | keep, change | R2, R4 | Goes: `defaultIdeasRepo = 'someone/ideas'`, `defaultFactoryRepo = 'someone/repo-maker'`, `factoryRepo`, `privateRepos`, `seedSpec`, the built-in key fallbacks, the `collaborator_token` deletion. New fields and rules (section 3). |
| 21 | `speech/android_downloads.dart` (64) | keep, change | K1 | Channel name; the "Copied from calendar-app (Speak to Calendar)" comment (N). |
| 22 | `speech/dictation.dart` (155) | keep, change | K1 | "Ported from updraft" comment (N). |
| 23 | `speech/mic.dart` (90) | keep, change | K1 | "Ported from updraft" and "Corsair HS80 on the Flip6" comments (N). |
| 24 | `speech/model_download.dart` (278) | keep as is | K1 | |
| 25 | `speech/model_files.dart` (96) | keep, change | K1 | Channel name. |
| 26 | `speech/pieces.dart` (161) | keep, change | K1 | "Ported from updraft" comment (N). |
| 27 | `speech/speech_input.dart` (302) | keep, change | K1 | "Based on updraft's" comment (N). |
| 28 | `speech/speech_setup.dart` (271) | keep, change | K1 | Started after the setup page (section 3). Comments naming visual-explainer, sentence-completer and calendar-app (lines 6, 8, 172) are rewritten (N). |
| 29 | `speech/transcript_check.dart` (60) | keep, change | K1 | "Ported from updraft" comments (lines 2, 15) (N). |
| 30 | `speech/whisper.dart` (388) | keep, change | K1 | "Ported from updraft" comment (N). |
| 31 | `speech/whisper_model.dart` (279) | keep, change | K1 | The saved file's name; the "VAD pin from updraft" comment (N). The model URLs (public sherpa-onnx models on Hugging Face) and their sha256 pins stay. |
| 32 | `ui/dictated_field.dart` (205) | keep, change | K1 | `enableIMEPersonalizedLearning: false` (a private app; house style). Its SnackBar stays (cut). |
| 33 | `ui/home_screen.dart` (539) | keep, change | K1, K3 | The list, search and category chips stay. Goes: house themes, open-issue counts, the factory's notices, the "Dreamer may have logged" comment. New: a line "Set up: …" with a button while the settings are not complete. |
| 34 | `ui/house_theme_row.dart` (198) | remove | R4 | |
| 35 | `ui/idea_screen.dart` (761) | keep, change | K4 | Shows the title, pitch, category, status and the spec. Two buttons: **Send a fix**, **Ask for a feature**, with the line "The factory takes it only for an app it built from this idea." The idea's fixes and features sent, each labelled "Sent". Goes: Create repo, Mark done, the status menu, rename, link a repo (with its `someone/calendar-app` hint and the calendar-app comment at 309), references, house themes, open issues, Add info, the GitHub links (and with them `url_launcher`). |
| 36 | `ui/make_repo_sheet.dart` (343) | remove | R1, R2 | |
| 37 | `ui/references_screen.dart` (270) | remove | X | |
| 38 | `ui/settings_screen.dart` (298) | keep, change | R1, R4 | One page, three sections: **Ideas repository** (repository, token, Check), **AI** (server, address, key, model, Test connection), **Dictation** (language, speech model). The repo-maker field and its hints go. |
| 39 | `ui/status_chip.dart` (45) | keep as is | K3 | |

**Counts:** keep as is 2; keep and change 28; remove 9 (39 files). Most of the 28 changes
in the speech files are one comment each. The removed files hold 1 805 lines; the changed
files lose roughly 2 000 to 2 500 more, so about 7 000 of 11 078 lines stay.

**New files** (no source line): `lib/settings/first_start_screen.dart`,
`lib/llm/model_server.dart`, `lib/github/repo_setup.dart`,
`android/app/src/main/res/xml/data_extraction_rules.xml`, `phone/README.md`.

**Android:** `build.gradle.kts` (namespace, application id; the "as in calendar-app" comment
at line 44 rewritten), `AndroidManifest.xml` (section 1), the three Kotlin files (package,
channel names). `android/.gitignore` is copied as is (`key.properties`, `*.jks`,
`local.properties`).

**Tests** (`test/`, 18 files): kept and changed: `app_test`, `bugs_test`, `fake_github`
(no workflow, repos, collaborators or themes; login `someone`; a repository holding only a
README, for `createIdeasDb`), `fake_openrouter` (any base URL), `fixtures`, `github_test`,
`ideas_db_test`, `refiner_test`, `settings_test`, `live_refine_test` and `live_test`
(skipped without a key; repository from `IDEAS_REPO`, never `someone/ideas`). Kept as is:
`dictation_test`, `speech_setup_test`, `whisper_model_test`. Removed: `embeddings_test`,
`live_embeddings_test`, `house_themes_test`, `live_factory_test`. Fixture repositories
become `someone/<invented>`: `box-app`, `pamphlet-maker`, `calendar-app`, `tea-kettle`
(`app_test`, `github_test`) and `plate-manager` (`refiner_test`) become invented names
such as `someone/cloud-shelf`. The ideas in fixtures stay invented ("Rocket Garden").

### Every personal reference found, and where it goes

Searched for `janlycka`, `lycka`, e-mail addresses, `repo-maker`/`repo_factory`/
`RepoFactory`, `themes-app`/`HouseThemes`, `Dreamer`, `collaborat`, `idea_to_repo`,
`Idea to Repo`, the ideas repo's name, every folder name in his projects folder (his apps), and
his hardware.

| Reference | Where (lib, android, pubspec) | Goes how |
| --- | --- | --- |
| `someone/ideas` (default ideas repo) | `settings.dart:26` | removed; empty until set at first start |
| `someone/repo-maker` | `settings.dart:29`, `repo_factory.dart`, `make_repo_sheet.dart:14`, `settings_screen.dart` | removed with R1 |
| `janlyckabox` (collaborator account) | `repo_factory.dart:36`, `catalog.dart:468` | removed with R2 |
| `collaborator_token` (secure-storage key) | `settings.dart:150,191` | removed with R2 |
| `someone/themes-app`, `themes.db`, `housethemes://` | `house_themes.dart`, `house_theme_row.dart`, `main.dart:151`, `idea_screen.dart:38` | removed with R4 |
| `someone/story-app`, `janlycka/x` (log examples) | `repo_factory.dart:36`, `catalog.dart:468` | removed with the factory parts |
| `someone/box-app` (hint and example) | `references_screen.dart:104,234`, `reference.dart:31` | removed with the files |
| `someone/calendar-app` (hint), calendar-app for Speak-to-Calendar | `idea_screen.dart:211,309` | removed with "link a repo" |
| calendar-app / "Speak to Calendar" (provenance comments) | `main.dart:64`, `idea_refiner.dart:2`, `mic_button.dart:1`, `new_idea_screen.dart:3,159,694`, `android_downloads.dart:1`, `speech_setup.dart:172`, `build.gradle.kts:44` | rewritten (N) |
| visual-explainer, speak-draw, sentence-completer | `main.dart:75`, `speech_setup.dart:6,8` | rewritten (N) |
| updraft (provenance comments) | `dictation.dart:2`, `mic.dart:3`, `pieces.dart:2`, `speech_input.dart:3`, `transcript_check.dart:2,15`, `whisper.dart:2`, `whisper_model.dart:36` | rewritten (N) |
| `<path to project-maintainer>` | `spec_markdown.dart:296` | removed with `referencesSection` |
| "Corsair HS80 on the Flip6" (his headset and phone) | `speech/mic.dart:11` | rewritten (N) |
| "Jan's rule (1 Dec 2026, issue #6)", "(Jan, 30 Nov 2026)" | `main.dart:182`, `idea.dart:103`, `drafts.dart:3` | rewritten (N) |
| `pubspec.yaml` description (repo making, marking done) | `pubspec.yaml:2` | rewritten (section 1) |
| `com.janlycka.idea_to_repo` | `build.gradle.kts:8,19`, three Kotlin files | `dev.appfactory.phone` |
| `idea_to_repo/…` channels | `android_downloads.dart:12`, `model_files.dart:43`, Kotlin | `app_factory/…` |
| `Idea to Repo` / `idea-to-repo` / `idea_to_repo` | `main.dart:72,166`, `home_screen.dart:182`, `github_api.dart:40`, `embeddings.dart:73`, `idea_refiner.dart:72`, `ideas_repo.dart:392`, `spec_markdown.dart:52`, `whisper_model.dart:130`, `idea_draft.dart:14,17`, `idea.dart:46,70`, `pubspec.yaml:1`, manifest | renamed (section 1); examples in comments become invented names. Only the source line keeps "Idea to Repo". |
| The Dreamer (his logging agent) | `ideas_repo.dart:9`, `bug.dart:2-4`, `idea.dart:60`, `ideas_db.dart:17,437,461,475`, `spec_markdown.dart:2,129`, `home_screen.dart:60` | comments rewritten without it (R3); no code depends on it |
| `pending_update` (the Dreamer's and factory's flag) | `ideas_db.dart`, `idea.dart` | still read when the column is there (his existing `ideas.db`); never written |
| OpenRouter key and GitHub token compiled in | `config.dart` | removed (R4, hard rule 9) |
| Model `anthropic/claude-haiku-5.5` as a constant | `idea_refiner.dart:36` | no constant in the refiner; a suggestion pre-filled in the setup field (A7) |
| Teal seed colour `0xFF00796B` | `main.dart` | kept: the app's own colour, not one of his house themes (A2) |
| "a man", "he", "his" in the shaping prompts | `idea_refiner.dart` | neutral person (A9) |

In `test/`: `janlycka` as the fake login and owner of the fixture repositories
(`rocket-garden`, `voice-notes`, `box-app`, `story-app`, `pamphlet-maker`,
`front-door`, `tea-kettle`, `kgb`, `calendar-app`, `tea-timer`, `x`), `plate-manager` in
`refiner_test`, `janlyckabox` and `janlyckagrok` (collaborators), `someone/ideas` in
`live_test.dart`. All become `someone/<invented>` or go with the removed tests. No e-mail
address, phone number or key was found in `lib/`, `test/` or `android/`.

## 3. Settings on first start

**Order on the first launch,** one thing at a time (house style: never two prompts at
once):

1. The **Set up App Factory** page, first, before any permission prompt.
2. After **Done** or **Later** on that page: the mic permission.
3. After the permission is answered: the speech-model offer (size, mobile-data warning), as
   Idea to Repo does today.

**Later launches** open home. While anything is missing, home shows "Set up: <what is
missing>" with a button to the setup page. Ideas can be recorded and kept as drafts; Send
waits until the settings are complete.

**The setup page,** one row per step, each with a tick:

1. **Ideas repository:** `owner/name` (`^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$`, the engine's
   `_REPO`). No default. The page says: "Create it on GitHub first, private, with a
   README."
2. **GitHub token:** a fine-grained personal access token with **Repository access: Only
   select repositories → that one** and **Contents: Read and write** (Metadata: read comes
   with it). The page says how to make one, in four lines. A token that does not start
   with `github_pat_` (a classic token reaches every repository) is refused with the reason
   "a fine-grained token" (A6).
   **Check** (`RepoSetup.check()`):
   - `GET /repos/<owner>/<name>`: 404 → `notFound` ("not found, or the token cannot see
     it"); `permissions.push` false → `readOnly` ("the token cannot write");
   - `GET git/ref/heads/main`: missing → `notFound` with "the repository needs a `main`
     branch with a first commit (create it with a README)";
   - **the write probe** (close-out 1, 8 December): `permissions.push` shows the token's
     user's role, not a fine-grained token's grant, so a read-only token of the owner
     shows `true`. Check therefore sends one `POST git/blobs` with empty content (on the
     allowlist of section 8). An unreferenced blob changes nothing anyone sees; a 403
     "Resource not accessible by personal access token" → `readOnly`;
   - `ideas.db` not in `main`'s tree → `noIdeasDb`, and the row offers **Set up this
     repository** (`createIdeasDb()`, section 5);
   - otherwise `ready`.
   A write later refused with 403 "Resource not accessible by personal access token" is
   also shown as `readOnly`, with the same message, and clears the stored check. A
   Check that GitHub refuses (401 for a revoked token, another 403) or that cannot reach
   it also clears the stored check. A Check's result is stored or cleared only while the
   settings still name the repository and token it ran with.
   The app cannot prove the token reaches no other repository; the page says to pick
   "Only select repositories".
3. **Model for shaping:** where it runs: **OpenRouter** (key; base URL fixed to
   `https://openrouter.ai/api/v1`) or **Own server** (an OpenAI-style base URL such as
   Ollama's, LM Studio's or llama.cpp's; key optional). The model id, typed; for
   OpenRouter the field is pre-filled with `anthropic/claude-haiku-5.5` as a suggestion
   the person can change before saving. **Test connection** sends one tiny shaping request
   and shows the server's own reason on failure. Nothing about the model is built into the
   app.

**Complete** means all of: a repository; a token; `checkedRepo` equal to the repository
(the name that last passed Check, stored in `settings.json`, cleared whenever the
repository or the token changes); a model; for OpenRouter, the OpenRouter key; for an own
server, its address. `missing` lists each absent item in plain words ("the ideas
repository", "the GitHub token", "the repository check", "the model", "the OpenRouter
key", "the server's address").

**Storage.** The token and the model key go to `flutter_secure_storage` (Android
Keystore-backed), keys `github_token` and `model_key`; never in `settings.json`, never
shown again (the field says "Saved" and offers Replace and Remove), never in a log, an
error message, `toString` or `==` output (`AppSettings.toString` prints `<set>` or
`<not set>` for both; `==` compares them but its failure text in tests does not print
them). **The model key is cleared whenever the server kind or the server address
changes,** so an OpenRouter key never travels to an own server and the reverse. A
secure-storage read that throws counts as "not set" (as in Idea to Repo), and the page
then asks for the value again. `settings.json` (app support folder) holds `ideas_repo`,
`checked_repo`, `model_server` (`openrouter` | `own`), `server_url`, `model`,
`dictation_language`. An unreadable `settings.json` is moved aside to `settings.json.bad`
and the app starts with empty settings, keeping the secure values (house style "A saved
file that cannot be read"). Nothing is read from the environment or compiled in. No cloud
backup, no device transfer (section 1). Nothing of this is in the repository: tests use
`MemorySettingsStore` and invented values.

**Setup notes** (the setup page's help text and `phone/README.md`, same words):

1. Create a private repository on GitHub **with a README**.
2. Make a fine-grained token: only that repository, Contents read and write.
3. On the computer, before the first idea, set in the engine's `.env`
   `FACTORY_IDEAS_REPO=<owner>/<name>`, a read-only `GITHUB_TOKEN` for it, and
   `FACTORY_IDEAS_SINCE=idea-000`; or start the engine once after "Set up this
   repository" and before sending the first idea. Otherwise the first idea becomes the
   engine's starting point and is never pulled (section 5).
4. Install the app, open it, fill the three rows.

**Contract** (task 1 commits these as stubs; tasks 2 and 3 fill and use them):

```dart
enum ModelServerKind { openRouter, own }

class AppSettings {
  final String ideasRepo;           // '' until set
  final String checkedRepo;         // the repo that last passed Check; '' otherwise
  final String gitHubToken;         // secure storage only
  final ModelServerKind server;     // default openRouter
  final String serverUrl;           // '' for OpenRouter
  final String modelKey;            // secure storage only; optional for own
  final String model;               // '' until set
  final String dictationLanguage;   // en, de, fr, cs
  List<String> get missing;         // plain lines, empty when complete
  bool get complete;
  // toString and == never print gitHubToken or modelKey
}

enum RepoState { ready, noIdeasDb, notFound, readOnly, notFineGrained }

class RepoSetup {                   // lib/github/repo_setup.dart
  Future<RepoState> check();
  Future<void> createIdeasDb();     // only after check() said noIdeasDb
}

class ModelServer {                 // lib/llm/model_server.dart
  Uri get chatUrl;                  // <base>/chat/completions
  Map<String, String> headers();    // the key only for this server
  Future<String?> test();           // null when it answers; else the server's reason
}
```

`Catalog` keeps its constructor (a function that builds the backend at each use) plus a
`DateTime Function() now` (default `DateTime.now`), and its fields `all`, `filter`,
`query`, `loading`, `error`, `busyId`, `busyStep`, with `refresh()`,
`add(IdeaDraft, {required String words})`, `reportBug(Idea, BugDraft, {required BugKind
kind, required String words})`, `bugsOf(Idea)`. `IdeasRepo` gains the same `now`.

## 4. The model for shaping

`lib/llm/model_server.dart` is written new (Idea to Repo has OpenRouter only; calendar-app's
`ai_server.dart` may not be ported, brief 11). It follows the engine's ADR-004: OpenRouter
or an OpenAI-compatible server.

- The key goes only to the configured server's host. An OpenRouter key goes only to
  `openrouter.ai`. The key is cleared when the server changes (section 3).
- An own server's address must be `https://`, or `http://` to a private address
  (`10/8`, `172.16/12`, `192.168/16`, `127/8`, `localhost`, `*.local`). The manifest allows
  cleartext so that this works; the code refuses plain `http` to any other address before
  sending (A7).
- Requests carry `model`, `messages`, `response_format` (strict `json_schema`) and
  nothing else: no `temperature`, `top_p`, `top_k`, no `provider`. The phone keeps no
  costs.
- A 400 shows the server's own reason (house style "OpenRouter 400s").
- Three calls stay: shape a new idea (`refine`), shape a fix (`refineBug` with
  `BugKind.bug`), shape a feature (`BugKind.feature`). Each is one call per press; nothing
  runs in the background.

## 5. The commit format

The engine's intake (ADR-007 sections 1 to 3, "As built", and ADR-013 section 4;
`engine/src/app_factory/ideas.py`) reads exactly this, so the phone writes exactly this.

**Branch `main`.** `GitHubIdeasSource` resolves `GET /repos/{repo}/commits/main` and reads
`ideas.db` and spec files at that sha. The phone reads and commits on branch `main` only
(`IdeasRepo.branch` stays `'main'`, not a setting). Every write, including the first
`ideas.db`, goes through `_commit`: blob, tree on `main`'s tree, commit with `main`'s head
as parent, `PATCH git/refs/heads/main` with `force: false`.

**A new idea** is one commit that changes two files:

- `ideas.db`: a new row in the `ideas` table. The intake reads `id, path, status`
  (required) and `name, display_name, folder, logged_on` (optional):
  - `id` = `idea-NNN`, the next number, at least three digits (`nextIdeaId`; the intake's
    `IDEA_ID = ^idea-(\d{1,9})$`, normalised with `normalise_id` to `idea-{n:03d}`);
  - `status` = `'pending'` (the intake skips anything else: "not pending");
  - `folder` in `personal | portfolio | throwaway` (`FACTORY_IDEAS_FOLDERS`, default all
    three);
  - `path` = `<folder>/<slug>.md`, matching `SPEC_PATH =
    ^(personal|portfolio|throwaway)/[a-z0-9-]+\.md$`, starting with the row's own folder,
    and not named `readme.md`, `claude.md` or `agents.md` in any case (`REFUSED_NAMES`,
    hard rule 6). `uniqueSlug` gives `[a-z0-9-]`, at most 60 characters, and now treats
    those three names as taken (`readme-2`);
  - `name` and `display_name` = the shaped name (the run's title, cut to 200 characters by
    the intake); `logged_on` = `YYYY-MM-DD` from the injected clock;
  - plus the columns Idea to Repo writes and the intake ignores: `slug`, `summary` (the
    pitch), `updated_on`, `ledger_label`, `sort_order`.
- `<folder>/<slug>.md`: the spec (`specMarkdown`): `# <name>`, `> <pitch>`, the metadata
  bullets, `## Summary`, `## Still open` when something is flagged, `## In their words`
  with the transcript. The intake passes the whole file, cut to 20 000 characters, as the
  idea text; it parses no heading. Above 1 MB the idea is skipped, so the phone refuses to
  send a spec above 900 KB.

**A fix or a feature** is one commit that adds a row to the `bugs` table: `idea_id` (the
idea's id), `title`, `description`, `reported_on`, `status = 'open'`, `kind` = `bug` or
`feature`. The intake takes rows with status `open` or `synced` and kind `bug` (becomes a
`fix` run) or `feature`, above its request baseline, and only when that idea's run belongs
to an app; the text is the title, a blank line and the description, cut to 4 000
characters. A fix also appends a dated `## Bug (…)` section to the idea's spec (as Idea to
Repo does); a feature leaves the spec alone. The engine never reads that section (the idea
was pulled already); it is a record for the person.

**The first `ideas.db`.** The repository is created on GitHub with a README, so `main`
exists. When `main`'s tree has no `ideas.db`, **Set up this repository** commits one
(`createIdeasDb()`, through `_commit`, message `Set up ideas.db`), before any idea. It is
`emptyIdeasDb()`: the `ideas` table exactly as in Idea to Repo's `test/fixtures.dart`
(`id TEXT PRIMARY KEY, name, slug, folder CHECK (personal|portfolio|throwaway), path,
summary, status CHECK (pending|in_progress|done|merged), merged_into, repo_url, logged_on,
updated_on, note, display_name, ledger_label, rank, sort_order`) and the empty `bugs` table
(`_createBugs`, with `kind`). Both tables, no rows. If `main` moved and the new tree has an
`ideas.db`, the commit stops with "the repository already has ideas.db" and changes
nothing; an existing `ideas.db` is never replaced. Why a separate, empty first commit:

- the engine's first successful poll fixes its baseline at the highest `idea-NNN` it sees
  and pulls nothing. Seeing an empty table, the baseline is 0 and `idea-001` arrives. If
  the first idea came with the database, it would become the baseline and never arrive;
- the request baseline is fixed the first time the poll sees a `bugs` table. An empty one
  makes it 0, so the first fix or feature arrives too.

The engine must therefore poll once between the set-up commit and the first idea, or be
started with `FACTORY_IDEAS_SINCE=idea-000` (setup notes, section 3; already in
`.env.example`, whose comment gains one line saying so).

**The test that feeds the phone's output to the intake.** Chosen: **a Dart-side golden
that an engine test reads.**

- `phone/test/intake_golden_test.dart` drives the real code over `FakeGitHub` (a
  repository holding only `README.md` on `main`), `fake_openrouter` with fixed replies,
  and a fixed clock (`now: () => DateTime(2026, 12, 9, 10)`, passed to `IdeasRepo` and
  `Catalog`, which reaches `todayString()` and, through `logged_on`, `longDate`). It goes
  through `RepoSetup.createIdeasDb()`, `Catalog.add` (invented "Tea Counter",
  `throwaway`), `Catalog.reportBug` with `BugKind.feature`, then with `BugKind.bug`. After
  each it writes the repository's files at `main`'s head under
  `phone/test/golden/intake/<state>/`: `1-setup`, `2-idea`, `3-feature`, `4-fix`. Every
  file is written as it is, except `ideas.db`, which is written as `ideas.sql`
  (`dumpSql()`):
  - first the `CREATE` statements from `sqlite_master`, tables ordered by name;
  - then one `INSERT INTO <table> VALUES (…);` per row, tables ordered by name, rows by
    `rowid`;
  - values: `NULL` as `NULL`, integers bare, reals with Dart's `toString`, text in single
    quotes with `'` doubled and newlines kept as they are;
  - one statement per line, each ending with `;` (a text value with a newline continues
    the statement on the next line), a final newline.
  Run normally, the test compares and fails on any difference; with `UPDATE_GOLDENS=1` it
  rewrites the files.
- `engine/tests/test_m17_phone_intake.py` uses **one** temporary folder for the whole
  test. For each state in turn it copies that state's files over the folder (so a file
  from an earlier state stays, as in the repository), builds `ideas.db` from `ideas.sql`
  with the standard `sqlite3` module (`executescript`), removes `ideas.sql`, and polls the
  folder with one `LocalIdeasSource` and one `IdeasService` (the scripted engine, no
  network), so the baselines persist between states as they would in use. It asserts:
  state 1 fixes baseline 0 and request baseline 0 and pulls nothing; state 2 pulls
  `idea-001` with the title "Tea Counter" and the spec file's text, and `path_problem` is
  None; a person's start makes a run that reaches the spec approval; state 3 gives one
  `requests_in` row of kind `feature` on that run's app, state 4 one of kind `fix`. No
  poll records an error.
- **Why this direction.** The phone writes and the engine reads, so each side tests what it
  owns with its own tools: `just check` needs no Flutter inside pytest and no Python inside
  `flutter test`. Text goldens show up in a review diff, and they need no exception to the
  `*.db` line in `.gitignore`. A stored `.db` would differ byte for byte between SQLite
  versions. If the phone's output changes, the Dart test fails until the golden is
  rewritten, and the rewritten golden then runs through the engine test in the same
  commit. The reverse (an engine fixture the Dart test reads) would test the engine's idea
  of the format, not the phone's.

## 6. Dependencies

Kept (all from Idea to Repo's `pubspec.yaml` and `pubspec.lock` at `f6dc56b`, same
versions): `material_ui`, `http`, `path_provider`, `sqlite3`, `flutter_secure_storage`,
`sherpa_onnx 2.0.1`, `record 7.1.2`, `crypto` (the speech model's sha256 pins); dev:
`flutter_test`, `flutter_lints`. Removed: `url_launcher` (GitHub links and house themes
go), `cupertino_icons` (not used). **New: none.** Brief 11 says "Apps: Flutter, as in Jan's
other apps"; every package is already in his apps. No Python dependency changes.

## 7. `just check`, and time

Two lines in the `check` recipe, after the desktop's:

```
cd phone && {{flutter}} analyze
cd phone && {{flutter}} test
```

The live tests skip themselves without their key (`OPENROUTER_API_KEY`, `GITHUB_TOKEN`,
`IDEAS_REPO`), as in Idea to Repo, so `just check` never spends money or touches GitHub.
Time on this machine: Idea to Repo's own suite takes 83 s for 95 tests and analyze 3 s
warm; the copy has fewer tests (about 70), so about one minute more per `just check`. The
first run on a new machine needs `flutter pub get` with network once.

## 8. Hard rules, and what the app may not do

- **Rule 9 (keys).** No key or token in the repository, in a test fixture (invented
  values, never shaped like a real one: canaries such as `github_pat_canary1`, under 20
  characters after the prefix, so the clean scan's patterns cannot match them), or
  compiled into a build (`config.dart` and `--dart-define` keys go). On the phone, keys
  live in secure storage only, are cleared when the model server changes, and never
  appear in `toString`. The GitHub token goes only through the guard below; the model key
  only to its server. `engine/tests/test_m17_phone_clean.py` scans the phone's files for
  token shapes.
- **Rule 10 (private material).** Nothing of Jan's ideas: `idea-to-repo.md`, the source
  `docs/` and his `ideas.db` are not copied; fixtures and goldens are invented; comments
  naming his apps and hardware are rewritten. The live write-up names only the idea id.
  No cloud backup or device transfer of the app's data.
- **Rule 6 (data).** The phone writes text the engine treats as data. The reserved file
  names never appear as a spec path (section 5).
- **The GitHub guard** (`GitHubApi`, tested in `phone/test/github_guard_test.dart`). Host
  fixed to `https://api.github.com`; redirects are not followed (`followRedirects =
  false`; a 3xx is an error, the token never goes to the `Location`). `owner/name` is
  compared case-insensitively with the configured repository; a path with `..`, `%2F` or
  `%2f`, or a query other than `ref=main` and `recursive=1`, is refused. Only these
  requests leave, everything else is refused before sending:

  | Method | Path under `repos/<owner>/<name>` |
  | --- | --- |
  | GET | (the repository itself) |
  | GET | `git/ref/heads/main` |
  | GET | `git/commits/<sha>`, `git/trees/<sha>`, `git/blobs/<sha>` |
  | GET | `contents/<path>` |
  | POST | `git/blobs`, `git/trees`, `git/commits` (Check's write probe is an empty blob, section 3) |
  | PATCH | `git/refs/heads/main`, with a body whose `force` is `false` |

- **What the app may not do,** each a consequence of that list: write to or read any
  repository but the configured one; create, delete or rename repositories; run
  workflows; invite collaborators; push code; publish anything; change an idea's status;
  force a branch; write any branch but `main`. It does not approve specs or start runs
  (approvals from the phone are parked). It talks to three hosts only: `api.github.com`,
  the model server, and Hugging Face for the speech model.

## 9. Not included

- Run status on the phone (brief 13 "should", first in the cut order).
- Approvals from the phone; pairing by QR code (parked).
- Release downloads (L14); store publishing; iPhone; an owned domain for the application
  id (noted for L14, section 1).
- Marking ideas done, renaming, adding information to an idea, references, duplicate
  detection, open issues, house themes (A4).
- An empty GitHub repository (no README): the setup notes ask for one with a README.
- The house-style pass beyond the setup page and touched code; settings as categories
  (section 0).
- Migrating Idea to Repo's settings or drafts into the new app.
- The desktop's Linux id `dev.lycka.app_factory_desktop` contains Jan's surname. Outside
  L12; noted for Jan. Renamed to `dev.appfactory.desktop` on 12 December (question 104).
- Any change to Idea to Repo, the ideas repository, or Jan's pipeline (parked).

## 10. Work split

Three builder tasks, each in its own worktree. Task 1 merges first and leaves a reduced app
that compiles and passes its tests; tasks 2 and 3 then run side by side and **only add**.

| Task | Files (only these) | Criteria |
| --- | --- | --- |
| **1. Copy, rename, remove, stub** | everything under `phone/` as first copied. Makes **every** removal in **every** file: the nine `lib/` files and four tests; their imports and uses; `url_launcher` imports and calls; `refineAddition`, `AdditionDraft` and their users; the old settings fields (`factoryRepo`, `privateRepos`, `seedSpec`, built-in keys, the collaborator key); the `Catalog`, `IdeasRepo` and `ideas_db` functions section 2 removes; the screens' controls that called them. Renames (section 1), the source line, the rewritten comments (N), icons, manifest, `data_extraction_rules.xml`, `pubspec.yaml`. Commits the section-3 contract as **stubs** (`AppSettings` with its new fields and `missing`/`complete`, `RepoState`, `RepoSetup` and `ModelServer` throwing `UnimplementedError`, `Catalog`/`IdeasRepo` taking `now`) and `FakeGitHub`'s additions (login `someone`, README-only repository, request log). `justfile`. Engine tests `test_m17_phone_copy.py`, `test_m17_phone_clean.py`, `test_m17_phone_removed.py`, `test_m17_justfile.py`. | C1 to C4 |
| **2. Data, settings, model, the format** | Fills, without removing anything: `phone/lib/github/*`, `phone/lib/ideas/*`, `phone/lib/settings/settings.dart`, `phone/lib/llm/model_server.dart`, `phone/lib/new_idea/idea_refiner.dart`, `idea_draft.dart`, `spec_markdown.dart`; tests `github_guard_test`, `model_server_test`, `repo_setup_test`, `commit_format_test`, `intake_golden_test` and `test/golden/`, `refiner_test`, `settings_test`, `ideas_db_test`, `bugs_test`, `github_test`, `fake_openrouter`, `fixtures`; `.env.example` (one comment line); `engine/tests/test_m17_phone_intake.py` | C5 to C12 |
| **3. Screens** | Fills: `phone/lib/main.dart`, `phone/lib/ui/*`, `phone/lib/settings/first_start_screen.dart`, `phone/lib/new_idea/new_idea_screen.dart`, `phone/lib/speech/speech_setup.dart`, `phone/README.md`; tests `app_test`, `first_start_test`, `requests_test`, `speech_setup_test` | C13 to C16 |

`fake_github.dart` belongs to task 1; if task 2 needs more from it, it asks the planner
rather than editing it. The planner integrates and runs `just check`. The live check (L1 to
L3) is Jan's. Stop date: section 0.

## Assumptions for Jan

Each is taken as written unless Jan says otherwise.

- **A1. Names.** Package `app_factory_phone`, label "App Factory", id
  `dev.appfactory.phone` (an unowned domain; to change before L14). *Alternative:*
  `dev.lycka.app_factory_phone`, like the desktop's Linux id (but that carries his name).
- **A2. Look.** Flutter's default launcher icon for now; Idea to Repo's teal seed colour
  stays (it is not one of his house themes; the house-theme rule is for his own apps).
  *Alternative:* draw an App Factory icon (only the finished PNGs committed, the recipe
  stays home) and use the desktop's indigo seed.
- **A3. The folders stay** `personal`, `portfolio`, `throwaway`, and the `ideas.db` schema
  stays Idea to Repo's, because the intake reads exactly these. The copy therefore also
  works on an existing Idea to Repo ideas repository. *Alternative:* neutral categories,
  which needs an engine change (ADR-007's `SPEC_PATH`).
- **A4. More goes than L12 lists:** marking done and other status changes, renaming, Add
  info, references, "Probably already logged", open issues, linking a repo. They are on
  neither list, and the engine never reads them after it pulled an idea. *Alternative:*
  keep Add info (it appends to the spec; the engine would not see it).
- **A5. Fix and feature are offered on every idea.** The phone cannot know which ideas the
  factory built (the engine writes nothing back, ADR-007), so the screen says "The factory
  takes it only for an app it built from this idea." *Alternative:* the engine writes a
  status back to the ideas repository (a new write path and a new token permission).
- **A6. Fine-grained tokens only.** A classic token is refused. The app checks that it can
  read and write the repository; it cannot prove the token reaches nothing else.
  *Alternative:* accept a classic token with a warning.
- **A7. Two model servers:** OpenRouter, or an own server (`https`, or `http` only to a
  private address), written new after ADR-004. The model field is pre-filled with
  `anthropic/claude-haiku-5.5` for OpenRouter as a suggestion. *Alternative:* OpenRouter
  only (smaller, but not the house style, and not his own server).
- **A8. The repository is created with a README; the phone adds an empty `ideas.db` in its
  own commit,** and the live check sets `FACTORY_IDEAS_SINCE=idea-000` on the engine.
  *Alternative:* the phone also handles an empty repository (`PUT contents`), cut for
  time.
- **A9. Neutral wording.** Prompts say "the person" and "they"; the spec heading
  `## His words` becomes `## In their words`. The engine reads neither. *Alternative:* keep
  the wording identical to his own ideas.
- **A10. House style only where code is touched anyway:** the new setup page follows it
  (one prompt at a time, messages in place, no personalised keyboard learning, nothing
  under the navigation bar); copied screens keep their SnackBars; settings stay one page.
  *Alternative:* the full pass (categories, no SnackBars anywhere), left for L15.
- **A11. The live check uses a fresh, private ideas repository,** not `someone/ideas`, so
  it proves the app depends on none of his repositories and his own pipeline (the Dreamer,
  repo-maker) does not act on the test idea. *Alternative:* point it at `someone/ideas`.
- **A12. Release builds stay signed with the debug key,** as in Idea to Repo, and are
  installed with `adb install -r`. Real signing comes with L14.
- **A13. Cleartext only for the own server.** The manifest keeps
  `android:usesCleartextTraffic="true"` (one switch for the whole app); only the own model
  server may use `http`, and only at a private address (section 4); GitHub and Hugging
  Face are always `https` (fixed URLs in the code). *Alternative:* a network security
  config listing the private ranges (cannot name a LAN address ahead of time).

## Review (8 December)

A fresh read-only reviewer read this record and `M17.criteria.md`, confirmed the commit
format against the intake field by field, and raised 20 points. The planner accepted all
of them and decided the cuts in section 0. Where each went:

| # | Point | Where it went |
| --- | --- | --- |
| 1 | Task 1 makes every removal, leaves a reduced app that compiles and passes, commits the contract stubs and `FakeGitHub`'s additions; tasks 2 and 3 only add; the SnackBar check moves from C3 to C14 | section 10; section 1 "committed reduced"; M17 C3, C14 |
| 2 | Scans over `git ls-files phone/` plus untracked files that are not ignored | M17 C1, C2, C3 |
| 3 | Clear the model key when server kind or address changes | section 3 "Storage", section 4, section 8; M17 C6, C9 |
| 4 | The guard as an allowlist of method and path; case-insensitive owner/name; no redirects; tests for DELETE and PATCH on the repository and a 301 | section 8 table; M17 C5 |
| 5 | More references: calendar-app / Speak to Calendar, visual-explainer, speak-draw, the headset and phone, fixture repository names, the pubspec description | section 2 table and reference table (also updraft, sentence-completer and project-maintainer, found while checking); section 1; M17 C2 word list |
| 6 | Launcher icons from a fresh `flutter create`; delete the adaptive icon files | section 1 "Launcher icons"; M17 C3 |
| 7 | `complete` needs the OpenRouter key and a passed repository check (`checked_repo`, cleared on change) | section 3 "Complete", contract; M17 C6, C13 |
| 8 | A 403 on the first write is `readOnly` too; L1 checks read-only with a read-only token | section 3 step 2; M17 C7, L1 |
| 9 | Branch `main` everywhere; (planner) a README-created repository, `ideas.db` through the git-data commit, no `PUT`/409/`noMain` | section 0, section 3, section 5 "Branch main" and "The first ideas.db"; A8; M17 C7 |
| 10 | C12 with one temporary folder, each state copied over it in turn | section 5; M17 C12 |
| 11 | The golden goes through `createIdeasDb`, `Catalog.add`, `Catalog.reportBug`; `ideas.sql` format specified; an injected clock named per file | section 5 "The test…"; section 2 rows 5, 8, 11, 19; contract; M17 C11 |
| 12 | C10: case-insensitive `\b(he\|his\|him\|himself)\b` over every prompt of all three requests | M17 C10 |
| 13 | First start: setup page first, then the mic permission, then the speech-model offer, one at a time; later launches open home with a "Set up" line | section 3 "Order on the first launch"; M17 C13, C16 |
| 14 | Stop date and cuts | section 0; section 9; A8, A10 |
| 15 | Canaries under 20 characters after `github_pat_` | section 8 rule 9; M17 C2, C5, C6 |
| 16 | `AppSettings.toString` and `==` never print the token or key | section 3 "Storage", contract; M17 C6 |
| 17 | `dataExtractionRules` excluding everything; a failing secure-storage read means "not set" | section 1 "Manifest"; section 3 "Storage"; M17 C3, C6 |
| 18 | Request state labelled "Sent"; C15 makes no other claim about it | section 2 rows 7, 35; M17 C15 |
| 19 | Rewrite "Jan, <date>" comments and the pubspec description; L14 note on the unowned domain | section 1 (names table, "Comments…", "Note for L14"); section 2; A1 |
| 20 | `FACTORY_IDEAS_SINCE=idea-000` (or one poll before the first idea) in the setup notes and README | section 3 "Setup notes"; section 5; section 10 task 3 (`phone/README.md`); M17 C14 |
