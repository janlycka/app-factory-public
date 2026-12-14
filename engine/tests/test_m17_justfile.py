"""M17 C4: `just check` runs the phone's analyze and tests (ADR-020 section 7)."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def check_recipe() -> list[str]:
    """The `check` recipe's command lines, stripped, in order."""
    lines = (ROOT / "justfile").read_text(encoding="utf-8").splitlines()
    start = lines.index("check:")
    body = []
    for line in lines[start + 1 :]:
        if not line.startswith((" ", "\t")):
            break
        body.append(line.strip())
    return body


def test_check_runs_the_phone_after_the_desktop() -> None:
    body = check_recipe()
    desktop_analyze = body.index("cd desktop && {{flutter}} analyze")
    desktop_test = body.index("cd desktop && {{flutter}} test")
    phone_analyze = body.index("cd phone && {{flutter}} analyze")
    phone_test = body.index("cd phone && {{flutter}} test")
    assert desktop_analyze < desktop_test < phone_analyze < phone_test


def test_each_phone_step_is_its_own_line() -> None:
    body = check_recipe()
    phone = [line for line in body if "phone" in line]
    assert phone == ["cd phone && {{flutter}} analyze", "cd phone && {{flutter}} test"]
