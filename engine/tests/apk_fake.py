"""A minimal APK for the tests (M28 review): a zip with a compiled (binary XML)
`AndroidManifest.xml` whose root `<manifest>` names `package`, and the given marker bytes
as a second entry. Deterministic: the same arguments give the same bytes. Stdlib only, so
the fake Flutter tool (a separate process) imports it too."""

import io
import re
import struct
import zipfile

LEGACY = "dev.appfactory.factory_app"
TEST_PKG = "dev.appfactory.atest"
"""The application id the emulator tests install."""
_GRADLE_ID = re.compile(r'^\s*applicationId\s*=?\s*"([^"\n]*)"', re.M)


def _pool(strings: list[str]) -> bytes:
    """A UTF-16 string pool chunk."""
    body = b""
    offsets = []
    for s in strings:
        offsets.append(len(body))
        units = s.encode("utf-16-le")
        body += struct.pack("<H", len(units) // 2) + units + b"\0\0"
    while len(body) % 4:
        body += b"\0"
    start = 28 + 4 * len(strings)
    size = start + len(body)
    head = struct.pack("<HHIIIIII", 0x0001, 28, size, len(strings), 0, 0, start, 0)
    return head + b"".join(struct.pack("<I", o) for o in offsets) + body


def axml(package: str) -> bytes:
    """`<manifest package="...">` as binary XML."""
    strings = ["manifest", "package", package]
    pool = _pool(strings)
    attr = struct.pack("<iIIHBBI", -1, 1, 2, 8, 0, 0x03, 2)
    ext = struct.pack("<iIHHHHHH", -1, 0, 20, 20, 1, 0, 0, 0)
    start = struct.pack("<HHIII", 0x0102, 16, 16 + len(ext) + len(attr), 1, 0xFFFFFFFF)
    element = start + ext + attr
    end = struct.pack("<HHIIIiI", 0x0103, 16, 24, 1, 0xFFFFFFFF, -1, 0)
    body = pool + element + end
    return struct.pack("<HHI", 0x0003, 8, 8 + len(body)) + body


def fake_apk(package: str, marker: bytes = b"") -> bytes:
    """The APK's bytes."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        for name, data in (("AndroidManifest.xml", axml(package)), ("classes.dex", marker)):
            info = zipfile.ZipInfo(name, date_time=(2026, 12, 11, 0, 0, 0))
            z.writestr(info, data)
    return out.getvalue()


def gradle_package(text: str | None) -> str:
    """What the fake build puts in the APK: the Gradle file's `applicationId`, else the
    shared id."""
    found = _GRADLE_ID.search(text or "")
    return found.group(1) if found else LEGACY
