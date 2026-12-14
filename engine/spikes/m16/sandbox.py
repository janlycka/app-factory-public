#!/usr/bin/env python3
"""Spike F (M16): run one Flutter tool command in bwrap, as ADR-019 section 5 describes.

Stdlib only. Not engine code: a prototype of flutter_env.sandbox_argv for the spike.

    python3 -I sandbox.py [--net] [--pub-rw] [--sdk-rw] [--rw FILE]... [--show]
                          [--raw] WS -- <flutter args>

--net      share the host network and bind the resolv.conf target (pub get only)
--pub-rw   bind the pub cache read-write (pub get only)
--sdk-rw   bind the SDK read-write (setup only)
--rw FILE  bind one SDK file read-write (repeatable)
--scratch  per-command copies of what the tool and Gradle write in the SDK and the
           pub cache (bin/cache files, the Gradle plugin, Android plugin packages)
--raw      run the args as a plain command (not the flutter tool), for probing
--show     print the argv and exit
"""

import json
import os
import shutil
import sys
import tempfile

FLUTTER_HOME = os.environ.get(
    "SPIKE_FLUTTER_HOME", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "data", "flutter")
)
ANDROID_HOME = os.environ.get("SPIKE_ANDROID_HOME", os.path.expanduser("~") + "/Android/Sdk")


def sandbox_argv(cmd, ws, *, net=False, pub_rw=False, sdk_rw=False, rw=(), raw=False,
                 scratch=False):
    sdk = os.path.join(FLUTTER_HOME, "sdk")
    home = os.path.join(FLUTTER_HOME, "home")
    pub = os.path.join(home, ".pub-cache")
    os.makedirs(pub, exist_ok=True)
    argv = ["/usr/bin/bwrap", "--unshare-all"]
    if net:
        argv.append("--share-net")
    argv += ["--die-with-parent", "--new-session", "--clearenv"]
    argv += ["--tmpfs", "/tmp", "--proc", "/proc", "--dev", "/dev"]
    argv += ["--ro-bind", "/usr", "/usr"]
    argv += ["--symlink", "usr/lib", "/lib", "--symlink", "usr/lib64", "/lib64"]
    argv += ["--symlink", "usr/bin", "/bin"]
    argv += ["--ro-bind", "/etc", "/etc"]
    if net and os.path.islink("/etc/resolv.conf"):
        target = os.path.realpath("/etc/resolv.conf")
        argv += ["--ro-bind", target, target]
    argv += ["--ro-bind", ANDROID_HOME, ANDROID_HOME]
    argv += ["--bind" if sdk_rw else "--ro-bind", sdk, sdk]
    for f in rw:
        argv += ["--bind", f, f]
    argv += ["--bind", home, home]
    argv += ["--bind" if pub_rw else "--ro-bind", pub, pub]
    if scratch:
        # A per-command copy of each file the tool writes, bound over the SDK's file:
        # the tool can write it, the SDK itself is never changed.
        sdir = tempfile.mkdtemp(prefix="sdk-scratch-", dir=os.path.join(FLUTTER_HOME, "spike"))
        # bin/cache: bin/flutter (which Gradle runs) writes engine.stamp.tmp.<pid> and
        # engine.realm into it, the tool writes lockfile and two stamps. So bin/cache is a
        # tmpfs; every folder in it and the tool snapshot are bound back read-only, every
        # other file there (small stamps and json) is copied into the tmpfs.
        cache = os.path.join(sdk, "bin", "cache")
        argv += ["--tmpfs", cache]
        for name in sorted(os.listdir(cache)):
            src = os.path.join(cache, name)
            if os.path.isdir(src) or name == "flutter_tools.snapshot":
                argv += ["--ro-bind", src, src]
            else:
                # --file copies the file's bytes into the tmpfs: writable and renamable
                # (a bind-mounted file cannot be the target of mv: EBUSY).
                fd = os.open(src, os.O_RDONLY)
                os.set_inheritable(fd, True)
                argv += ["--file", str(fd), src]
        # The Flutter Gradle plugin is an included build: Gradle writes its .gradle/,
        # .kotlin/ and build/ inside the SDK. A per-command copy (mtimes kept, so it is
        # up to date) is bound over it.
        plugin = os.path.join(sdk, "packages/flutter_tools/gradle")
        pdst = os.path.join(sdir, "flutter_tools_gradle")
        shutil.copytree(plugin, pdst, symlinks=True)
        argv += ["--bind", pdst, plugin]
        # Gradle refuses an Android plugin's project folder it cannot write. Each Android
        # plugin package named in .flutter-plugins-dependencies (written by the pub get
        # --offline just before) gets a per-command copy, only if it is under the pub
        # cache's hosted/pub.dev folder.
        deps = os.path.join(ws, ".flutter-plugins-dependencies")
        hosted = os.path.join(pub, "hosted", "pub.dev") + "/"
        if os.path.isfile(deps):
            for p in json.load(open(deps))["plugins"].get("android", []):
                path = os.path.realpath(p["path"])
                if not (path + "/").startswith(hosted) or "/" in path[len(hosted):]:
                    raise SystemExit(f"plugin outside the pub cache: {path}")
                dst = os.path.join(sdir, "pub_" + os.path.basename(path))
                shutil.copytree(path, dst, symlinks=True)
                argv += ["--bind", dst, path]
    argv += ["--bind", ws, ws, "--chdir", ws]
    env = {
        "HOME": home,
        "PUB_CACHE": pub,
        "GRADLE_USER_HOME": os.path.join(home, ".gradle"),
        "FLUTTER_ROOT": sdk,
        "ANDROID_HOME": ANDROID_HOME,
        "PATH": f"{sdk}/bin:{sdk}/bin/cache/dart-sdk/bin:/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "PUB_HOSTED_URL": "https://pub.dev",
        "FLUTTER_SUPPRESS_ANALYTICS": "true",
    }
    for k, v in env.items():
        argv += ["--setenv", k, v]
    argv.append("--")
    if raw:
        return argv + list(cmd)
    dart = f"{sdk}/bin/cache/dart-sdk/bin/dart"
    pkgs = f"--packages={sdk}/packages/flutter_tools/.dart_tool/package_config.json"
    snap = f"{sdk}/bin/cache/flutter_tools.snapshot"
    return argv + [dart, pkgs, snap, "--suppress-analytics", *cmd]


def main(args):
    opts = {"net": False, "pub_rw": False, "sdk_rw": False, "rw": [], "raw": False,
            "scratch": False}
    show = False
    while args and args[0].startswith("--"):
        a = args.pop(0)
        if a == "--rw":
            opts["rw"].append(args.pop(0))
        elif a == "--show":
            show = True
        else:
            opts[a[2:].replace("-", "_")] = True
    ws = os.path.realpath(args.pop(0))
    assert args.pop(0) == "--"
    argv = sandbox_argv(args, ws, **opts)
    if show:
        print(" \\\n  ".join(argv))
        return 0
    os.execv(argv[0], argv)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
