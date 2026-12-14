"""Write a public copy of this repository, without git history, and scan it. Never publishes.

Final pass 3.6. Standard library only. Usage:

    python3 tools/export_public.py TARGET [--repo PATH]

- TARGET must be outside the repository and must not exist yet; it is created.
- Copied: the files `git ls-files` lists, minus tracked files that `.gitignore` matches,
  minus `EXCLUDED_DIRS` and `EXCLUDED_FILES` below (Jan's private notes, his questions, the
  report history and archive, the run data, this pass's plan). No `.git`, so no history.
- Scanned: every text file of the copy, for keys and tokens, private network addresses,
  home-folder paths, `janlycka/<repo>` names (and the distinctive names on their own) and
  e-mail addresses. Every hit is printed as `path:line: kind: text`, keys
  masked. For "TOKEN = value" and "Bearer value" the hit is the value alone.
  Binary files are listed, not scanned. 127.0.0.1 is not flagged: the engine binds it.
- A hit passes only if `tools/export_allow.txt` (read from the source repository) has an
  entry for it: `kind value  # reason`, one per line; a value ending in `*` is a prefix.
  An entry without a reason is refused.
- Links: every relative link in the copy's README.md, and in the Markdown files it links
  to (one level), must resolve inside the copy.

Exit: 0 clean; 1 hits not allowed or broken links (the copy is kept for a look); 2 refused
(bad target, bad allow-list). Jan decides whether and when anything is published.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

EXCLUDED_DIRS = ("data/", "docs/jan/", "docs/history/")
EXCLUDED_FILES = (
    "docs/questions-for-jan.md",
    "docs/reports-archive.md",  # the reports archive (older overnight reports)
    "FINAL-PASS.md",
)
ALLOW_FILE = "tools/export_allow.txt"
OWNER = "janlycka"

KEY_WORDS = r"(?:api[_-]?key|apikey|token|secret|password|passwd|auth)"
PATTERNS: list[tuple[str, re.Pattern[str]]] = [
    ("key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}")),
    ("key", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}")),
    ("key", re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}")),
    ("key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}")),
    ("key", re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}")),
    ("key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("key", re.compile(r"\bBearer\s+([A-Za-z0-9._~+/=-]{20,})")),
    (
        "key",
        re.compile(
            KEY_WORDS + r"\w*[\"']?\s*[:=]\s*[\"']?([A-Fa-f0-9]{32,}|[A-Za-z0-9+/_-]{32,}={0,2})",
            re.IGNORECASE,
        ),
    ),
    (
        "private-ip",
        re.compile(
            r"(?<![\d.])(?:10\.\d{1,3}|172\.(?:1[6-9]|2\d|3[01])|192\.168)\.\d{1,3}\.\d{1,3}(?![\d.])"
        ),
    ),
    ("home-path", re.compile(r"/home/[A-Za-z_][\w.-]*")),
    ("home-path", re.compile(r"/Users/[A-Za-z_][\w.-]*")),
    ("home-path", re.compile(r"(?<![\w.])~/[A-Za-z][\w.-]*")),
    ("private-repo", re.compile(OWNER + r"/[A-Za-z0-9._-]+[A-Za-z0-9_]")),
    ("email", re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b")),
]


@dataclass(frozen=True)
class Hit:
    path: str
    line: int
    kind: str
    text: str

    def shown(self) -> str:
        if self.kind == "key":
            return f"{self.text[:6]}...({len(self.text)} chars)"
        return self.text


class Refused(Exception):
    pass


def git_lines(repo: Path, *args: str) -> list[str]:
    out = subprocess.run(
        ["git", "-C", str(repo), *args, "-z"], check=True, capture_output=True
    ).stdout
    return [p for p in out.decode().split("\0") if p]


def files_to_copy(repo: Path) -> list[str]:
    tracked = git_lines(repo, "ls-files")
    ignored = set(git_lines(repo, "ls-files", "--cached", "--ignored", "--exclude-standard"))
    return [
        p
        for p in tracked
        if p not in ignored
        and p not in EXCLUDED_FILES
        and not p.startswith(EXCLUDED_DIRS)
        and (repo / p).is_file()  # tracked but deleted in the working tree: skip
    ]


def private_repo_names(repo: Path) -> list[str]:
    """Distinctive `janlycka/<name>` names in all tracked files (excluded ones too)."""
    names: set[str] = set()
    pattern = re.compile(OWNER + r"/([A-Za-z0-9._-]+[A-Za-z0-9_])")
    for rel in git_lines(repo, "ls-files"):
        text = read_text(repo / rel)
        if text is not None:
            names.update(pattern.findall(text))
    # A bare name is only searched when it cannot be an ordinary word.
    return sorted(n for n in names if "-" in n or "_" in n)


def read_text(path: Path) -> str | None:
    try:
        data = path.read_bytes()
    except OSError:
        return None
    if b"\0" in data[:8192]:
        return None
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return None


def load_allow(path: Path) -> list[tuple[str, str]]:
    if not path.is_file():
        return []
    entries = []
    for n, raw in enumerate(path.read_text().splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        body, sep, reason = line.partition("#")
        parts = body.split()
        if not sep or not reason.strip() or len(parts) != 2:
            raise Refused(f"{ALLOW_FILE}:{n}: needs `kind value  # reason`, got: {raw}")
        entries.append((parts[0], parts[1]))
    return entries


def allowed(hit: Hit, allow: list[tuple[str, str]]) -> bool:
    for kind, value in allow:
        if kind != hit.kind:
            continue
        if value.endswith("*") and hit.text.startswith(value[:-1]):
            return True
        if hit.text == value:
            return True
    return False


def scan(root: Path, rels: list[str], bare_names: list[str]) -> tuple[list[Hit], list[str]]:
    patterns = list(PATTERNS)
    if bare_names:
        joined = "|".join(re.escape(n) for n in bare_names)
        patterns.append(("private-repo", re.compile(rf"(?<![\w/-])(?:{joined})(?![\w-])")))
    hits: list[Hit] = []
    binaries: list[str] = []
    for rel in rels:
        text = read_text(root / rel)
        if text is None:
            binaries.append(rel)
            continue
        for n, line in enumerate(text.splitlines(), 1):
            spans: list[tuple[str, int, int]] = []
            for kind, pattern in patterns:
                for m in pattern.finditer(line):
                    # The key-word pattern reports only the value, not "TOKEN = ".
                    group = 1 if pattern.groups else 0
                    start, end = m.span(group)
                    if any(k == kind and s < end and start < e for k, s, e in spans):
                        continue  # the same text, already found by another pattern
                    spans.append((kind, start, end))
                    hits.append(Hit(rel, n, kind, m.group(group)))
    return hits, binaries


LINK = re.compile(r"!?\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)|^\s*\[[^\]]+\]:\s*(\S+)")
HREF = re.compile(r"""(?:href|src)=["']([^"']+)["']""")


def relative_links(text: str) -> list[tuple[int, str]]:
    found = []
    in_fence = False
    for n, line in enumerate(text.splitlines(), 1):
        if line.lstrip().startswith(("```", "~~~")):
            in_fence = not in_fence
        if in_fence:
            continue
        line = re.sub(r"`[^`]*`", "", line)  # an example in a code span is not a link
        targets = [a or b for a, b in LINK.findall(line)] + HREF.findall(line)
        for target in targets:
            if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I) or target.startswith(("#", "//")):
                continue
            found.append((n, target))
    return found


def check_links(root: Path) -> list[str]:
    """Broken relative links in README.md and the Markdown files it links to."""
    broken: list[str] = []
    readme = root / "README.md"
    if not readme.is_file():
        return ["README.md: missing"]
    queue = [readme]
    done: set[Path] = set()
    for depth in (0, 1):
        next_queue = []
        for doc in queue:
            if doc in done:
                continue
            done.add(doc)
            text = read_text(doc) or ""
            for n, target in relative_links(text):
                path_part = target.split("#", 1)[0].split("?", 1)[0]
                if not path_part:
                    continue
                dest = (doc.parent / path_part).resolve()
                rel_doc = doc.relative_to(root)
                if not dest.is_relative_to(root) or not dest.exists():
                    broken.append(f"{rel_doc}:{n}: {target}")
                elif depth == 0 and dest.is_file() and dest.suffix == ".md":
                    next_queue.append(dest)
        queue = next_queue
    return broken


def export(repo: Path, target: Path) -> list[str]:
    repo = Path(
        subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "--show-toplevel"],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()
    ).resolve()
    target = target.expanduser().resolve()
    if target.is_relative_to(repo):
        raise Refused(f"refused: {target} is inside the repository {repo}")
    if target.exists():
        raise Refused(f"refused: {target} already exists")
    rels = files_to_copy(repo)
    for rel in rels:
        dest = target / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(repo / rel, dest, follow_symlinks=False)
    return rels


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("target", type=Path, help="new folder outside the repository")
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parent.parent)
    args = parser.parse_args(argv)
    repo: Path = args.repo
    target: Path = args.target.expanduser().resolve()
    try:
        allow = load_allow(repo / ALLOW_FILE)
        rels = export(repo, target)
    except Refused as err:
        print(err)
        return 2

    hits, binaries = scan(target, rels, private_repo_names(repo))
    bad = [h for h in hits if not allowed(h, allow)]
    broken = check_links(target)

    print(f"Copied {len(rels)} files to {target} (no git history).")
    print(f"Binary files, not scanned ({len(binaries)}):")
    for rel in binaries:
        print(f"  {rel}")
    print(f"Hits not on the allow-list ({len(bad)}):")
    for h in bad:
        print(f"{h.path}:{h.line}: {h.kind}: {h.shown()}")
    kinds = sorted({h.kind for h in hits})
    print("Counts per kind (all / not allowed):")
    for kind in kinds:
        total = sum(h.kind == kind for h in hits)
        left = sum(h.kind == kind for h in bad)
        print(f"  {kind}: {total} / {left}")
    print(f"Broken relative links ({len(broken)}):")
    for line in broken:
        print(line)
    if bad or broken:
        print("FAILED: fix or allow-list (with a reason) every hit; fix every broken link.")
        return 1
    print("OK: nothing to report. Nothing was published.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
