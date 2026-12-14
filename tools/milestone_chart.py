"""A left-to-right chart of milestones with active time and waits, from git history only.

Jan's idea (6 December): see where a milestone's time goes before deciding to split it or
add agents. Code measures and classifies; nothing is estimated. Standard library only.

Per milestone (M6a-M6d count as M6, M9b as M9), from committer times:
- **lanes:** each merge whose branch commits name the milestone. A lane counts as working
  from its fork point to its last commit (git cannot see when the builder really started),
  then waits for the merge (the gate, review, or other merges).
- **active:** a lane is working, or two milestone commits are at most `GAP` apart outside
  a merge wait.
- **waits:** the rest of the span, by cause: `merge queue` (a lane's work is done, its
  merge is not) or `idle` (no commit for more than `GAP`, no lane working: review, Jan, a
  long check, or away; git cannot tell these apart).
- **longest wait:** the single longest stretch of waiting, marked on the chart when it
  is at least `MARK` long.

Usage: `python tools/milestone_chart.py [--from 6] [--to 9] > docs/milestones/chart.md`
"""

import argparse
import itertools
import re
import subprocess
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime

GAP = 30 * 60
MARK = 10 * 60  # a longest wait shorter than this is not marked
TAG = re.compile(r"\bM(\d+)[a-z]?\b")


@dataclass
class Commit:
    sha: str
    time: int
    parents: list[str]
    subject: str


@dataclass
class Lane:
    name: str
    start: int
    done: int
    merged: int


@dataclass
class Milestone:
    number: int
    times: list[int] = field(default_factory=list)
    lanes: list[Lane] = field(default_factory=list)


def git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout


def commits() -> list[Commit]:
    out = []
    for line in git("log", "--all", "--format=%H%x1f%ct%x1f%P%x1f%s").splitlines():
        sha, ct, parents, subject = line.split("\x1f", 3)
        out.append(Commit(sha, int(ct), parents.split(), subject))
    return out


def tag(subject: str) -> int | None:
    m = TAG.search(subject)
    return int(m.group(1)) if m else None


def milestones(all_commits: list[Commit], lo: int, hi: int) -> dict[int, Milestone]:
    by_sha = {c.sha: c for c in all_commits}
    found: dict[int, Milestone] = {}

    def ms(n: int) -> Milestone:
        return found.setdefault(n, Milestone(n))

    for c in all_commits:
        if len(c.parents) == 2:
            branch = [by_sha[s] for s in git("rev-list", f"{c.parents[0]}..{c.parents[1]}").split()]
            tags = Counter(t for b in branch if (t := tag(b.subject)) is not None)
            n = tags.most_common(1)[0][0] if tags else tag(c.subject)
            if n is None or not lo <= n <= hi or not branch:
                continue
            fork = git("merge-base", c.parents[0], c.parents[1]).strip()
            name = re.sub(r"^Merge (branch )?", "", c.subject)[:60]
            ms(n).lanes.append(Lane(name, by_sha[fork].time, max(b.time for b in branch), c.time))
            ms(n).times += [c.time, *(b.time for b in branch)]
        else:
            n = tag(c.subject)
            if n is not None and lo <= n <= hi:
                ms(n).times.append(c.time)
    return dict(sorted(found.items()))


def merge(spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for a, b in sorted(s for s in spans if s[1] > s[0]):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def total(spans: list[tuple[int, int]]) -> int:
    return sum(b - a for a, b in spans)


def subtract(spans: list[tuple[int, int]], cut: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out = []
    for a, b in spans:
        pieces = [(a, b)]
        for c, d in cut:
            pieces = [p for x, y in pieces for p in ((x, min(y, c)), (max(x, d), y)) if p[1] > p[0]]
        out += pieces
    return merge(out)


@dataclass
class Measure:
    span: tuple[int, int]
    active: int
    queue: list[tuple[int, int]]
    idle: list[tuple[int, int]]
    longest: tuple[str, int, int] | None


def measure(m: Milestone) -> Measure:
    times = sorted(set(m.times) | {t for lane in m.lanes for t in (lane.start, lane.merged)})
    span = (times[0], times[-1])
    close = [(a, b) for a, b in itertools.pairwise(times) if b - a <= GAP]
    work = merge([(lane.start, lane.done) for lane in m.lanes])
    queue = subtract(merge([(lane.done, lane.merged) for lane in m.lanes]), work)
    active = merge(work + subtract(merge(close), queue))
    idle = subtract(subtract([span], active), queue)
    waits = [("merge queue", a, b) for a, b in queue] + [("idle", a, b) for a, b in idle]
    longest = max(waits, key=lambda w: (w[2] - w[1], w[1]), default=None)
    if longest and longest[2] - longest[1] < MARK:
        longest = None
    return Measure(span, total(active), queue, idle, longest)


def hm(seconds: int) -> str:
    h, m = divmod(round(seconds / 60), 60)
    return f"{h}h{m:02d}" if h else f"{m}m"


def when(t: int) -> str:
    return datetime.fromtimestamp(t, UTC).strftime("%d %b %H:%M")


def render(found: dict[int, Milestone]) -> str:
    lines = [
        "# Milestones: where the time went",
        "",
        (
            "Generated by `tools/milestone_chart.py` from git history only (committer times,"
            " UTC). Active: a lane working (fork point to last commit), or milestone commits at"
            " most 30 minutes apart outside a merge wait."
            " Merge queue: a lane's work done, its merge not yet. Idle: no commit for more than"
            " 30 minutes and no lane working (review, Jan, a long check, or away; git cannot tell"
            " these apart). Milestones overlap in time, so spans do not add up. No tokens: the"
            " factory does not record session tokens."
        ),
        "",
        "```mermaid",
        "flowchart LR",
    ]
    rows = []
    ids = []
    for n, m in found.items():
        x = measure(m)
        span = x.span[1] - x.span[0]
        label = [
            f"<b>M{n}</b>",
            f"{when(x.span[0])} to {when(x.span[1])}",
            f"span {hm(span)}, {len(m.lanes)} lanes",
            f"active {hm(x.active)}",
            f"merge queue {hm(total(x.queue))}",
            f"idle {hm(total(x.idle))}",
        ]
        if x.longest:
            cause, a, b = x.longest
            label.append(f"longest wait: {cause} {hm(b - a)}, from {when(a)}")
        lines.append(f'    M{n}["{"<br>".join(label)}"]')
        if x.longest:
            lines.append(f"    class M{n} wait")
        ids.append(f"M{n}")
        rows.append((n, m, x))
    if len(ids) > 1:
        lines.append("    " + " --> ".join(ids))
    lines += ["    classDef wait stroke:#b45309,stroke-width:2px", "```", ""]
    lines += ["## Lanes", "", "| milestone | lane | fork to last commit | merge wait |"]
    lines.append("| --- | --- | --- | --- |")
    for n, m, _ in rows:
        for lane in sorted(m.lanes, key=lambda la: la.merged):
            name = lane.name.replace("|", "/")
            lines.append(
                f"| M{n} | {name} | {hm(lane.done - lane.start)} | {hm(lane.merged - lane.done)} |"
            )
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--from", dest="lo", type=int, default=6)
    p.add_argument("--to", dest="hi", type=int, default=9)
    args = p.parse_args(argv)
    sys.stdout.write(render(milestones(commits(), args.lo, args.hi)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
