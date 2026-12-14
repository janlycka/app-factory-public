"""M17: the phone's live Dart tests run only with LIVE=1 (close-out 4).

A key in the environment alone (GITHUB_TOKEN, OPENROUTER_API_KEY) must not make
`just check` call GitHub or a paid model: each live test also needs LIVE=1, and
says so at the top of its file.
"""

import re
from pathlib import Path

import pytest

PHONE_TEST = Path(__file__).resolve().parents[2] / "phone" / "test"
LIVE_FILES = ["live_test.dart", "live_refine_test.dart"]


def skip_expressions(text: str) -> list[str]:
    """Each `skip:` argument, up to the comma that ends it at depth zero."""
    out = []
    for m in re.finditer(r"\bskip:", text):
        depth, i = 0, m.end()
        while i < len(text):
            c = text[i]
            if c in "([{":
                depth += 1
            elif c in ")]}":
                if depth == 0:
                    break
                depth -= 1
            elif c == "," and depth == 0:
                break
            i += 1
        out.append(text[m.end() : i])
    return out


@pytest.mark.parametrize("name", LIVE_FILES)
def test_live_tests_need_live_1(name: str) -> None:
    text = (PHONE_TEST / name).read_text(encoding="utf-8")
    skips = skip_expressions(text)
    assert skips, f"{name} has no skip condition"
    for skip in skips:
        assert re.search(r"Platform\.environment\['LIVE'\]\s*!=\s*'1'", skip), skip
    header = "\n".join(line for line in text.splitlines()[:8] if line.startswith("//"))
    assert "LIVE=1" in header, f"{name} does not say LIVE=1 at the top"


def test_every_live_file_is_listed() -> None:
    found = sorted(p.name for p in PHONE_TEST.glob("live*_test.dart"))
    assert found == sorted(LIVE_FILES)
