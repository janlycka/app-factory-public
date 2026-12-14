"""Outside addresses are left out of the spec (evaluation A, round 1; M6d criteria R1).

The baseline showed Shape copying an idea's outside script address into the spec. A built
tool makes no outside requests (brief), so code, not the prompt, drops every sentence,
list item and proposed criterion that names an outside address, and strips the address
from the title. Pure functions; the count is carried on the reply.
"""

import re
from typing import Any

from app_factory.state import ShapeReply

# Top-level domains a bare host may end in. Code words such as `index.html`, `app.js`,
# `data.json`, `Date.now`, `array.at` or `console.info` never end in one of these, so
# `at`, `in`, `is`, `it`, `no`, `us` and `info` are left out.
_TLDS = (
    "com|net|org|io|dev|co|ai|gov|edu|biz|ly|gg|xyz|cz|sk|de|uk|eu|fr|nl|ch|pl"
    "|tv|cc|cloud|online|ru|cn|jp|br|au|ca|es|se|fi|dk"
)
_TAIL = r"[^\s)\]>\"']"  # an address ends at a space or a closing bracket or quote
_ADDRESS = re.compile(
    r"(?:"
    rf"\b[a-z][a-z0-9+.-]*://{_TAIL}+"  # a scheme: https://, ftp://, file://
    rf"|(?<![\w:/])//[a-z0-9-]+(?:\.[a-z0-9-]+)+{_TAIL}*"  # protocol-relative //host
    rf"|\bwww\.[a-z0-9-]+(?:\.[a-z0-9-]+)+{_TAIL}*"  # www.host
    rf"|\b(?:[a-z0-9-]+\.)+(?:{_TLDS})\b(?:/{_TAIL}*)?"  # a bare host, with or without a path
    r")",
    re.IGNORECASE,
)
_SENTENCE_END = re.compile(r"(?<=[.!?])\s+")


def names_one(text: str) -> bool:
    """True when `text` names an outside address."""
    return _ADDRESS.search(text) is not None


def _strings(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, list | tuple):
        return [s for v in value for s in _strings(v)]
    return []


def _clean_text(text: str) -> tuple[str, int]:
    dropped = 0
    lines: list[str] = []
    for line in text.split("\n"):
        if not line.strip():
            lines.append(line)
            continue
        kept = [s for s in _SENTENCE_END.split(line) if s]
        left = [s for s in kept if not names_one(s)]
        dropped += len(kept) - len(left)
        if left:
            lines.append(" ".join(left))
    return "\n".join(lines), dropped


def _clean_title(title: str) -> str:
    out = _ADDRESS.sub("", title)
    out = re.sub(r"\(\s*\)|\[\s*\]", "", out)
    return re.sub(r"\s{2,}", " ", out).strip(" -:,;")


def clean(reply: ShapeReply) -> tuple[ShapeReply, int]:
    """The reply without outside addresses, and how many parts were left out."""
    dropped = 0

    def keep(items: list[str]) -> list[str]:
        nonlocal dropped
        left = [i for i in items if not names_one(i)]
        dropped += len(items) - len(left)
        return left

    text, n = _clean_text(reply.text)
    dropped += n
    title = reply.title
    if names_one(title):
        title = _clean_title(title)
        dropped += 1
    said, implied, gaps, questions = (
        keep(reply.said),
        keep(reply.implied),
        keep(reply.gaps),
        keep(reply.questions),
    )
    criteria = [c for c in reply.criteria if not any(names_one(s) for s in _strings(c))]
    dropped += len(reply.criteria) - len(criteria)
    if not dropped:
        return reply, 0
    cleaned = reply.model_copy(
        update={
            "title": title,
            "text": text,
            "said": said,
            "implied": implied,
            "gaps": gaps,
            "questions": questions,
            "criteria": criteria,
        }
    )
    return cleaned.with_outside_dropped(dropped), dropped
