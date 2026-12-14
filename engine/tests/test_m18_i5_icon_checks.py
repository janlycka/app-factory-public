"""I5 (ADR-021 section 4): what the image model sends is used only if it is a PNG, square,
512 to 2048 px, at most 4 MB, bit depth 8, colour type 2, 6 or 3 with `PLTE`, not
interlaced. Anything else, a JPEG included, gets the fixed line and no icon."""

import pytest

from app_factory import icons
from icon_fakes import JPEG, png


@pytest.mark.parametrize(
    "data",
    [
        png(1024),
        png(512),
        png(2048, ctype=6, corner=(1, 2, 3, 255)),
        png(600, ctype=3),
    ],
)
def test_i5_good_pngs_pass(data: bytes) -> None:
    assert icons.png_problem(data) is None


@pytest.mark.parametrize(
    ("data", "why"),
    [
        (JPEG, "jpeg"),
        (b"GIF89a" + b"\x00" * 100, "not a png"),
        (png(1024, height=1000), "not square"),
        (png(511), "too small"),
        (png(2049), "too large"),
        (png(1024, depth=16), "bit depth"),
        (png(1024, ctype=0), "grey"),
        (png(1024, ctype=4), "grey alpha"),
        (png(1024, ctype=3, palette=False), "palette without PLTE"),
        (png(1024, interlace=1), "interlaced"),
        (b"\x89PNG\r\n\x1a\n", "no IHDR"),
    ],
)
def test_i5_anything_else_is_refused(data: bytes, why: str) -> None:
    assert icons.png_problem(data) is not None, why


def test_i5_over_4_mb_is_refused() -> None:
    big = png(1024, extra=icons_chunk(b"tEXt", b"x" * (4 * 1024 * 1024)))
    assert len(big) > icons.PNG_MAX_BYTES == 4 * 1024 * 1024
    assert icons.png_problem(big) is not None


def icons_chunk(kind: bytes, data: bytes) -> bytes:
    import struct
    import zlib

    body = kind + data
    return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))


def test_i5_a_jpeg_is_named_as_such() -> None:
    assert icons.png_problem(JPEG) == icons.JPEG_PROBLEM


def test_i5_the_fixed_line() -> None:
    assert icons.NO_USABLE == "the image model sent no usable icon"
    assert icons.line_for(icons.NO_USABLE, had_icon=False) == (
        "The image model sent no usable icon; the app keeps Flutter's icon."
    )
    assert icons.NO_IMAGE_MODEL == (
        "Your model server offers no image model; the app keeps Flutter's icon."
    )


def png_with(ctype: int, corner: tuple[int, ...]) -> bytes:
    return png(512, ctype=ctype, corner=corner)


def test_i5_the_top_left_pixel_is_read_through_the_filter() -> None:
    assert icons.top_left(png_with(2, (18, 52, 86))) == "#123456"
    assert icons.top_left(png_with(6, (255, 0, 16, 255))) == "#FF0010"
    assert icons.top_left(png_with(3, (171, 205, 239))) == "#ABCDEF"
    # a transparent corner is shown over white
    assert icons.top_left(png_with(6, (0, 0, 0, 0))) == "#FFFFFF"


# --- review fix 1: a PNG whose pixels cannot be read is no usable icon ---


def _with_chunks(*chunks: tuple[bytes, bytes], size: int = 512, ctype: int = 3) -> bytes:
    import struct

    header = struct.pack(">IIBBBBB", size, size, 8, ctype, 0, 0, 0)
    out = b"\x89PNG\r\n\x1a\n" + icons_chunk(b"IHDR", header)
    for kind, data in chunks:
        out += icons_chunk(kind, data)
    return out + icons_chunk(b"IEND", b"")


def corrupt_idat() -> bytes:
    return _with_chunks((b"IDAT", b"\x00\x01not zlib at all" * 10), ctype=2)


def palette_past_plte() -> bytes:
    import zlib

    rows = (b"\x00" + bytes([5]) * 512) * 512  # index 5, a palette of one colour
    return _with_chunks((b"PLTE", bytes((1, 2, 3))), (b"IDAT", zlib.compress(rows)))


@pytest.mark.parametrize("make", [corrupt_idat, palette_past_plte])
def test_i5_fix1_unreadable_pixels_are_refused(make: object) -> None:
    data = make()  # type: ignore[operator]
    assert icons.png_problem(data) is not None
