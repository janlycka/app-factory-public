"""RAGAs context precision and recall over evaluation D's contexts file (ADR-015 section 6).

Reads `<data>/evals/d/<set>/contexts.jsonl` (written by `app_factory.eval_d`; its module
docstring documents the keys) and writes, next to it:

- `ragas-scores.jsonl`: one line per contexts line (case and retrieval mode):
  `set_id, case_id, group, mode, context_precision, context_recall, note`. A score is
  `null` when the metric was skipped, failed or stopped; `note` says which.
- `ragas-summary.json`: the judge, the ragas version, means per mode and per mode and group,
  the calls made, the dollars spent (unknown costs booked at the worst case), and
  `stopped`: `null`, or why the run stopped early.

What is scored, per line:
- `reference` is the expected entries' texts (`reference_contexts`) joined by a blank line;
  `retrieved_contexts` are the retrieved entries' texts, best first.
- A no-fit case (no expected entry) has no reference: both metrics are skipped, no call.
- A line with nothing retrieved: precision is skipped, recall is 0.0 (nothing of the
  reference was found), no call.
- Otherwise ContextPrecision makes one judge call per retrieved context and ContextRecall
  one call. Calls run one at a time.

The judge is `anthropic/claude-haiku-5.5` on OpenRouter through LangChain's ChatOpenAI,
sent with **no temperature** (Claude 5.x refuses one; ragas' own client would send 0.01,
this adapter never does). These calls do not go through the engine's `models.py`: an
exception to hard rule 7, bounded here instead (question 82):

- a live run refuses to start without both `--max-calls` and `--max-usd`;
- before each call: the call count must be below `--max-calls`, and the dollars spent plus
  the worst case of one call (`--worst-call-usd`) must stay within `--max-usd`; otherwise
  the run stops cleanly, writes what it has, and records why in the summary;
- each call's cost is OpenRouter's own `usage.cost` (asked for with `usage.include`); a call
  without one (cut off, failed, not reported) is booked at the worst case, never 0;
- each call has a wall-clock deadline and no retries, so one call is one request.

The key (`OPENROUTER_API_KEY`) comes from the process environment, else from the repo's
`.env` (or `FACTORY_ENV_FILE`), read by name at live-run time only and never printed.

Live run (paid; needs Jan's OK on the spend):
    just ragas-run --set <set-id> --max-calls 300 --max-usd 0.50
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

import httpx
from langchain_core.language_models import BaseChatModel
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, SecretStr
from ragas.llms.base import InstructorBaseRagasLLM
from ragas.metrics.collections import ContextPrecision, ContextRecall

REPO_ROOT = Path(__file__).resolve().parents[2]
JUDGE_MODEL = "anthropic/claude-haiku-5.5"
OPENROUTER_URL = "https://openrouter.ai/api/v1"
KEY_NAME = "OPENROUTER_API_KEY"
CONTEXTS_FILE = "contexts.jsonl"
SCORES_FILE = "ragas-scores.jsonl"
SUMMARY_FILE = "ragas-summary.json"
CONTEXT_KEYS = frozenset(
    {
        "set_id",
        "case_id",
        "group",
        "mode",
        "embedding",
        "question",
        "expected",
        "retrieved",
        "contexts",
        "reference_contexts",
    }
)
METRICS = ("context_precision", "context_recall")
MAX_TOKENS = 4096
REQUEST_TIMEOUT_S = 60.0
CALL_DEADLINE_S = 90.0
WORST_CALL_USD = 0.01
"""One call's worst case: Haiku 5.5 is $0.10/$0.50 per million tokens in/out, a judge prompt
is a few thousand tokens and the answer at most `MAX_TOKENS`, so about $0.003; 0.01 leaves
room for OpenRouter's margin and a longer entry."""


class StopReached(Exception):
    """A stop was reached before a call: the run ends cleanly and records `reason`."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class ContextsError(ValueError):
    """The contexts file is missing or malformed (named by line, never echoing its text)."""


@dataclass
class Budget:
    """The call-count and dollar stops. `before_call` refuses a call that could pass either."""

    max_calls: int
    max_usd: float
    worst_call_usd: float = WORST_CALL_USD
    calls: int = 0
    usd: float = 0.0
    unknown_cost_calls: int = 0

    def before_call(self) -> None:
        if self.calls >= self.max_calls:
            raise StopReached(f"call-count stop: {self.calls} of {self.max_calls} calls made")
        if self.usd + self.worst_call_usd > self.max_usd:
            raise StopReached(
                f"dollar stop: ${self.usd:.4f} spent, the next call may cost up to "
                f"${self.worst_call_usd:.4f}, the stop is ${self.max_usd:.4f}"
            )
        self.calls += 1

    def book(self, cost: float | None) -> None:
        """A cost OpenRouter did not report counts at the worst case, never as 0."""
        if cost is None:
            self.unknown_cost_calls += 1
            self.usd += self.worst_call_usd
        else:
            self.usd += cost


@dataclass
class CostMeter:
    """Reads OpenRouter's `usage.cost` from each response (an httpx response hook)."""

    last_cost: float | None = None

    async def on_response(self, response: httpx.Response) -> None:
        await response.aread()
        self.last_cost = None
        try:
            cost = response.json()["usage"]["cost"]
        except (ValueError, KeyError, TypeError):
            return
        if isinstance(cost, int | float) and not isinstance(cost, bool) and cost >= 0:
            self.last_cost = float(cost)

    def take(self) -> float | None:
        cost, self.last_cost = self.last_cost, None
        return cost


# Ported from Crypto-Shuttle evals/ragas/adapter.py (LangChainRagasLLM, Judge): here with
# a budget checked before each call and the cost booked after it, and only the two
# context metrics.
class LangChainRagasLLM(InstructorBaseRagasLLM):
    def __init__(self, chat: BaseChatModel, budget: Budget, meter: CostMeter) -> None:
        self.chat = chat
        self.budget = budget
        self.meter = meter

    def generate(self, prompt: str, response_model: type[BaseModel]) -> Any:
        return asyncio.run(self.agenerate(prompt, response_model))

    async def agenerate(self, prompt: str, response_model: type[BaseModel]) -> Any:
        self.budget.before_call()
        self.meter.take()
        try:
            return await asyncio.wait_for(
                self.chat.with_structured_output(response_model).ainvoke(prompt),
                CALL_DEADLINE_S,
            )
        finally:
            self.budget.book(self.meter.take())


def judge_chat(
    key: SecretStr, meter: CostMeter, transport: httpx.AsyncBaseTransport | None = None
) -> ChatOpenAI:
    """The judge model. No `temperature` argument: ChatOpenAI then leaves it out of the
    request (tests check the body). `transport` is for tests only."""
    client = httpx.AsyncClient(
        transport=transport,
        timeout=REQUEST_TIMEOUT_S,
        event_hooks={"response": [meter.on_response]},
    )
    return ChatOpenAI(
        model=JUDGE_MODEL,
        base_url=OPENROUTER_URL,
        api_key=key,
        max_retries=0,
        timeout=REQUEST_TIMEOUT_S,
        http_async_client=client,
        # Through the body, not ChatOpenAI's `max_tokens`, which it renames to OpenAI's
        # `max_completion_tokens`; OpenRouter documents `max_tokens`.
        extra_body={"usage": {"include": True}, "max_tokens": MAX_TOKENS},
        default_headers={"X-Title": "App Factory evaluation D"},
    )


class Judge:
    """ContextPrecision and ContextRecall on one judge model, under one budget."""

    def __init__(self, chat: BaseChatModel, budget: Budget, meter: CostMeter) -> None:
        llm = LangChainRagasLLM(chat, budget, meter)
        self.budget = budget
        self.context_precision = ContextPrecision(llm=llm)
        self.context_recall = ContextRecall(llm=llm)

    @classmethod
    def build(
        cls, key: SecretStr, budget: Budget, transport: httpx.AsyncBaseTransport | None = None
    ) -> Judge:
        meter = CostMeter()
        return cls(judge_chat(key, meter, transport), budget, meter)

    async def score(self, line: dict[str, Any]) -> tuple[dict[str, float | None], list[str]]:
        """Both metrics for one contexts line, and notes. `StopReached` propagates."""
        scores: dict[str, float | None] = dict.fromkeys(METRICS)
        notes: list[str] = []
        if not line["reference_contexts"]:
            return scores, ["no reference (no-fit case): skipped"]
        if not line["contexts"]:
            scores["context_recall"] = 0.0
            return scores, ["nothing retrieved: precision skipped, recall 0"]
        kwargs = {
            "user_input": line["question"],
            "reference": "\n\n".join(line["reference_contexts"]),
            "retrieved_contexts": list(line["contexts"]),
        }
        metrics = (
            ("context_precision", self.context_precision),
            ("context_recall", self.context_recall),
        )
        for name, metric in metrics:
            try:
                result = await metric.ascore(**kwargs)
            except StopReached:
                raise
            except Exception as exc:  # a failed call is a missing score, not a crash
                notes.append(f"{name} failed: {type(exc).__name__}")
                continue
            value = float(result.value)
            if math.isnan(value):
                notes.append(f"{name}: no verdict")
            else:
                scores[name] = round(value, 4)
        return scores, notes


def read_contexts(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise ContextsError(f"no contexts file at {path}; run `factory eval d run` first")
    lines: list[dict[str, Any]] = []
    for number, raw in enumerate(path.read_text("utf-8").splitlines(), start=1):
        if not raw.strip():
            continue
        try:
            item = json.loads(raw)
        except json.JSONDecodeError:
            raise ContextsError(f"{path.name} line {number}: not JSON") from None
        if not isinstance(item, dict) or set(item) != CONTEXT_KEYS:
            raise ContextsError(f"{path.name} line {number}: keys are not the contexts keys")
        for key in ("contexts", "reference_contexts"):
            if not isinstance(item[key], list) or not all(isinstance(t, str) for t in item[key]):
                raise ContextsError(f"{path.name} line {number}: {key} is not a list of text")
        lines.append(item)
    return lines


def _mean(values: Sequence[float | None]) -> float | None:
    present = [v for v in values if v is not None]
    return round(sum(present) / len(present), 4) if present else None


def summarise(rows: list[dict[str, Any]]) -> dict[str, Any]:
    def block(selected: list[dict[str, Any]]) -> dict[str, Any]:
        return {
            "lines": len(selected),
            **{f"{m}_mean": _mean([r[m] for r in selected]) for m in METRICS},
            **{f"{m}_scored": sum(r[m] is not None for r in selected) for m in METRICS},
        }

    modes = sorted({r["mode"] for r in rows})
    return {
        mode: {
            "all": block([r for r in rows if r["mode"] == mode]),
            "by_group": {
                group: block([r for r in rows if r["mode"] == mode and r["group"] == group])
                for group in sorted({r["group"] for r in rows if r["mode"] == mode})
            },
        }
        for mode in modes
    }


@dataclass
class RunResult:
    scores_path: Path
    summary_path: Path
    stopped: str | None
    rows: list[dict[str, Any]] = field(default_factory=list)


async def score_set(
    set_dir: Path, judge: Judge, *, modes: Sequence[str] | None = None, limit: int | None = None
) -> RunResult:
    """Score a set's contexts file; write per-line scores and the summary next to it."""
    lines = read_contexts(set_dir / CONTEXTS_FILE)
    if modes:
        lines = [line for line in lines if line["mode"] in modes]
    if limit is not None:
        lines = lines[:limit]
    started = datetime.now(UTC).isoformat(timespec="seconds")
    scores_path = set_dir / SCORES_FILE
    rows: list[dict[str, Any]] = []
    stopped: str | None = None
    with scores_path.open("w", encoding="utf-8") as out:
        for line in lines:
            try:
                scores, notes = await judge.score(line)
            except StopReached as stop:
                stopped = stop.reason
                break
            row = {
                "set_id": line["set_id"],
                "case_id": line["case_id"],
                "group": line["group"],
                "mode": line["mode"],
                **scores,
                "note": "; ".join(notes) or None,
            }
            rows.append(row)
            out.write(json.dumps(row, ensure_ascii=False) + "\n")
            out.flush()
    budget = judge.budget
    summary = {
        "judge": JUDGE_MODEL,
        "temperature": None,
        "ragas_version": version("ragas"),
        "started": started,
        "finished": datetime.now(UTC).isoformat(timespec="seconds"),
        "lines_in_file": len(lines),
        "lines_scored": len(rows),
        "complete": stopped is None,
        "stopped": stopped,
        "stops": {"max_calls": budget.max_calls, "max_usd": budget.max_usd},
        "worst_call_usd": budget.worst_call_usd,
        "calls": budget.calls,
        "usd": round(budget.usd, 6),
        "unknown_cost_calls": budget.unknown_cost_calls,
        "modes": summarise(rows),
    }
    summary_path = set_dir / SUMMARY_FILE
    summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return RunResult(scores_path, summary_path, stopped, rows)


def _env_value(path: Path, name: str) -> str | None:
    """`name`'s value in an env file (`KEY=VALUE`, optional `export `, one pair of quotes),
    as `app_factory.config.read_env_file` reads it; every other line is skipped unread."""
    if not path.is_file():
        return None
    for raw in path.read_text("utf-8").splitlines():
        line = raw.strip()
        if line.startswith("export "):
            line = line[len("export ") :].lstrip()
        key, sep, value = line.partition("=")
        if not sep or key.strip() != name:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        return value
    return None


def read_key() -> SecretStr:
    """The judge's key, at live-run time only. Never printed; the error names the variable."""
    value = os.environ.get(KEY_NAME) or _env_value(
        Path(os.environ.get("FACTORY_ENV_FILE") or REPO_ROOT / ".env"), KEY_NAME
    )
    if not value:
        raise SystemExit(f"{KEY_NAME} is not set (environment or .env)")
    return SecretStr(value)


def _positive_int(text: str) -> int:
    value = int(text)
    if value <= 0:
        raise argparse.ArgumentTypeError("must be above 0")
    return value


def _positive_float(text: str) -> float:
    value = float(text)
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError("must be above 0")
    return value


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="ragas-run",
        description="Paid: RAGAs context precision and recall over an evaluation D set.",
    )
    parser.add_argument("--set", required=True, dest="set_id", help="evaluation D set id")
    parser.add_argument(
        "--max-calls", required=True, type=_positive_int, help="stop after this many calls"
    )
    parser.add_argument(
        "--max-usd", required=True, type=_positive_float, help="stop before passing this spend"
    )
    parser.add_argument(
        "--worst-call-usd",
        type=_positive_float,
        default=WORST_CALL_USD,
        help=f"one call's worst-case cost (default {WORST_CALL_USD})",
    )
    parser.add_argument("--data-dir", type=Path, help="default: FACTORY_DATA_DIR or <repo>/data")
    parser.add_argument(
        "--mode", action="append", choices=("keyword", "embedding", "hybrid"), dest="modes"
    )
    parser.add_argument("--limit", type=_positive_int, help="score only the first N lines")
    return parser.parse_args(argv)


def main(
    argv: Sequence[str] | None = None,
    *,
    key_reader: Callable[[], SecretStr] = read_key,
    transport: httpx.AsyncBaseTransport | None = None,
) -> int:
    args = parse_args(argv)  # refuses (exit 2) without both stops, before anything else
    data_dir = args.data_dir or Path(os.environ.get("FACTORY_DATA_DIR") or REPO_ROOT / "data")
    set_dir = data_dir / "evals" / "d" / args.set_id
    read_contexts(set_dir / CONTEXTS_FILE)  # a bad file fails before the key is read
    budget = Budget(args.max_calls, args.max_usd, args.worst_call_usd)
    judge = Judge.build(key_reader(), budget, transport)
    result = asyncio.run(score_set(set_dir, judge, modes=args.modes, limit=args.limit))
    print(f"{len(result.rows)} lines scored, {budget.calls} calls, ${budget.usd:.4f}")
    if result.stopped:
        print(f"stopped: {result.stopped}")
    print(f"-> {result.scores_path}\n-> {result.summary_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
