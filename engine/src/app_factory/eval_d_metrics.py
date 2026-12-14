"""Evaluation D's numbers and write-up (ADR-015 section 6), scored by code, no judge.

Per case, per mode (`keyword`, `embedding`, `hybrid`) and per library size, `eval_d`
writes the search's ranking (its top `RANK_DEPTH`). From it:

- **hit@3**: a case is a hit when any of its expected entries is among the top 3.
- **MRR**: the mean of 1 / (rank of the first expected entry), 0 when none is in the top
  `RANK_DEPTH` (so it is MRR@20).
- **No-fit cases** (`expected: []`) have no right answer to find, so they take no part in
  hit@3 or MRR. They are counted on their own: `no_fit_empty` is how many came back with
  nothing at all. Embedding and hybrid search apply the model's cosine floor
  (`library.min_score_for`, question 88), as `plan` does; keyword search and models with no
  floor (the scripted one) have none, so a shared word is enough to return three.
- **Groups** come from the case's note, the words before its first colon ("Easy",
  "Paraphrase", "Near-neighbour", "Follow-up", "No fit"), lower-cased with spaces as `-`.
"""

import re
from collections.abc import Iterable, Sequence
from typing import Any

MODES = ("keyword", "embedding", "hybrid")
K = 3
"""Precedents a plan takes: the hit window."""
RANK_DEPTH = 20
"""How deep a ranking is kept for MRR (the library's `TOP_N`)."""
GROUPS = ("easy", "paraphrase", "near-neighbour", "follow-up", "no-fit")
HEADLINE = "demo"
"""The scale label of the headline library: the demo entries only, as shipped."""
REGRESSION_COLUMNS = (
    "date",
    "set",
    "kind",
    "engine",
    "lock",
    "embedding",
    "library",
    "entries",
    "mode",
    "hit@3",
    "MRR",
    "scored",
    "no-fit empty",
    "reading",
)


def group_of(note: str) -> str:
    """The case's group from its note: the words before the first colon, else `other`."""
    head, colon, _ = note.partition(":")
    if not colon:
        return "other"
    name = re.sub(r"\s+", "-", head.strip().lower())
    return name if name in GROUPS else "other"


def score(expected: Sequence[str], ranking: Sequence[str]) -> dict[str, Any]:
    """`hit` (an expected id in the top `K`), `rr` (1 / first rank, 0.0 when none) and
    `first_rank`; all None for a no-fit case (`expected` empty)."""
    if not expected:
        return {"hit": None, "rr": None, "first_rank": None}
    want = set(expected)
    first = next((i for i, eid in enumerate(ranking, start=1) if eid in want), None)
    return {
        "hit": first is not None and first <= K,
        "rr": 0.0 if first is None else 1.0 / first,
        "first_rank": first,
    }


def _rate(part: float, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def _aggregate(lines: Iterable[dict[str, Any]]) -> dict[str, Any]:
    lines = list(lines)
    scored = [ln for ln in lines if ln["expected"]]
    no_fit = [ln for ln in lines if not ln["expected"]]
    hits = sum(1 for ln in scored if ln["hit"])
    return {
        "cases": len(lines),
        "scored": len(scored),
        "hits": hits,
        "hit_at_3": _rate(hits, len(scored)),
        "mrr": _rate(sum(float(ln["rr"]) for ln in scored), len(scored)),
        "no_fit": len(no_fit),
        "no_fit_empty": sum(1 for ln in no_fit if not ln["ranking"]),
    }


def summarize(lines: Sequence[dict[str, Any]]) -> dict[str, dict[str, dict[str, Any]]]:
    """`{scale: {mode: {size, cases, scored, hits, hit_at_3, mrr, no_fit, no_fit_empty,
    groups: {group: the same without size and groups}}}}` from the result lines."""
    out: dict[str, dict[str, dict[str, Any]]] = {}
    scales = list(dict.fromkeys(ln["scale"] for ln in lines))
    for scale in scales:
        out[scale] = {}
        for mode in MODES:
            mine = [ln for ln in lines if ln["scale"] == scale and ln["mode"] == mode]
            if not mine:
                continue
            agg = _aggregate(mine)
            agg["size"] = mine[0]["size"]
            groups = list(dict.fromkeys(ln.get("group", "other") for ln in mine))
            agg["groups"] = {
                g: _aggregate(ln for ln in mine if ln.get("group", "other") == g) for g in groups
            }
            out[scale][mode] = agg
    return out


# --- the write-up ---


def _cell(value: Any) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, float):
        return f"{value:.2f}"
    return str(value).replace("|", "/").replace("\n", " ")


def _table(head: Sequence[str], rows: Sequence[Sequence[Any]]) -> list[str]:
    out = ["| " + " | ".join(head) + " |", "|" + "|".join(" --- " for _ in head) + "|"]
    out += ["| " + " | ".join(_cell(v) for v in row) + " |" for row in rows]
    return out


def _scale_name(scale: str, size: Any) -> str:
    return f"demo ({size})" if scale == HEADLINE else f"scale {scale} ({size})"


def _engine(facts: dict[str, Any]) -> str:
    commit = str(facts.get("engine_commit") or "unknown")[:8]
    return commit + (" (dirty)" if facts.get("engine_clean") is False else "")


def write_up(
    facts: dict[str, Any], summary: dict[str, Any], lines: Sequence[dict[str, Any]]
) -> str:
    """The set's write-up: facts, method, the numbers per library and mode, the groups of
    the headline library, and the near-neighbour cases one by one."""
    scales: dict[str, dict[str, Any]] = summary.get("scales") or {}
    label = facts.get("embedding") or ""
    out = [f"# Evaluation D: {facts.get('set_id')}", ""]
    out += ["The library's retrieval: precedents for an idea, scored by code.", ""]
    out += ["## Set", ""]
    out += _table(
        ("fact", "value"),
        [
            ("set id", facts.get("set_id")),
            ("kind", facts.get("kind")),
            ("lock hash", facts.get("lock")),
            ("engine commit", _engine(facts)),
            ("embedding", label),
            ("embedding model", facts.get("embedding_model")),
            ("server", facts.get("server")),
            ("seed", facts.get("seed")),
            ("started", facts.get("started_at")),
            ("cases", facts.get("cases")),
            ("demo entries", facts.get("demo_entries")),
            ("distractors", facts.get("distractor_entries")),
        ],
    )
    out += ["", "## Method", ""]
    out += [
        "- Query: the case's idea. Each library is built for this set in its set folder from"
        " the demo entries (and, for the scale runs, distractors), never from the data"
        " folder's own `library.sqlite`.",
        "- D queries with the case's idea, while plan queries with the approved spec's title"
        " and text, so these numbers are about short ideas, not specs.",
        "- Modes: `keyword` (FTS5, bm25), `embedding` (cosine), `hybrid` (both top 20, RRF"
        " k = 60), the engine's own `Library.search`.",
        f"- hit@3: an expected entry is among the top 3. MRR: 1 / rank of the first expected"
        f" entry within the top {RANK_DEPTH}, else 0.",
        '- No-fit cases (no expected entry) are not in hit@3 or MRR; "no-fit empty" counts'
        " those for which the search returned nothing (embedding and hybrid apply the"
        " model's cosine floor, as plan does; keyword search and the scripted model have"
        " none, so a shared word is enough to return three).",
        f"- `embedding` here is **{label}**"
        + (
            ": a blake2b hash of each word into 64 dimensions, so it measures shared"
            " words, not meaning. It is no evidence about a real embedding model."
            if facts.get("kind") == "offline"
            else "."
        ),
        "- Scale runs: the demo entries plus distractors, cut to about the named size. A"
        " smaller library is a fixed, seeded subset that always holds every expected entry"
        " of the cases scored at that size; where all expected entries would fill more than"
        f" {int(float(facts.get('expected_share') or 0) * 100)}% of the library, a seeded"
        " subset of the cases is scored (listed per scale below). No-fit cases are always"
        " scored.",
    ]
    out += ["", "## Numbers", ""]
    rows = []
    for scale, modes in scales.items():
        for mode in MODES:
            agg = modes.get(mode)
            if agg is None:
                continue
            rows.append(
                (
                    _scale_name(scale, agg.get("size")),
                    mode,
                    agg.get("hit_at_3"),
                    agg.get("mrr"),
                    f"{agg.get('hits')} / {agg.get('scored')}",
                    f"{agg.get('no_fit_empty')} / {agg.get('no_fit')}",
                )
            )
    out += _table(("library", "mode", "hit@3", "MRR", "hits / scored", "no-fit empty"), rows)
    headline = scales.get(HEADLINE)
    if headline:
        out += ["", "## Groups (demo library, hit@3 / MRR)", ""]
        groups = list(dict.fromkeys(g for m in headline.values() for g in m.get("groups", {})))
        grows = []
        for g in groups:
            row: list[Any] = [g]
            for mode in MODES:
                agg = (headline.get(mode) or {}).get("groups", {}).get(g)
                if agg is None or not agg.get("scored"):
                    row.append(
                        f"empty {agg.get('no_fit_empty')} / {agg.get('no_fit')}" if agg else None
                    )
                else:
                    row.append(f"{_cell(agg.get('hit_at_3'))} / {_cell(agg.get('mrr'))}")
            grows.append(row)
        out += _table(("group", *MODES), grows)
    near = [ln for ln in lines if ln["scale"] == HEADLINE and ln.get("group") == "near-neighbour"]
    if near:
        out += ["", "## Near-neighbour cases (demo library)", ""]
        out += ["First rank of an expected entry (n/a: not in the top 20); top 3 returned.", ""]
        nrows = [
            (ln["case_id"], ln["mode"], ", ".join(ln["expected"]), ln["first_rank"],
             ", ".join(ln["ranking"][:K]))
            for ln in near
        ]  # fmt: skip
        out += _table(("case", "mode", "expected", "first rank", "top 3"), nrows)
    members = facts.get("scales") or {}
    if members:
        out += ["", "## Scale libraries", ""]
        srows = [
            (name, len(m.get("entries", [])), len(m.get("cases", [])), m.get("cases_left_out"))
            for name, m in members.items()
        ]
        out += _table(("library", "entries", "cases scored", "cases left out"), srows)
    out += ["", "Contexts for the RAGAs step: `contexts.jsonl` in the set folder.", ""]
    return "\n".join(out)


def regression_rows(facts: dict[str, Any], summary: dict[str, Any]) -> str:
    """One row per library and mode for a D table (`REGRESSION_COLUMNS`). The embedding
    column names what was measured; rows of different embeddings or servers are never
    compared with each other."""
    set_id = str(facts.get("set_id") or "")
    date = str(facts.get("started_at") or "")[:10]
    out = []
    for scale, modes in (summary.get("scales") or {}).items():
        for mode in MODES:
            agg = modes.get(mode)
            if agg is None:
                continue
            cells = (
                date,
                set_id,
                facts.get("kind"),
                _engine(facts),
                str(facts.get("lock") or "")[:8],
                facts.get("embedding"),
                scale,
                agg.get("size"),
                mode,
                agg.get("hit_at_3"),
                agg.get("mrr"),
                agg.get("scored"),
                f"{agg.get('no_fit_empty')} / {agg.get('no_fit')}",
                "baseline",
            )
            out.append("| " + " | ".join(_cell(c) for c in cells) + " |")
    return "\n".join(out)
