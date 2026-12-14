"""M16 R2 (ADR-019 sections 4, 5, 8, 10, 18): the README has a "Phone apps (Flutter)"
section. It says what is needed (an outside builder, `bwrap`, the Android SDK, the
command that makes the AVD, `factory flutter setup`); that the build runs in a sandbox,
offline except `pub get`, with the factory's own Flutter copy read-only; that the app is
installed only on the factory's own emulator; that the target comes from the idea
("Flutter", "Android" or "phone app"); the 90-minute and $10 caps; and what is not
included (iPhone, store, real phones). Its status line names M16. The README keeps its
one mermaid block, and no other part still says it builds web tools only.

The README has no single "Status line" any more (see `test_m11_r1_readme.py`): the
section's own status line is read as the one the criterion means.

Final pass (12 December): the set-up detail moved from the README to `docs/phone-apps.md`,
and the README's section keeps a few plain lines and a link to it. The section is read as
the README's section followed by that page."""

import re
from pathlib import Path

from app_factory import nodes
from app_factory.config import Settings

REPO = Path(__file__).resolve().parents[2]
README = REPO / "README.md"
PHONE_APPS = REPO / "docs" / "phone-apps.md"
AVD = (
    'avdmanager create avd -n factory-test -k "system-images;android-36;google_apis;x86_64"'
    " -d pixel_7"
)


def _text() -> str:
    return README.read_text(encoding="utf-8")


def _section(text: str, heading: str) -> str:
    start = text.index(f"## {heading}\n")
    end = text.find("\n## ", start + 1)
    return text[start : end if end != -1 else len(text)]


def _phone(text: str) -> str:
    """The README's "Phone apps (Flutter)" section, then `docs/phone-apps.md`."""
    readme = _section(text, "Phone apps (Flutter)")
    assert "docs/phone-apps.md" in readme
    return readme + "\n" + PHONE_APPS.read_text(encoding="utf-8")


def _flat(s: str) -> str:
    return " ".join(s.split())


def test_the_section_says_what_is_needed() -> None:
    section = _phone(_text())
    flat = _flat(section)
    assert "outside builder" in flat and "OpenCode or Claude Code" in flat
    assert "`bwrap`" in section and "bubblewrap" in flat
    assert "Android SDK" in flat
    assert AVD in section
    assert "factory flutter setup" in section
    assert "/dev/kvm" in section


def test_it_says_how_the_build_is_kept_in() -> None:
    flat = _flat(_phone(_text()))
    assert "sandbox" in flat
    assert "offline" in flat and "`pub get`" in flat
    assert "its own copy of Flutter" in flat and "read-only" in flat
    assert "only on the factory's own emulator" in flat
    assert "airplane mode" in flat


def test_the_target_comes_from_the_idea() -> None:
    flat = _flat(_phone(_text()))
    assert '"Flutter", "Android" or "phone app"' in flat
    assert "start a new idea" in flat
    # the same words the engine looks for
    for word in ("Flutter", "Android", "phone app"):
        assert nodes.target_of(f"a {word} for my notes") == nodes.FLUTTER


def test_the_caps_match_the_engine() -> None:
    flat = _flat(_phone(_text()))
    s = Settings.from_env({})
    assert s.flutter_max_seconds == 90 * 60 and s.flutter_max_cost_usd == 10.0
    assert "90 minutes" in flat and "$10" in flat
    assert "FACTORY_FLUTTER_MAX_SECONDS" in flat and "FACTORY_FLUTTER_MAX_COST_USD" in flat


def test_what_is_not_included() -> None:
    flat = _flat(_phone(_text()))
    assert "iPhone" in flat
    assert "store" in flat
    assert "real phone" in flat


def test_the_status_line_names_m16() -> None:
    section = _phone(_text())
    status = [line for line in section.splitlines() if line.startswith("**Status")]
    assert len(status) == 1
    assert "M16" in status[0]


def test_the_rest_of_the_readme_agrees() -> None:
    text = _text()
    assert len(re.findall(r"```mermaid\n", text)) == 1
    not_do = _flat(_section(text, "What it does not do"))
    assert "Other kinds of app are planned" not in not_do
    assert "phone apps" in not_do.casefold()
    three = _flat(_section(text, "Three ways to build"))
    assert "Outside builders build small web tools only" not in three
    assert "Phone apps (Flutter)" in three
