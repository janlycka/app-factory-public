"""What a build step did, in plain words (M29 D1, D2).

One short summary per build round, made only from the run's own records in its state: the
follow-up's request (a feature or a bug), what failed in the round before (checks, criteria,
review findings), the criteria that pass after the round and the ones that started passing,
and the files the round changed. No model call. The builder's own summary is not used: its
"finished" is a claim, not a record (hard rule 11).

Idea text, criterion text, finding text and file names are data (hard rule 6): they are
quoted, clipped and joined into a plain string; the desktop shows it as plain text. Records
an older run does not have give no summary, never an error.
"""

from collections.abc import Mapping
from typing import Any

from app_factory.types import StageRow

MAX_WORDS = 60
"""The whole summary's limit in words (criterion D1: at most about 60)."""
QUOTE_WORDS = 10
"""Words of one quoted criterion or finding."""
REQUEST_WORDS = 12
"""Words of a follow-up's request."""
NAMED = 2
"""Reasons or newly passing criteria named before "and N more"."""
FILES_NAMED = 3

CHECK_WORDS: dict[str, str] = {
    "index-exists": "the page exists",
    "page-opens": "the page opens",
    "console-clean": "no errors in the console",
    "no-external-requests": "no requests to other sites",
    "has-content": "the page has content",
    "pub-get": "the packages install",
    "flutter-analyze": "the code analysis",
    "flutter-test": "the app's own tests",
    "flutter-build-debug": "the app builds",
    "emulator-run": "the app starts on the emulator",
}
CRITERION = "criterion:"


def _clip(text: object, words: int) -> str:
    parts = str(text).split()
    if len(parts) > words:
        return " ".join(parts[:words]) + "…"
    return " ".join(parts)


def _quote(text: object, words: int = QUOTE_WORDS) -> str:
    return f"'{_clip(text, words)}'"


def _named(items: list[str], limit: int = NAMED) -> str:
    shown = items[:limit]
    more = len(items) - len(shown)
    text = ", ".join(shown)
    return f"{text} and {more} more" if more else text


def _by_round(values: Mapping[str, Any], key: str, rnd: int) -> dict[str, Any] | None:
    entries = values.get(key)
    if not isinstance(entries, list):
        return None
    found = None
    for e in entries:
        if isinstance(e, dict) and e.get("round") == rnd:
            found = e  # the last entry of the round wins
    return found


def _criteria_text(values: Mapping[str, Any]) -> dict[str, str]:
    spec = values.get("spec")
    criteria = spec.get("criteria") if isinstance(spec, dict) else None
    out: dict[str, str] = {}
    for c in criteria if isinstance(criteria, list) else []:
        if isinstance(c, dict) and isinstance(c.get("id"), str) and c.get("says"):
            out[c["id"]] = str(c["says"])
    return out


def _results(checks: dict[str, Any] | None) -> dict[str, bool] | None:
    """`{name: passed}` of a checks entry; None when the round has no usable checks."""
    if checks is None or not isinstance(checks.get("items"), list):
        return None
    out: dict[str, bool] = {}
    for item in checks["items"]:
        if isinstance(item, dict) and isinstance(item.get("name"), str):
            out[item["name"]] = item.get("passed") is True
    return out


def _thing(name: str, says: dict[str, str]) -> str:
    """A check or criterion in plain words."""
    if name.startswith(CRITERION):
        cid = name[len(CRITERION) :]
        return _quote(says[cid]) if cid in says else f"criterion {_clip(cid, 1)}"
    return CHECK_WORDS.get(name, _clip(name, 3))


def _failing(results: dict[str, bool], says: dict[str, str]) -> list[str]:
    return [_thing(n, says) for n, ok in results.items() if not ok]


def _opening(values: Mapping[str, Any], rnd: int, request: str | None, says: dict[str, str]) -> str:
    if rnd == 0:
        kind = values.get("kind")
        asked = request if request is not None else values.get("idea")
        if kind == "feature" and asked:
            return f"Added the feature: {_quote(asked, REQUEST_WORDS)}."
        if kind == "fix" and asked:
            return f"Fixed the reported bug: {_quote(asked, REQUEST_WORDS)}."
        return "Built the first version."
    reasons = _failing(_results(_by_round(values, "checks", rnd - 1)) or {}, says)
    review = _by_round(values, "reviews", rnd - 1)
    findings = review.get("findings") if review is not None else None
    for f in findings if isinstance(findings, list) else []:
        if isinstance(f, dict) and f.get("what"):
            reasons.append(_quote(f["what"]))
    if not reasons:
        return f"Fix round {rnd}."
    return f"Fix round {rnd} for: {_named(reasons)}."


def _outcome(values: Mapping[str, Any], rnd: int, says: dict[str, str]) -> list[str]:
    results = _results(_by_round(values, "checks", rnd))
    if results is None:
        return []
    out: list[str] = []
    criteria = {n: ok for n, ok in results.items() if n.startswith(CRITERION)}
    if rnd > 0:
        before = _results(_by_round(values, "checks", rnd - 1)) or {}
        newly = [_thing(n, says) for n, ok in criteria.items() if ok and not before.get(n)]
        if newly:
            out.append(f"Now passing: {_named(newly)}.")
    if criteria:
        noun = "criteria pass" if len(criteria) > 1 else "criterion passes"
        out.append(f"{sum(criteria.values())} of {len(criteria)} {noun}.")
    failing = _failing(results, says)
    if failing:
        out.append(f"{'Failing' if rnd == 0 else 'Still failing'}: {_named(failing)}.")
    return out


def _changed(build: dict[str, Any]) -> list[str]:
    files = build.get("files")
    if not isinstance(files, list):
        return []
    names = [_clip(f, 1) for f in files if isinstance(f, str) and f.strip()]
    if not names:
        return ["Changed no files."]
    shown = names[:FILES_NAMED]
    more = len(names) - len(shown)
    tail = f" and {more} more file{'s' if more > 1 else ''}" if more else ""
    return [f"Changed {', '.join(shown)}{tail}."]


def step_summary(values: Mapping[str, Any], rnd: int, *, request: str | None = None) -> str | None:
    """The summary of build round `rnd`, or None when the run has no record of it."""
    if not isinstance(values, Mapping):
        return None
    build = _by_round(values, "builds", rnd)
    if build is None:
        return None
    says = _criteria_text(values)
    parts = [_opening(values, rnd, request, says), *_outcome(values, rnd, says), *_changed(build)]
    words = " ".join(parts).split()
    if len(words) > MAX_WORDS:
        words = [*words[: MAX_WORDS - 1], words[MAX_WORDS - 1].rstrip(".,;:") + "…"]
    return " ".join(words)


def with_summaries(stages: list[StageRow], values: Any, *, request: str | None) -> list[StageRow]:
    """`stages` with the summary on the last attempt of each build round (M29 D2)."""
    if not isinstance(values, Mapping):
        return stages
    last: dict[int, int] = {}
    for i, row in enumerate(stages):
        if row.stage == "build":
            last[row.round] = i
    out = list(stages)
    for rnd, i in last.items():
        text = step_summary(values, rnd, request=request)
        if text is not None:
            out[i] = stages[i].model_copy(update={"summary": text})
    return out
