"""S0-S9 (M14 criteria, ADR-018 section 5): the screenshots of the touched screens exist
under `docs/screens/M14/`, each a PNG at least 800 px wide and at most 250 KB. Only these
three things are checked; what the screens show is looked at by the planner at milestone
close."""

import struct
from pathlib import Path

import pytest

SCREENS = Path(__file__).resolve().parents[2] / "docs" / "screens" / "M14"
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
MIN_WIDTH = 800
MAX_BYTES = 250 * 1024

NAMES = {
    "S1": ["run-view.png"],
    "S2": ["details-stages.png", "details-trace.png"],
    "S3": ["result-approval.png", "result-approval-details.png"],
    "S4": ["app-page.png"],
    "S5": ["trace-unknown-cost.png"],
    "S6": ["rulebook.png"],
    "S7": ["rule-detail.png"],
    "S8": ["settings-stages.png"],
    "S9": ["apps-trust-few.png", "apps-trust.png"],
}
ALL = [(crit, name) for crit, names in NAMES.items() for name in names]


def png_width(data: bytes) -> int:
    """The width from a PNG's IHDR chunk (the first chunk, right after the signature)."""
    assert data[:8] == PNG_SIGNATURE, "not a PNG"
    length, kind = struct.unpack(">I4s", data[8:16])
    assert kind == b"IHDR" and length == 13, "no IHDR first"
    return struct.unpack(">I", data[16:20])[0]


@pytest.mark.parametrize(("criterion", "name"), ALL, ids=[n for _, n in ALL])
def test_the_screenshot_exists_is_wide_enough_and_small(criterion: str, name: str) -> None:
    path = SCREENS / name
    assert path.is_file(), f"{criterion}: {name} missing"
    data = path.read_bytes()
    assert len(data) <= MAX_BYTES, f"{criterion}: {name} is {len(data)} bytes"
    assert png_width(data) >= MIN_WIDTH, f"{criterion}: {name} is narrower than {MIN_WIDTH}"


def test_the_width_reader_refuses_what_is_not_a_png() -> None:
    with pytest.raises(AssertionError):
        png_width(b"GIF89a" + bytes(30))
