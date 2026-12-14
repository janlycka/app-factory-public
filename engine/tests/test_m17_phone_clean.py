"""M17 C2: no phone file names Jan's repositories, accounts, apps, devices or themes, and none
holds a key (ADR-020 sections 2 and 8).

The phone's files are `git ls-files phone/` plus untracked files that are not ignored. The
test proves itself: a temporary file with one forbidden word, and one with a token-shaped
string, each added to a copy of the list, turn the scan red.
"""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

# ADR-020 / M17 C2. Case-insensitive; a term that begins or ends with a word character is
# matched at a word boundary there. A plural `s` counts too, so `collaborators` is found.
FORBIDDEN = (
    "janlycka",
    "lycka",
    "repo" + "-factory",
    "repo_factory",
    "RepoFactory",
    "house" + "-themes",
    "house_themes",
    "HouseTheme",
    "themes.db",
    "housethemes://",
    "Dreamer",
    "collaborator",
    "idea_to_repo",
    "com.janlycka",
    "ics" + "-maker",
    "ics_maker",
    "Speak to Calendar",
    "Speak-to-Calendar",
    "visual-explainer",
    "speak-draw",
    "sentence-completer",
    "updraft",
    "project-maintainer",
    "Corsair",
    "HS80",
    "Flip6",
    "paper" + "-box",
    "pamphlet-maker",
    "kgb",
    "voice-notes",
    "front-door",
    "tea-kettle",
    "plate-manager",
    "bar" + "-stories",
    "Jan's",
    "(Jan,",
)

EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
TOKENS = (
    re.compile(r"github_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"),
    re.compile(r"sk-or-[A-Za-z0-9-]{20,}"),
)
# A key compiled into a build.
COMPILED_IN = (re.compile(r"String\.fromEnvironment"), re.compile(r"--dart-define"))


def _pattern(term: str) -> re.Pattern[str]:
    body = re.escape(term)
    start = r"\b" if re.match(r"\w", term) else ""
    end = r"s?\b" if re.search(r"\w$", term) else ""
    return re.compile(start + body + end, re.IGNORECASE)


PATTERNS = [(term, _pattern(term)) for term in FORBIDDEN]


def phone_files() -> list[Path]:
    """Tracked files under phone/, plus untracked files that are not ignored."""
    out: set[str] = set()
    for extra in ([], ["--others", "--exclude-standard"]):
        listed = subprocess.run(
            ["git", "ls-files", "-z", *extra, "phone/"],
            cwd=ROOT,
            capture_output=True,
            check=True,
        ).stdout.decode()
        out.update(p for p in listed.split("\0") if p)
    return sorted(ROOT / p for p in out if (ROOT / p).is_file())


def scan(paths: list[Path]) -> list[str]:
    """One line per finding: the file and what was found (never the matched text of a token)."""
    findings = []
    for path in paths:
        data = path.read_bytes()
        if b"\0" in data:  # a binary file (an icon)
            continue
        text = data.decode("utf-8", errors="replace")
        for term, pattern in PATTERNS:
            if pattern.search(text):
                findings.append(f"{path}: {term}")
        if EMAIL.search(text):
            findings.append(f"{path}: an e-mail address")
        for pattern in TOKENS:
            if pattern.search(text):
                findings.append(f"{path}: a token-shaped string ({pattern.pattern})")
        for pattern in COMPILED_IN:
            if pattern.search(text):
                findings.append(f"{path}: a key compiled in ({pattern.pattern})")
    return findings


def test_the_phone_files_are_clean() -> None:
    files = phone_files()
    assert len(files) > 40, "the phone's files were not found"
    assert scan(files) == []


def test_a_forbidden_word_turns_it_red(tmp_path: Path) -> None:
    planted = tmp_path / "planted.dart"
    planted.write_text("// as in Ics-Maker's settings page\n", encoding="utf-8")
    findings = scan([*phone_files(), planted])
    assert findings == [f"{planted}: " + "ics" + "-maker"]


def test_a_token_turns_it_red(tmp_path: Path) -> None:
    planted = tmp_path / "planted.dart"
    planted.write_text("const t = 'github_pat_" + "a1" * 15 + "';\n", encoding="utf-8")
    findings = scan([*phone_files(), planted])
    assert len(findings) == 1
    assert findings[0].startswith(f"{planted}: a token-shaped string")


def test_the_canaries_are_not_token_shaped() -> None:
    for canary in ("github_pat_canary1", "sk-or-canary1", "ghp_canary1"):
        assert not any(p.search(canary) for p in TOKENS), canary


def test_word_matching() -> None:
    found = {term for term, p in PATTERNS if p.search("the collaborators of Jan's kgb app")}
    assert found == {"collaborator", "Jan's", "kgb"}
    assert not any(p.search("background, Dreamy, oslyckan, janet's") for _, p in PATTERNS)
    assert EMAIL.search("write to someone@example.com") is not None
    assert EMAIL.search("@override\n  void f() {}") is None
