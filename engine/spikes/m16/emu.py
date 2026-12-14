#!/usr/bin/env python3
"""Spike F (M16): the emulator steps of ADR-019 section 8, by hand, one subcommand each.

Stdlib only. Every adb and emulator command gets an allow-listed environment with the
factory's HOME and its own adb server port (5137). Session facts go to SESSION (json).
Processes are stopped by PID or process group, never by name.

    python3 -I emu.py start [EXTRA EMULATOR FLAGS...]   start factory-test on 5584, wait for boot
    python3 -I emu.py guard                            serial, ro.kernel.qemu, ro.boot.qemu, avd name
    python3 -I emu.py run APK                          airplane on, uninstall, install, start, screenshot
    python3 -I emu.py net                              10.0.2.2 from adb shell, airplane off then on
    python3 -I emu.py adb ARGS...                      one adb -s emulator-5584 command (for probing)
    python3 -I emu.py stop                             emu kill, killpg, adb kill-server on 5137
"""

import json
import os
import signal
import subprocess
import sys
import time
import zlib

FH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "data", "flutter")
ANDROID = os.path.expanduser("~") + "/Android/Sdk"
AVD_HOME = os.path.expanduser("~") + "/.android/avd"
SPIKE = os.path.join(FH, "spike")
SESSION = os.path.join(SPIKE, "emulator-current.json")
ADB = os.path.join(ANDROID, "platform-tools/adb")
EMULATOR = os.path.join(ANDROID, "emulator/emulator")
SERIAL = "emulator-5584"
MARK = "spike-f-emulator"
PKG = "dev.appfactory.factory_app"

ENV = {
    "HOME": os.path.join(FH, "adb-home"),  # not FH/home: that one is bound into the sandbox
    "ANDROID_ADB_SERVER_PORT": "5137",
    "ANDROID_AVD_HOME": AVD_HOME,
    "ANDROID_HOME": ANDROID,
    "PATH": "/usr/bin:/bin",
    "LANG": "C.UTF-8",
    "FACTORY_EMULATOR_MARK": MARK,
}


def adb(*args, timeout=60, binary=False):
    argv = [ADB, "-s", SERIAL, *args] if args[0] not in ("start-server", "kill-server", "devices") else [ADB, *args]
    p = subprocess.run(argv, env=ENV, capture_output=True, timeout=timeout)
    return p.returncode, p.stdout if binary else p.stdout.decode(errors="replace").strip(), p.stderr.decode(errors="replace").strip()


def log(*a):
    print(f"[{time.strftime('%H:%M:%S')}]", *a, flush=True)


def start(extra):
    # The factory's adb server scans USB too: with a phone plugged in, this is the
    # real-phone check, done only with Jan present (pass --phone-ok then).
    if "--phone-ok" in extra:
        extra = [x for x in extra if x != "--phone-ok"]
    else:
        usb = subprocess.run(["lsusb"], capture_output=True, text=True).stdout
        if any(v in usb for v in ("Samsung", "Google", "Android", "18d1:", "04e8:")):
            log("a phone seems plugged in (lsusb); unplug it or pass --phone-ok with Jan present")
            return 2
    t0 = time.monotonic()
    rc, out, err = adb("start-server")
    log("adb start-server (5137):", rc, err[-200:])
    rc, out, _ = adb("devices")
    if SERIAL in out:
        log("emulator port in use; refusing")
        return 1
    argv = [EMULATOR, "-avd", "factory-test", "-port", "5584", "-no-window", "-no-audio",
            "-no-snapshot-save", "-no-boot-anim", *extra]
    out = open(os.path.join(SPIKE, "emulator.log"), "wb")
    p = subprocess.Popen(argv, env=ENV, stdout=out, stderr=subprocess.STDOUT,
                         start_new_session=True)
    json.dump({"pid": p.pid, "pgid": os.getpgid(p.pid), "argv": argv}, open(SESSION, "w"))
    log("emulator pid", p.pid, "argv", " ".join(argv[1:]))
    rc, _, err = adb("wait-for-device", timeout=300)
    t_dev = time.monotonic() - t0
    log(f"wait-for-device rc={rc} after {t_dev:.1f} s", err[-200:])
    while time.monotonic() - t0 < 300:
        rc, out, _ = adb("shell", "getprop", "sys.boot_completed", timeout=20)
        if out == "1":
            break
        time.sleep(1)
    log(f"boot_completed={out!r} after {time.monotonic() - t0:.1f} s")
    return 0 if out == "1" else 1


def guard():
    _, devs, _ = adb("devices")
    log("adb devices (factory server):", devs.replace("\n", " | "))
    for prop in ("ro.kernel.qemu", "ro.boot.qemu", "ro.product.model", "ro.build.version.sdk"):
        log(f"getprop {prop}:", repr(adb("shell", "getprop", prop)[1]))
    rc, out, err = adb("emu", "avd", "name")
    log("emu avd name:", rc, repr(out), err[-200:])
    return 0


def flat(png):
    """True when every pixel of the PNG has the same colour (8-bit RGB/RGBA, no interlace)."""
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    pos, idat, w = 8, b"", None
    while pos < len(png):
        ln = int.from_bytes(png[pos:pos + 4], "big")
        typ = png[pos + 4:pos + 8]
        data = png[pos + 8:pos + 8 + ln]
        if typ == b"IHDR":
            w, h, depth, ctype = int.from_bytes(data[:4], "big"), int.from_bytes(data[4:8], "big"), data[8], data[9]
            bpp = {2: 3, 6: 4}[ctype]
        elif typ == b"IDAT":
            idat += data
        pos += 12 + ln
    raw = zlib.decompress(idat)
    stride = w * bpp
    prev = bytearray(stride)
    first = None
    for y in range(h):
        f = raw[y * (stride + 1)]
        line = bytearray(raw[y * (stride + 1) + 1:(y + 1) * (stride + 1)])
        for i in range(stride):
            a = line[i - bpp] if i >= bpp else 0
            b = prev[i]
            c = prev[i - bpp] if i >= bpp else 0
            if f == 1:
                line[i] = (line[i] + a) & 255
            elif f == 2:
                line[i] = (line[i] + b) & 255
            elif f == 3:
                line[i] = (line[i] + (a + b) // 2) & 255
            elif f == 4:
                p = a + b - c
                pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
                line[i] = (line[i] + (a if pa <= pb and pa <= pc else b if pb <= pc else c)) & 255
        if first is None:
            first = bytes(line[:bpp])
        if bytes(line) != first * w:
            return False
        prev = line
    return True


def run(apk):
    steps = [
        ("airplane on", ("shell", "cmd", "connectivity", "airplane-mode", "enable")),
        ("uninstall", ("uninstall", PKG)),
    ]
    for name, args in steps:
        t = time.monotonic()
        rc, out, err = adb(*args)
        log(f"{name}: rc={rc} {out[-120:]!r} {err[-120:]!r} {time.monotonic() - t:.1f} s")
    t = time.monotonic()
    rc, out, err = adb("install", "-r", apk, timeout=120)
    log(f"install: rc={rc} {out[-120:]!r} {err[-200:]!r} {time.monotonic() - t:.1f} s")
    t = time.monotonic()
    rc, out, err = adb("shell", "am", "start", "-W", "-n", f"{PKG}/.MainActivity")
    log(f"am start -W: rc={rc} {time.monotonic() - t:.1f} s\n  " + out.replace("\n", "\n  "))
    for i in range(30):
        rc, png, _ = adb("exec-out", "screencap", "-p", binary=True, timeout=30)
        is_flat = flat(png)
        log(f"screencap {i}: {len(png)} bytes, flat={is_flat}, {time.monotonic() - t:.1f} s after start")
        if not is_flat:
            open(os.path.join(SPIKE, "screenshot.png"), "wb").write(png)
            break
        time.sleep(1)
    log("pidof:", adb("shell", "pidof", PKG)[1])
    return 0


def net(port=8765):
    """Can adb shell reach the host at 10.0.2.2, with airplane mode off and on?

    Starts a tiny HTTP server on the host, bound to 127.0.0.1:<port> (the emulator's
    10.0.2.2 is the host's loopback), and stops it by its PID at the end.
    """
    empty = os.path.join(SPIKE, "http-empty")
    os.makedirs(empty, exist_ok=True)
    srv = subprocess.Popen(
        [sys.executable, "-I", "-m", "http.server", str(port), "--bind", "127.0.0.1",
         "--directory", empty],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    log("host http server pid", srv.pid, "on 127.0.0.1:", port)
    time.sleep(1)
    probe = (f"for t in nc curl ping; do command -v $t >/dev/null && echo has:$t; done; "
             f"printf 'GET / HTTP/1.0\\r\\n\\r\\n' | toybox nc -w 3 10.0.2.2 {port} | head -1; "
             f"echo nc_exit:$?; ping -c 1 -W 2 10.0.2.2 >/dev/null 2>&1; echo ping_exit:$?; "
             f"curl -s -m 3 -o /dev/null -w 'curl_http:%{{http_code}}\\n' http://10.0.2.2:{port}/ 2>&1")
    try:
        for state in ("disable", "enable"):
            log(f"airplane-mode {state}:", adb("shell", "cmd", "connectivity", "airplane-mode", state)[0])
            time.sleep(3)
            log("airplane-mode now:", adb("shell", "cmd", "connectivity", "airplane-mode")[1])
            log("ip addr (short):", adb("shell", "ip -brief addr")[1].replace("\n", " | "))
            log(f"probe with airplane {state}d:", adb("shell", probe, timeout=30)[1].replace("\n", " | "))
    finally:
        srv.terminate()
        srv.wait(5)
        log("host http server stopped, pid", srv.pid)
    return 0


def stop():
    s = json.load(open(SESSION)) if os.path.exists(SESSION) else {}
    rc, out, err = adb("emu", "kill", timeout=20)
    log("emu kill:", rc, out, err[-120:])
    pid = s.get("pid")
    if pid:
        for _ in range(20):
            try:
                os.kill(pid, 0)
            except ProcessLookupError:
                break
            time.sleep(0.5)
        try:
            os.killpg(s["pgid"], signal.SIGKILL)
            log("killpg", s["pgid"], "(was still there)")
        except ProcessLookupError:
            log("group", s.get("pgid"), "gone")
    rc, out, err = adb("kill-server")
    log("adb kill-server (5137):", rc, out, err)
    if os.path.exists(SESSION):
        os.remove(SESSION)
    return 0


def main(argv):
    cmd, rest = argv[0], argv[1:]
    if cmd == "start":
        return start(rest)
    if cmd == "guard":
        return guard()
    if cmd == "run":
        return run(rest[0])
    if cmd == "net":
        return net()
    if cmd == "adb":
        rc, out, err = adb(*rest, timeout=30)
        print(out)
        print(err, file=sys.stderr)
        return rc
    if cmd == "stop":
        return stop()
    raise SystemExit(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
