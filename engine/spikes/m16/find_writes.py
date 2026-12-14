#!/usr/bin/env python3
"""Spike F (M16): find the SDK files the flutter tool writes with the SDK read-only.

Runs one tool command in sandbox.py with the SDK read-only. While the tool stops with
"Flutter failed to (open|write to) a file at <path>" for a path inside the SDK, binds
that one file read-write (creating it empty if missing, as setup would) and runs again.
Prints the list it needed and the last exit code.

    python3 -I find_writes.py [sandbox options] WS -- <flutter args>
"""

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
SDK = os.path.join(
    os.environ.get("SPIKE_FLUTTER_HOME", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "data", "flutter")),
    "sdk",
)
PAT = re.compile(r'Flutter failed to (?:open|write to|create|delete) a (?:file|directory) at "([^"]+)"')


def main(args):
    rw = [os.path.join(SDK, "bin/cache/lockfile")]
    for _ in range(40):
        extra = [x for f in rw for x in ("--rw", f)]
        p = subprocess.run(
            [sys.executable, "-I", os.path.join(HERE, "sandbox.py"), *extra, *args],
            capture_output=True, text=True,
        )
        m = PAT.search(p.stdout + p.stderr)
        if not m or not m.group(1).startswith(SDK + "/") or m.group(1) in rw:
            break
        path = m.group(1)
        if not os.path.exists(path):
            open(path, "a").close()
            print(f"created empty: {path}", file=sys.stderr)
        rw.append(path)
    print("exit", p.returncode)
    print("writable:", *[os.path.relpath(f, SDK) for f in rw], sep="\n  ")
    tail = (p.stdout + p.stderr).strip().splitlines()[-12:]
    print("last output:", *tail, sep="\n  ")
    return p.returncode


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
