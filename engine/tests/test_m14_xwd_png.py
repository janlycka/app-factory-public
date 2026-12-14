"""`tools/xwd_png.py` (M14, ADR-018 section 5): a synthetic XWD becomes the right PNG."""

import importlib.util
import struct
import sys
import zlib
from pathlib import Path

import pytest

SPEC = importlib.util.spec_from_file_location(
    "xwd_png", Path(__file__).parents[2] / "tools" / "xwd_png.py"
)
assert SPEC and SPEC.loader
xwd_png = importlib.util.module_from_spec(SPEC)
sys.modules["xwd_png"] = xwd_png
SPEC.loader.exec_module(xwd_png)

# 3 x 2 pixels, rows top first.
PIXELS = [
    [(255, 0, 0), (0, 255, 0), (0, 0, 255)],
    [(1, 2, 3), (250, 128, 7), (255, 255, 255)],
]


def make_xwd(
    bpp: int = 32,
    msb_first: bool = False,
    masks: tuple[int, int, int] = (0xFF0000, 0xFF00, 0xFF),
    pad: int = 4,
    ncolors: int = 2,
    pixmap_format: int = 2,
) -> bytes:
    """An XWD as `xwd -id` writes it: header, window name, colour map, padded rows."""
    width, height = len(PIXELS[0]), len(PIXELS)
    nb = bpp // 8
    bytes_per_line = width * nb + pad
    name = b"App Factory\x00"
    header_size = 100 + len(name)
    fields = [0] * 25
    fields[0], fields[1], fields[2], fields[3] = header_size, 7, pixmap_format, 24
    fields[4], fields[5] = width, height
    fields[7] = 1 if msb_first else 0
    fields[11], fields[12], fields[13] = bpp, bytes_per_line, 4
    fields[14], fields[15], fields[16] = masks
    fields[17], fields[18], fields[19] = 8, 256, ncolors
    fields[20], fields[21] = width, height
    out = bytearray(struct.pack(">25I", *fields) + name + b"\x07" * (12 * ncolors))
    for row in PIXELS:
        for r, g, b in row:
            value = 0
            for colour, mask in zip((r, g, b), masks, strict=True):
                value |= (colour << ((mask & -mask).bit_length() - 1)) & mask
            out += value.to_bytes(nb, "big" if msb_first else "little")
        out += b"\xee" * pad
    return bytes(out)


def decode_png(data: bytes) -> tuple[int, int, bytes]:
    """Width, height and RGB bytes of a filter-0 RGB PNG (what the tool writes)."""
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    pos, idat, width, height = 8, b"", 0, 0
    while pos < len(data):
        (length,) = struct.unpack(">I", data[pos : pos + 4])
        kind, body = data[pos + 4 : pos + 8], data[pos + 8 : pos + 8 + length]
        (crc,) = struct.unpack(">I", data[pos + 8 + length : pos + 12 + length])
        assert crc == zlib.crc32(kind + body) & 0xFFFFFFFF
        if kind == b"IHDR":
            width, height, depth, colour = struct.unpack(">IIBB", body[:10])
            assert (depth, colour) == (8, 2)
        elif kind == b"IDAT":
            idat += body
        pos += 12 + length
    raw = zlib.decompress(idat)
    stride = width * 3 + 1
    rows = [raw[y * stride : (y + 1) * stride] for y in range(height)]
    assert all(r[0] == 0 for r in rows)
    return width, height, b"".join(r[1:] for r in rows)


def expected() -> bytes:
    return bytes(c for row in PIXELS for px in row for c in px)


@pytest.mark.parametrize(
    ("bpp", "msb_first", "masks"),
    [
        (32, False, (0xFF0000, 0xFF00, 0xFF)),
        (32, True, (0xFF0000, 0xFF00, 0xFF)),
        (24, False, (0xFF0000, 0xFF00, 0xFF)),
        (32, False, (0xFF, 0xFF00, 0xFF0000)),
    ],
)
def test_an_xwd_becomes_the_same_pixels_as_png(
    tmp_path: Path, bpp: int, msb_first: bool, masks: tuple[int, int, int]
) -> None:
    src, dst = tmp_path / "v.xwd", tmp_path / "v.png"
    src.write_bytes(make_xwd(bpp=bpp, msb_first=msb_first, masks=masks))
    assert xwd_png.main([str(src), str(dst)]) == 0
    assert decode_png(dst.read_bytes()) == (3, 2, expected())


@pytest.mark.parametrize(
    "data",
    [
        make_xwd(bpp=16, masks=(0xF800, 0x7E0, 0x1F)),
        make_xwd(pixmap_format=1),
        make_xwd(masks=(0xFF0000, 0xFF00, 0xF0)),
        make_xwd()[:-20],
        b"not an xwd",
    ],
)
def test_other_files_are_refused_plainly(tmp_path: Path, data: bytes) -> None:
    src, dst = tmp_path / "v.xwd", tmp_path / "v.png"
    src.write_bytes(data)
    assert xwd_png.main([str(src), str(dst)]) == 1
    assert not dst.exists()
