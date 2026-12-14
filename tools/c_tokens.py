"""Where evaluation C's tokens go, and what changed between two sets. Read-only, no model call.

Usage: engine/.venv/bin/python tools/c_tokens.py OLD_SET NEW_SET [--data DIR]
  e.g. engine/.venv/bin/python tools/c_tokens.py \
         20261206-1336-full-5895eac9 20261211-0439-full-5895eac9

Reads, per set, `DIR/evals/c/<set>/runs.jsonl`, the set's own `data/factory.sqlite`
(`model_calls`) and `data/checkpoints.sqlite` (the review findings per round, decoded with
LangGraph's serializer, hence the engine's venv). DIR defaults to the repository's `data/`.
The databases are copied to a temporary folder first and opened there, so nothing under
`data/` is written (not even a WAL index). Written for `docs/evals/C-20261211-tokens.md`
(final pass 3.3); the method follows `docs/evals/C-20261205-1539-tokens.md`.

Scope: build cases (expect `complete`), finished runs only (`complete` true, no error).
Means are per case first, then over the cases both sets finished, so a case with fewer
repeats in one set does not tilt the comparison. Run means are printed as a cross-check
against the write-ups' `tokens_per_complete`.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import statistics
import tempfile
from collections import defaultdict
from pathlib import Path

PHONE_RULES = {"demo-011", "demo-012", "demo-013"}  # applies_when "the app runs on a phone"


def _copy_db(src: Path, dst_dir: Path) -> Path:
    if not src.is_file():
        raise SystemExit(f"no such database: {src} (pass --data, e.g. from a worktree)")
    for f in src.parent.glob(src.name + "*"):
        shutil.copy2(f, dst_dir / f.name)
    return dst_dir / src.name


def _findings(ckpt: Path) -> dict[str, dict[int, list[str]]]:
    """run_id -> round -> rule ids cited by the review in that round (the last write wins)."""
    from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

    serde = JsonPlusSerializer()
    out: dict[str, dict[int, list[str]]] = defaultdict(dict)
    con = sqlite3.connect(ckpt)
    for thread, typ, value in con.execute(
        "select thread_id, type, value from writes where channel='reviews' order by rowid"
    ):
        for rev in serde.loads_typed((typ, value)) or []:
            out[thread][rev["round"]] = [f.get("rule_id") for f in rev.get("findings", [])]
    return out


def _checks(ckpt: Path) -> dict[str, dict[int, bool]]:
    """run_id -> round -> did the checks stage pass."""
    from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer

    serde = JsonPlusSerializer()
    out: dict[str, dict[int, bool]] = defaultdict(dict)
    con = sqlite3.connect(ckpt)
    for thread, typ, value in con.execute(
        "select thread_id, type, value from writes where channel='checks' order by rowid"
    ):
        for chk in serde.loads_typed((typ, value)) or []:
            out[thread][chk["round"]] = bool(chk.get("passed", True))
    return out


def load(set_id: str, data: Path, tmp: Path) -> list[dict]:
    root = data / "evals" / "c" / set_id
    d = tmp / set_id
    d.mkdir()
    db = _copy_db(root / "data" / "factory.sqlite", d)
    ck = _copy_db(root / "data" / "checkpoints.sqlite", d)
    findings, checks = _findings(ck), _checks(ck)
    con = sqlite3.connect(db)
    calls = defaultdict(list)
    for run_id, stage, role, i, o in con.execute(
        "select run_id, stage, role, input_tokens, output_tokens from model_calls "
        "where outcome='ok' order by id"
    ):
        calls[run_id].append((stage, role, i or 0, o or 0))
    runs = []
    for line in (root / "runs.jsonl").read_text().splitlines():
        r = json.loads(line)
        if r["expect"] != "complete" or r.get("error") or not r.get("complete"):
            continue
        r["_calls"] = calls[r["run_id"]]
        r["_findings"] = findings.get(r["run_id"], {})
        r["_checks"] = checks.get(r["run_id"], {})
        runs.append(r)
    return runs


def breakdown(r: dict) -> dict[str, float]:
    """Tokens (in + out) of one run by bucket, plus counts."""
    b: dict[str, float] = defaultdict(float)
    for stage, role, i, o in r["_calls"]:
        t = i + o
        b["total"] += t
        if stage == "build":
            _, rnd, step = role.split(":")  # builder:rN:sK
            rnd, step = int(rnd[1:]), int(step[1:])
            b["builder"] += t
            b["builder r0" if rnd == 0 else "builder fix rounds"] += t
            if rnd == 0:
                b[f"r0 step {min(step, 4)}{'+' if step >= 4 else ''} in"] += i
                b[f"r0 step {min(step, 4)}{'+' if step >= 4 else ''} n"] += 1
                if step == 1:
                    b["r0 step 1 out"] += o
            b["builder calls"] += 1
        elif stage == "review":
            rnd = int(role.split(":r")[1])
            b["review r0" if rnd == 0 else "review fix rounds"] += t
            if rnd == 0:
                b["review r0 in"] += i
        elif stage == "shape":
            b["shape"] += t
            b["shape calls"] += 1
        else:
            b[stage] += t
    for k in [k for k in b if k.startswith("r0 step") and k.endswith(" in")]:
        b[k + "/call"] = b[k] / b[k[:-3] + " n"]
    b["fix rounds"] = b["builder fix rounds"] + b["review fix rounds"]
    b["rounds"] = r.get("rounds") or 0
    # Why each fix round happened: the review of the round before it.
    for rnd, ids in r["_findings"].items():
        if rnd + 1 >= (r.get("rounds") or 1):
            continue  # this review let the run go on to approval
        if any(x in PHONE_RULES for x in ids):
            b["fix rounds: phone rule cited"] += 1
        elif ids:
            b["fix rounds: other rule cited"] += 1
        elif not r["_checks"].get(rnd, True):
            b["fix rounds: checks failed"] += 1
    b["phone-rule findings"] = sum(
        1 for ids in r["_findings"].values() for x in ids if x in PHONE_RULES
    )
    b["other findings"] = sum(
        1 for ids in r["_findings"].values() for x in ids if x not in PHONE_RULES
    )
    return b


def per_case(runs: list[dict], arm: str) -> dict[str, dict[str, float]]:
    by: dict[str, list[dict]] = defaultdict(list)
    for r in runs:
        if r["arm"] == arm:
            by[r["case"]].append(breakdown(r))
    out = {}
    for case, bs in by.items():
        keys = set().union(*bs)
        out[case] = {
            k: statistics.fmean(
                [b[k] for b in bs if k in b] if k.endswith("/call") else [b.get(k, 0) for b in bs]
            )
            for k in keys
        }
        out[case]["runs"] = len(bs)
    return out


def table(old: dict, new: dict, keys: list[str], label_old: str, label_new: str) -> None:
    cases = sorted(set(old) & set(new))
    print(f"| | {label_old} | {label_new} | change |")
    print("| --- | ---: | ---: | ---: |")
    for k in keys:
        if k.endswith("/call"):  # mean over the cases that reached this step
            a = statistics.fmean([old[c][k] for c in cases if k in old[c]] or [0])
            b = statistics.fmean([new[c][k] for c in cases if k in new[c]] or [0])
        else:
            a = statistics.fmean(old[c].get(k, 0) for c in cases)
            b = statistics.fmean(new[c].get(k, 0) for c in cases)
        print(f"| {k} | {a:,.1f} | {b:,.1f} | {b - a:+,.1f} |")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("old")
    ap.add_argument("new")
    ap.add_argument("--data", type=Path, default=Path(__file__).resolve().parents[1] / "data")
    a = ap.parse_args()
    with tempfile.TemporaryDirectory() as t:
        old, new = load(a.old, a.data, Path(t)), load(a.new, a.data, Path(t))
    lo, ln = a.old[:13], a.new[:13]
    for arm in ("engine", "loop"):
        o, n = per_case(old, arm), per_case(new, arm)
        print(f"\n## {arm}: per case, then mean over {len(set(o) & set(n))} cases\n")
        keys = ["runs", "total"]
        if arm == "engine":
            keys += [
                "shape",
                "shape calls",
                "review r0",
                "review r0 in",
                "builder r0",
                "fix rounds",
                "builder fix rounds",
                "review fix rounds",
                "rounds",
                "fix rounds: phone rule cited",
                "fix rounds: other rule cited",
                "fix rounds: checks failed",
                "phone-rule findings",
                "other findings",
            ]
        keys += [
            "builder calls",
            "r0 step 1 out",
            "r0 step 1 in/call",
            "r0 step 2 in/call",
            "r0 step 3 in/call",
            "r0 step 4+ in/call",
            "r0 step 2 n",
            "r0 step 3 n",
            "r0 step 4+ n",
        ]
        table(o, n, keys, lo, ln)
        print("\nper case, total tokens (runs):")
        for c in sorted(set(o) | set(n)):
            fo = f"{o[c]['total']:,.0f} ({o[c]['runs']:.0f})" if c in o else "-"
            fn = f"{n[c]['total']:,.0f} ({n[c]['runs']:.0f})" if c in n else "-"
            print(f"  {c}: {fo} -> {fn}")
        for name, rs in ((lo, old), (ln, new)):
            ts = [breakdown(r)["total"] for r in rs if r["arm"] == arm]
            print(f"run mean {name}: {statistics.fmean(ts):,.2f} over {len(ts)} runs")


if __name__ == "__main__":
    main()
