"""An `xwd -id <window>` dump to a PNG, with the standard library only (ADR-018 section 5).

Reads a ZPixmap XWD of 24 or 32 bits per pixel whose red, green and blue masks are whole
bytes (TrueColor, as XWayland writes it) and writes an 8-bit RGB PNG (`zlib`, `struct`).
Anything else is refused with a plain message. Adapted from the planner's scratch script
`xwd2png.py` (7 December), which used Pillow; Pillow is not in the stack.

Usage: `python3 tools/xwd_png.py in.xwd out.png`
"""

import struct
import sys
import zlib
from pathlib import Path

HEADER_FIELDS = 25
ZPIXMAP = 2


class XwdError(ValueError):
    """The file is not an XWD this tool reads."""


def _byte_index(mask: int, nbytes: int, msb_first: bool) -> int:
    """Where a one-byte colour mask sits inside a pixel of `nbytes` bytes."""
    for k in range(nbytes):
        if mask == 0xFF << (8 * k):
            return nbytes - 1 - k if msb_first else k
    raise XwdError(f"colour mask {mask:#x} is not one whole byte")


def read_xwd(data: bytes) -> tuple[int, int, bytes]:
    """`(width, height, rgb)`: rgb holds `width * height * 3` bytes, rows top first."""
    if len(data) < HEADER_FIELDS * 4:
        raise XwdError("file too short for an XWD header")
    h = struct.unpack(">25I", data[: HEADER_FIELDS * 4])
    header_size, pixmap_format, width, height = h[0], h[2], h[4], h[5]
    byte_order, bits_per_pixel, bytes_per_line = h[7], h[11], h[12]
    red, green, blue, ncolors = h[14], h[15], h[16], h[19]
    if pixmap_format != ZPIXMAP:
        raise XwdError(f"pixmap format {pixmap_format}, only ZPixmap (2) is read")
    if bits_per_pixel not in (24, 32):
        raise XwdError(f"{bits_per_pixel} bits per pixel, only 24 or 32 are read")
    nb = bits_per_pixel // 8
    msb = byte_order == 1
    ri, gi, bi = (_byte_index(m, nb, msb) for m in (red, green, blue))
    start = header_size + ncolors * 12
    if bytes_per_line < width * nb or len(data) < start + bytes_per_line * height:
        raise XwdError("file shorter than its header says")
    rgb = bytearray(width * height * 3)
    row_out = width * 3
    for y in range(height):
        row = data[start + y * bytes_per_line : start + y * bytes_per_line + width * nb]
        o = y * row_out
        rgb[o : o + row_out : 3] = row[ri::nb]
        rgb[o + 1 : o + row_out : 3] = row[gi::nb]
        rgb[o + 2 : o + row_out : 3] = row[bi::nb]
    return width, height, bytes(rgb)


def _chunk(kind: bytes, body: bytes) -> bytes:
    crc = zlib.crc32(kind + body) & 0xFFFFFFFF
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", crc)


def png_bytes(width: int, height: int, rgb: bytes) -> bytes:
    """An 8-bit RGB PNG, every row with filter 0."""
    stride = width * 3
    raw = b"".join(b"\x00" + rgb[y * stride : (y + 1) * stride] for y in range(height))
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(raw, 9))
        + _chunk(b"IEND", b"")
    )


def convert(src: Path, dst: Path) -> tuple[int, int]:
    width, height, rgb = read_xwd(src.read_bytes())
    dst.write_bytes(png_bytes(width, height, rgb))
    return width, height


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: xwd_png.py in.xwd out.png", file=sys.stderr)
        return 2
    try:
        width, height = convert(Path(argv[0]), Path(argv[1]))
    except (OSError, XwdError) as exc:
        print(f"xwd_png: {exc}", file=sys.stderr)
        return 1
    print(f"{width}x{height} -> {argv[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
