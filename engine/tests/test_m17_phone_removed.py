"""M17 C3: the parts of Idea to Repo that ADR-020 removes are gone from phone/.

The removed files, the icon recipe and the adaptive icon; new launcher icons; no backup or
device transfer; no dependency beyond ADR-020 section 6; no call to the removed GitHub APIs.
"""

import hashlib
import re
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
PHONE = ROOT / "phone"
RES = "android/app/src/main/res"
ANDROID_NS = "{http://schemas.android.com/apk/res/android}"

REMOVED = (
    "lib/config.dart",
    "lib/github/github_status.dart",
    "lib/github/house_themes.dart",
    "lib/github/repo_factory.dart",
    "lib/ideas/embeddings.dart",
    "lib/ideas/reference.dart",
    "lib/ui/house_theme_row.dart",
    "lib/ui/make_repo_sheet.dart",
    "lib/ui/references_screen.dart",
    "test/embeddings_test.dart",
    "test/live_embeddings_test.dart",
    "test/house_themes_test.dart",
    "test/live_factory_test.dart",
    "assets/icon/source.png",
    "tool/make_icons.py",
    "idea-to-repo.md",
)
# Idea to Repo's adaptive icon: its background colour and its foreground's place. The App
# Factory icon (8 Dec 2026) has an adaptive icon of its own at the same paths.
OLD_BACKGROUND = "#5A3216"
OLD_FOREGROUND = "@mipmap/ic_launcher_foreground"
DENSITIES = ("hdpi", "mdpi", "xhdpi", "xxhdpi", "xxxhdpi")

# sha256 of mipmap-*/ic_launcher.png at Idea to Repo's f6dc56b (its own icon).
OLD_ICONS = {
    "hdpi": "172ca49c05d8519069cb9c7f883e1385e1c8b5aeed926ba0b69134bff95fb90c",
    "mdpi": "3344d95ddc75121086200a4addbcdc5938189a98ab0ecbfd085cb2d5e18475e1",
    "xhdpi": "0ce916268dce43bc1f45d604d55fc6ab0f9cc7abb721889165c92328bbac79fe",
    "xxhdpi": "0a41eeed988b1d9181326154dda684ed21dd3f27e1ae045fdb01a81cdd3d6a0f",
    "xxxhdpi": "81446ef653623989a9182051646d1002dd7d0835f12ab151a0c7e7917f2d1947",
}

# Every domain a data extraction rule can name.
DOMAINS = {
    "root",
    "file",
    "database",
    "sharedpref",
    "external",
    "device_root",
    "device_file",
    "device_database",
    "device_sharedpref",
}

# ADR-020 section 6.
ALLOWED_DEPENDENCIES = {
    "flutter",
    "material_ui",
    "http",
    "path_provider",
    "sqlite3",
    "flutter_secure_storage",
    "sherpa_onnx",
    "record",
    "crypto",
}
ALLOWED_DEV_DEPENDENCIES = {"flutter_test", "flutter_lints"}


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


def test_removed_files_are_not_among_the_phone_files() -> None:
    files = phone_files()
    assert len(files) > 40, "the phone's files were not found"
    assert [f for f in REMOVED if f in files] == []
    assert [f for f in files if f == "docs" or f.startswith("docs/")] == []
    foreground = re.compile(rf"{RES}/mipmap-[^/]+/ic_launcher_foreground\.png")
    assert [f for f in files if foreground.fullmatch(f)] == []
    background = PHONE / RES / "values/ic_launcher_background.xml"
    if background.exists():
        assert OLD_BACKGROUND.lower() not in background.read_text().lower()
    adaptive = PHONE / RES / "mipmap-anydpi-v26/ic_launcher.xml"
    if adaptive.exists():
        assert OLD_FOREGROUND not in adaptive.read_text()


def test_launcher_icons_are_new() -> None:
    files = set(phone_files())
    for density in DENSITIES:
        rel = f"{RES}/mipmap-{density}/ic_launcher.png"
        assert rel in files, rel
        digest = hashlib.sha256((PHONE / rel).read_bytes()).hexdigest()
        assert digest != OLD_ICONS[density], rel


def test_no_backup_and_no_device_transfer() -> None:
    manifest = ET.parse(PHONE / "android/app/src/main/AndroidManifest.xml").getroot()
    application = manifest.find("application")
    assert application is not None
    assert application.get(f"{ANDROID_NS}allowBackup") == "false"
    rules_ref = application.get(f"{ANDROID_NS}dataExtractionRules")
    assert rules_ref is not None
    assert rules_ref.startswith("@xml/")
    rules = ET.parse(PHONE / RES / "xml" / (rules_ref.removeprefix("@xml/") + ".xml")).getroot()
    assert rules.tag == "data-extraction-rules"
    for section in ("cloud-backup", "device-transfer"):
        node = rules.find(section)
        assert node is not None, section
        assert node.findall("include") == [], section
        excluded = {e.get("domain") for e in node.findall("exclude") if e.get("path") == "."}
        assert excluded == DOMAINS, section


def test_dependencies_are_only_those_of_the_adr() -> None:
    pubspec = yaml.safe_load((PHONE / "pubspec.yaml").read_text(encoding="utf-8"))
    deps = set(pubspec["dependencies"])
    dev = set(pubspec["dev_dependencies"])
    assert "url_launcher" not in deps | dev
    assert "cupertino_icons" not in deps | dev
    assert deps <= ALLOWED_DEPENDENCIES
    assert dev <= ALLOWED_DEV_DEPENDENCIES
    assert pubspec["dependencies"]["sherpa_onnx"] == "2.0.1"
    assert pubspec["dependencies"]["record"] == "7.1.2"


def test_no_dart_file_calls_the_removed_apis() -> None:
    dart = [f for f in phone_files() if f.startswith("lib/") and f.endswith(".dart")]
    assert dart
    found = []
    for rel in dart:
        text = (PHONE / rel).read_text(encoding="utf-8")
        for needle in ("actions/workflows", "/collaborators", "/embeddings", "url_launcher"):
            if needle in text:
                found.append(f"{rel}: {needle}")
    assert found == []
