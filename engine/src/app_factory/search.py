"""Search over apps and rules (M26, ADR-027 section 2).

Apps: the library's hybrid search (ADR-015) over delivered apps' entries, mapped to app ids,
fused by reciprocal rank fusion with a keyword match over every app (title, requests, spec),
so an app the library does not hold is found too. Rules: a keyword match over each rule's
id, principle, applies-when and reason, fused with a cosine ranking over rule vectors that
the library file caches per (rule text hash, model).

The query is data (hard rule 6): cut to `QUERY_MAX` characters and split into plain words
(`library.query_words`); no FTS5 syntax ever comes from it. Search reads only, except the
rule-vector cache. At most one embedding call per query: the query's vector, with any rule
texts not yet cached in the same call, through `models.embed` (hard rule 7).

This module makes no model call; the engine embeds and hands vectors in.
"""

import hashlib
import re
from collections.abc import Iterable, Mapping, Sequence

from app_factory import library as library_mod
from app_factory.library import Library

QUERY_MAX = 200
"""A query is cut to this many characters."""
MIN_COSINE = 0.3
"""The cosine floor of the embedding side when ADR-015 names none for the model
(`library.min_score_for`): without one every vector would match every query, and the
search would no longer narrow the list."""
RULE_EMBED_MAX = 100
"""At most this many uncached rule texts ride along with one query's embedding call; the
rest stay keyword-only until a later query."""

_WORD = re.compile(r"\w+")


def clean_query(q: str | None) -> str:
    """The query as used: cut to `QUERY_MAX` characters, stripped."""
    return (q or "")[:QUERY_MAX].strip()


def floor_for(model: str) -> float:
    found = library_mod.min_score_for(model)
    return MIN_COSINE if found is None else found


Doc = tuple[str, frozenset[str], frozenset[str]]
"""A document ready for `rank`: its id, the words of its first field, the other words."""


def tokenize(doc_id: str, fields: Sequence[str]) -> Doc:
    """The document's lower-cased words: those of its first field and the rest."""
    head = frozenset(_WORD.findall(fields[0].lower())) if fields else frozenset()
    rest = frozenset(_WORD.findall(" ".join(fields[1:]).lower())) - head
    return doc_id, head, rest


def rank(query: str, docs: Sequence[Doc]) -> list[str]:
    """The ids of the documents matching at least one query word, best first.

    A query word matches a document word it is a prefix of, case-insensitive. Score: per
    query word, 2 when it matches in the document's first field (title, id or principle),
    1 when only in the others; ties keep the documents' order."""
    words = library_mod.query_words(query)
    if not words:
        return []
    scored: list[tuple[int, int, str]] = []
    for pos, (doc_id, head, rest) in enumerate(docs):
        score = 0
        for w in words:
            if any(t.startswith(w) for t in head):
                score += 2
            elif any(t.startswith(w) for t in rest):
                score += 1
        if score:
            scored.append((-score, pos, doc_id))
    return [doc_id for _, _, doc_id in sorted(scored)]


def keyword_ranking(query: str, docs: Iterable[tuple[str, Sequence[str]]]) -> list[str]:
    """`rank` over documents given as (id, fields)."""
    return rank(query, [tokenize(i, f) for i, f in docs])


def fuse(rankings: list[list[str]]) -> list[str]:
    """RRF over the rankings (each deduplicated first), best first."""
    deduped = [list(dict.fromkeys(r)) for r in rankings]
    return [i for i, _ in library_mod.rrf_fuse(deduped, library_mod.RRF_K)]


def library_app_ranking(
    lib: Library, query: str, vector: Sequence[float] | None, model: str | None
) -> list[str]:
    """The library's hybrid ranking mapped to app ids (demo entries have none), each app at
    its best entry's place."""
    hits = lib.search(
        query,
        k=2 * library_mod.TOP_N,
        vector=vector,
        model=model,
        min_score=floor_for(model) if model else None,
    )
    out: list[str] = []
    for hit in hits:
        entry = lib.get(hit.id)
        if entry is not None and entry.app_id and entry.app_id not in out:
            out.append(entry.app_id)
    return out


def rule_text(rule_id: str, principle: str, applies_when: str | None, reason: str) -> str:
    """What is embedded and matched for a rule."""
    return "\n".join(x for x in (rule_id, principle, applies_when or "", reason) if x)


def text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def cosine_ranking(
    vector: Sequence[float], vectors: Mapping[str, Sequence[float]], floor: float
) -> list[str]:
    """Ids whose cosine with `vector` reaches `floor`, nearest first (ties by id), at most
    `library.TOP_N`."""
    scored = sorted(
        (-c, i) for i, v in vectors.items() if (c := library_mod.cosine(vector, v)) >= floor
    )
    return [i for _, i in scored[: library_mod.TOP_N]]
