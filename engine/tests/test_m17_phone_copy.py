"""M17 C1: the copy of Idea to Repo in phone/ and its names (ADR-020 sections 1 and 2).

Every Dart and Kotlin file among the phone's files starts with the source line naming a
path that existed at commit f6dc56b, or is in the list of new files. The phone's files are
`git ls-files phone/` plus untracked files that are not ignored.
"""

import re
import subprocess
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
PHONE = ROOT / "phone"

# Dart and Kotlin files at Idea to Repo's commit f6dc56b that the copy keeps (ADR-020
# section 2). The source repository is not read. The Kotlin package folder at f6dc56b
# named its owner, so the source line writes it as `<old package>` (C2 forbids the name).
SOURCE_PATHS = frozenset(
    {
        "android/app/src/main/kotlin/<old package>/MainActivity.kt",
        "android/app/src/main/kotlin/<old package>/ModelFiles.kt",
        "android/app/src/main/kotlin/<old package>/SystemDownloads.kt",
        "lib/github/github_api.dart",
        "lib/github/ideas_repo.dart",
        "lib/ideas/bug.dart",
        "lib/ideas/catalog.dart",
        "lib/ideas/idea.dart",
        "lib/ideas/ideas_db.dart",
        "lib/main.dart",
        "lib/new_idea/drafts.dart",
        "lib/new_idea/idea_draft.dart",
        "lib/new_idea/idea_refiner.dart",
        "lib/new_idea/mic_button.dart",
        "lib/new_idea/new_idea_screen.dart",
        "lib/new_idea/spec_markdown.dart",
        "lib/settings/settings.dart",
        "lib/speech/android_downloads.dart",
        "lib/speech/dictation.dart",
        "lib/speech/mic.dart",
        "lib/speech/model_download.dart",
        "lib/speech/model_files.dart",
        "lib/speech/pieces.dart",
        "lib/speech/speech_input.dart",
        "lib/speech/speech_setup.dart",
        "lib/speech/transcript_check.dart",
        "lib/speech/whisper.dart",
        "lib/speech/whisper_model.dart",
        "lib/ui/dictated_field.dart",
        "lib/ui/home_screen.dart",
        "lib/ui/idea_screen.dart",
        "lib/ui/settings_screen.dart",
        "lib/ui/status_chip.dart",
        "test/app_test.dart",
        "test/bugs_test.dart",
        "test/dictation_test.dart",
        "test/fake_github.dart",
        "test/fake_openrouter.dart",
        "test/fixtures.dart",
        "test/github_test.dart",
        "test/ideas_db_test.dart",
        "test/live_refine_test.dart",
        "test/live_test.dart",
        "test/refiner_test.dart",
        "test/settings_test.dart",
        "test/speech_setup_test.dart",
        "test/whisper_model_test.dart",
    }
)

# Written new (ADR-020 section 2 "New files", and the new tests of M17.criteria.md):
# no source line.
NEW_FILES = frozenset(
    {
        "lib/settings/first_start_screen.dart",
        "lib/llm/model_server.dart",
        "lib/github/repo_setup.dart",
        "test/github_guard_test.dart",
        "test/repo_setup_test.dart",
        "test/commit_format_test.dart",
        "test/model_server_test.dart",
        "test/intake_golden_test.dart",
        "test/first_start_test.dart",
        "test/requests_test.dart",
        # M19 (ADR-022 section 3): Settings as categories, written new.
        "lib/ui/settings_pages.dart",
        "test/settings_categories_test.dart",
        "test/m21_confirmations_test.dart",
        # M21: waiting for the catalog by the real clock, written new.
        "test/settle_catalog.dart",
        # M50: the phone in the desktop's look and Settings' search, written new.
        "lib/ui/kit.dart",
        "lib/ui/settings_search.dart",
        "test/m50_kit_test.dart",
        "test/m50_ideas_test.dart",
        "test/m50_new_idea_test.dart",
        "test/m50_settings_test.dart",
        "test/m50_details_test.dart",
        "test/m55_list_test.dart",
        # M55: the composer shared by New idea and the details page, written new.
        "lib/new_idea/composer.dart",
        "lib/new_idea/dictation.dart",
        "lib/new_idea/cards.dart",
        "test/m55_details_voice_test.dart",
    }
)

SOURCE_LINE = re.compile(
    r"^// Source: Idea to Repo, (?P<path>\S+(?: package>/\S+)?) \(commit f6dc56b\)\."
)
KOTLIN_DIR = "android/app/src/main/kotlin/dev/appfactory/phone"


def phone_files() -> list[str]:
    """Paths relative to phone/: tracked, plus untracked that are not ignored."""
    out: set[str] = set()
    for extra in ([], ["--others", "--exclude-standard"]):
        listed = subprocess.run(
            ["git", "ls-files", "-z", *extra, "phone/"],
            cwd=ROOT,
            capture_output=True,
            check=True,
        ).stdout.decode()
        out.update(p for p in listed.split("\0") if p)
    return sorted(p.removeprefix("phone/") for p in out if (ROOT / p).is_file())


def _own_source_path(rel: str) -> str:
    if rel.startswith(KOTLIN_DIR + "/"):
        return "android/app/src/main/kotlin/<old package>/" + rel.rsplit("/", 1)[1]
    return rel


def test_every_dart_and_kotlin_file_names_its_source_or_is_new() -> None:
    files = [f for f in phone_files() if f.endswith((".dart", ".kt"))]
    assert files, "no Dart or Kotlin file among the phone's files"
    problems = []
    for rel in files:
        first = (PHONE / rel).read_text(encoding="utf-8").split("\n", 1)[0]
        match = SOURCE_LINE.match(first)
        if rel in NEW_FILES:
            if match:
                problems.append(f"{rel}: a new file carries a source line")
            continue
        if not match:
            problems.append(f"{rel}: no source line and not in the list of new files")
            continue
        named = match.group("path")
        if named not in SOURCE_PATHS:
            problems.append(f"{rel}: names {named}, which is not a kept path at f6dc56b")
        elif _own_source_path(rel) in SOURCE_PATHS and named != _own_source_path(rel):
            problems.append(f"{rel}: names {named}, not its own path")
    assert problems == []


def test_pubspec_name_and_description() -> None:
    pubspec = yaml.safe_load((PHONE / "pubspec.yaml").read_text(encoding="utf-8"))
    assert pubspec["name"] == "app_factory_phone"
    assert pubspec["description"] == (
        "Record an idea by voice or text and send it to App Factory's ideas repository."
    )


def test_android_ids_and_label() -> None:
    gradle = (PHONE / "android/app/build.gradle.kts").read_text(encoding="utf-8")
    assert re.search(r'^\s*namespace = "dev\.appfactory\.phone"$', gradle, re.M)
    assert re.search(r'^\s*applicationId = "dev\.appfactory\.phone"$', gradle, re.M)
    manifest = (PHONE / "android/app/src/main/AndroidManifest.xml").read_text(encoding="utf-8")
    assert 'android:label="App Factory"' in manifest
    assert len(re.findall(r"android:label=", manifest)) == 1


def test_kotlin_files_sit_in_the_new_package() -> None:
    kotlin = [f for f in phone_files() if f.endswith(".kt")]
    assert sorted(kotlin) == [
        f"{KOTLIN_DIR}/MainActivity.kt",
        f"{KOTLIN_DIR}/ModelFiles.kt",
        f"{KOTLIN_DIR}/SystemDownloads.kt",
    ]
    for rel in kotlin:
        text = (PHONE / rel).read_text(encoding="utf-8")
        assert re.search(r"^package dev\.appfactory\.phone$", text, re.M), rel


def test_method_channels_in_dart_and_kotlin() -> None:
    def text_of(rel: str) -> str:
        return (PHONE / rel).read_text(encoding="utf-8")

    assert "'app_factory/downloads'" in text_of("lib/speech/android_downloads.dart")
    assert "'app_factory/model_files'" in text_of("lib/speech/model_files.dart")
    assert '"app_factory/downloads"' in text_of(f"{KOTLIN_DIR}/SystemDownloads.kt")
    assert '"app_factory/model_files"' in text_of(f"{KOTLIN_DIR}/ModelFiles.kt")
    channels = set()
    for rel in phone_files():
        if rel.endswith((".dart", ".kt")):
            channels.update(re.findall(r"""["']([a-z_]+)/[a-z_]+["']""", text_of(rel)))
    assert "idea_to_repo" not in channels
