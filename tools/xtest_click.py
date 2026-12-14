"""Click, scroll or type into one X window, at points relative to it (ADR-018 section 5).

Standard library only: `ctypes` on libX11 and libXtst (XTEST), and `xwininfo` / `xprop`
for the window's origin and its owner's PID. Adapted from the planner's scratch script
`click.py` (7 December). Nothing else on the screen is touched on purpose, but the
events go to whatever is under the pointer: keep the window on top and uncovered.

Usage:
  python3 tools/xtest_click.py window <pid>            # the top-level window of a PID
  python3 tools/xtest_click.py click <win> <x> <y>     # left click at (x, y) in the window
  python3 tools/xtest_click.py scroll <win> <x> <y> up|down [n]
  python3 tools/xtest_click.py type <win> <text>       # types into the focused field
  python3 tools/xtest_click.py key <win> <keysym>      # one key, e.g. Return, Tab, Escape
"""

import contextlib
import ctypes
import re
import subprocess
import sys
import time

PAUSE = 0.1


def _run(*cmd: str) -> str:
    return subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=10).stdout


def origin(win: str) -> tuple[int, int]:
    """The window's top-left corner on the root window, from `xwininfo -id`."""
    out = _run("xwininfo", "-id", win)
    x = re.search(r"Absolute upper-left X:\s+(-?\d+)", out)
    y = re.search(r"Absolute upper-left Y:\s+(-?\d+)", out)
    if not x or not y:
        raise SystemExit(f"xtest_click: no position for window {win}")
    return int(x.group(1)), int(y.group(1))


def window_of(pid: int) -> str:
    """The viewable window whose `_NET_WM_PID` is `pid` (never chosen by title). The whole
    tree is searched: a reparenting window manager (mutter) puts the app's window inside a
    frame, and the root's own children with that PID are unmapped 10x10 helpers."""
    tree = _run("xwininfo", "-root", "-tree")
    for win in re.findall(r"^\s+(0x[0-9a-f]+) ", tree, flags=re.MULTILINE):
        try:
            prop = _run("xprop", "-id", win, "_NET_WM_PID")
        except subprocess.CalledProcessError:
            continue
        m = re.search(r"=\s*(\d+)", prop)
        if not m or int(m.group(1)) != pid:
            continue
        with contextlib.suppress(subprocess.CalledProcessError):
            if "IsViewable" in _run("xwininfo", "-id", win):
                return win
    raise SystemExit(f"xtest_click: no viewable window with _NET_WM_PID {pid}")


class Display:
    def __init__(self) -> None:
        self.x11 = ctypes.cdll.LoadLibrary("libX11.so.6")
        self.xt = ctypes.cdll.LoadLibrary("libXtst.so.6")
        self.x11.XOpenDisplay.restype = ctypes.c_void_p
        self.x11.XStringToKeysym.restype = ctypes.c_ulong
        self.x11.XStringToKeysym.argtypes = [ctypes.c_char_p]
        self.x11.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        self.x11.XKeysymToKeycode.restype = ctypes.c_ubyte
        self.x11.XkbKeycodeToKeysym.argtypes = [
            ctypes.c_void_p,
            ctypes.c_ubyte,
            ctypes.c_int,
            ctypes.c_int,
        ]
        self.x11.XkbKeycodeToKeysym.restype = ctypes.c_ulong
        dpy = self.x11.XOpenDisplay(None)
        if not dpy:
            raise SystemExit("xtest_click: cannot open the X display (is DISPLAY set?)")
        self.dpy = ctypes.c_void_p(dpy)

    def flush(self) -> None:
        self.x11.XFlush(self.dpy)
        time.sleep(PAUSE)

    def move(self, x: int, y: int) -> None:
        self.xt.XTestFakeMotionEvent(self.dpy, -1, x, y, 0)
        self.flush()

    def button(self, n: int) -> None:
        self.xt.XTestFakeButtonEvent(self.dpy, n, 1, 0)
        self.flush()
        self.xt.XTestFakeButtonEvent(self.dpy, n, 0, 0)
        self.flush()

    def _keycode(self, keysym: int) -> int:
        code = self.x11.XKeysymToKeycode(self.dpy, keysym)
        if not code:
            raise SystemExit(f"xtest_click: no key for keysym {keysym:#x}")
        return code

    def key(self, keysym: int) -> None:
        code = self._keycode(keysym)
        shift = self.x11.XkbKeycodeToKeysym(self.dpy, code, 0, 0) != keysym and (
            self.x11.XkbKeycodeToKeysym(self.dpy, code, 0, 1) == keysym
        )
        shift_code = self._keycode(self.x11.XStringToKeysym(b"Shift_L")) if shift else 0
        if shift:
            self.xt.XTestFakeKeyEvent(self.dpy, shift_code, 1, 0)
        self.xt.XTestFakeKeyEvent(self.dpy, code, 1, 0)
        self.xt.XTestFakeKeyEvent(self.dpy, code, 0, 0)
        if shift:
            self.xt.XTestFakeKeyEvent(self.dpy, shift_code, 0, 0)
        self.x11.XFlush(self.dpy)
        time.sleep(0.02)

    def named_key(self, name: str) -> None:
        keysym = self.x11.XStringToKeysym(name.encode())
        if not keysym:
            raise SystemExit(f"xtest_click: unknown key {name!r}")
        self.key(keysym)

    def text(self, text: str) -> None:
        for ch in text:
            code = ord(ch)
            if ch == " ":
                self.named_key("space")
            elif ch == "\n":
                self.named_key("Return")
            elif 0x20 < code <= 0xFF:  # Latin-1 keysyms equal their code points
                self.key(code)
            else:
                raise SystemExit(f"xtest_click: cannot type {ch!r}")


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__, file=sys.stderr)
        return 2
    cmd, args = argv[0], argv[1:]
    if cmd == "window" and len(args) == 1:
        print(window_of(int(args[0])))
        return 0
    if cmd in ("click", "scroll") and len(args) >= 3:
        ox, oy = origin(args[0])
        d = Display()
        d.move(ox + int(args[1]), oy + int(args[2]))
        if cmd == "click":
            d.button(1)
        else:
            up = len(args) > 3 and args[3] == "up"
            for _ in range(int(args[4]) if len(args) > 4 else 1):
                d.button(4 if up else 5)
        return 0
    if cmd == "type" and len(args) == 2:
        origin(args[0])  # the window must exist
        Display().text(args[1])
        return 0
    if cmd == "key" and len(args) == 2:
        origin(args[0])
        Display().named_key(args[1])
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
