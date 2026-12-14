"""M9 L7: the RAGAs adapter, offline. The "fake judge" is a fake OpenRouter behind an httpx
MockTransport, so every test runs the real ChatOpenAI, ragas metrics and budget code; only
the server is scripted. No test reads `.env` or reaches the network."""

import asyncio
import json
import re
from pathlib import Path
from typing import Any

import httpx
import pytest
from pydantic import SecretStr

import adapter
from adapter import CONTEXTS_FILE, SCORES_FILE, SUMMARY_FILE, Budget, Judge, score_set

A = "Alpha: a habit tracker that counts streaks."
B = "Beta: a recipe box with shopping lists."
C = "Gamma: a monthly budget sheet."


def line(case_id: str, mode: str, contexts: list[str], reference: list[str]) -> dict[str, Any]:
    return {
        "set_id": "s1",
        "case_id": case_id,
        "group": "no-fit" if not reference else "easy",
        "mode": mode,
        "embedding": "bag-of-words (scripted)",
        "question": f"An app for {case_id}",
        "expected": ["e"] * len(reference),
        "retrieved": ["r"] * len(contexts),
        "contexts": contexts,
        "reference_contexts": reference,
    }


LINES = [
    line("c1", "keyword", [A, B, C], [A]),  # verdicts 1,0,0 -> precision 1.0; recall 1.0
    line("c1", "hybrid", [B, A], [A]),  # verdicts 0,1 -> precision 0.5; recall 1.0
    line("c2", "keyword", [B], [A, C]),  # verdict 0 -> precision 0.0; recall 0.0
    line("c3", "keyword", [A], []),  # no-fit: skipped, no call
    line("c4", "hybrid", [], [A]),  # nothing retrieved: recall 0, no call
]
CALLS_FOR_ALL = 4 + 3 + 2


class FakeOpenRouter:
    """Answers ragas' prompts by rule: a context is useful when it is part of the reference;
    a reference statement (one entry text) is attributed when it is in the context."""

    def __init__(self, cost: float | None = 0.001) -> None:
        self.cost = cost
        self.bodies: list[dict[str, Any]] = []
        self.urls: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        self.bodies.append(body)
        self.urls.append(str(request.url))
        prompt = body["messages"][-1]["content"]
        match = re.search(r"input: (\{.*?\n\})\nOutput:\s*$", prompt, re.S)
        assert match, "ragas prompt shape changed"
        data = json.loads(match.group(1))
        schema = body["response_format"]["json_schema"]["name"]
        if schema == "ContextPrecisionOutput":
            answer: dict[str, Any] = {
                "reason": "fake",
                "verdict": int(data["context"] in data["answer"]),
            }
        elif schema == "ContextRecallOutput":
            answer = {
                "classifications": [
                    {"statement": s, "reason": "fake", "attributed": int(s in data["context"])}
                    for s in data["answer"].split("\n\n")
                ]
            }
        else:
            raise AssertionError(f"unexpected schema {schema}")
        usage: dict[str, Any] = {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}
        if self.cost is not None:
            usage["cost"] = self.cost
        return httpx.Response(
            200,
            json={
                "id": "gen-1",
                "object": "chat.completion",
                "created": 0,
                "model": adapter.JUDGE_MODEL,
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": json.dumps(answer)},
                        "finish_reason": "stop",
                    }
                ],
                "usage": usage,
            },
        )


@pytest.fixture(autouse=True)
def no_key_no_env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """No test may see a real key or read the repo's .env."""
    monkeypatch.delenv(adapter.KEY_NAME, raising=False)
    monkeypatch.setenv("FACTORY_ENV_FILE", str(tmp_path / "no.env"))

    def refuse(*_: object, **__: object) -> None:
        raise AssertionError("a test tried to read the key")

    monkeypatch.setattr(adapter, "read_key", refuse)


def write_set(tmp_path: Path) -> Path:
    set_dir = tmp_path / "data" / "evals" / "d" / "s1"
    set_dir.mkdir(parents=True)
    text = "".join(json.dumps(item) + "\n" for item in LINES)
    (set_dir / CONTEXTS_FILE).write_text(text, encoding="utf-8")
    return set_dir


def run(set_dir: Path, server: FakeOpenRouter, budget: Budget) -> adapter.RunResult:
    judge = Judge.build(SecretStr("test-key"), budget, httpx.MockTransport(server))
    return asyncio.run(score_set(set_dir, judge))


def by_key(rows: list[dict[str, Any]]) -> dict[tuple[str, str], dict[str, Any]]:
    return {(r["case_id"], r["mode"]): r for r in rows}


def test_scores_from_a_tiny_contexts_file(tmp_path: Path) -> None:
    set_dir = write_set(tmp_path)
    server = FakeOpenRouter()
    result = run(set_dir, server, Budget(max_calls=100, max_usd=1.0))

    assert result.stopped is None
    rows = by_key([json.loads(x) for x in (set_dir / SCORES_FILE).read_text().splitlines()])
    assert rows[("c1", "keyword")]["context_precision"] == 1.0
    assert rows[("c1", "keyword")]["context_recall"] == 1.0
    assert rows[("c1", "hybrid")]["context_precision"] == 0.5
    assert rows[("c1", "hybrid")]["context_recall"] == 1.0
    assert rows[("c2", "keyword")]["context_precision"] == 0.0
    assert rows[("c2", "keyword")]["context_recall"] == 0.0
    assert rows[("c3", "keyword")]["context_precision"] is None
    assert rows[("c3", "keyword")]["context_recall"] is None
    assert "no-fit" in rows[("c3", "keyword")]["note"]
    assert rows[("c4", "hybrid")]["context_precision"] is None
    assert rows[("c4", "hybrid")]["context_recall"] == 0.0
    assert len(server.bodies) == CALLS_FOR_ALL

    summary = json.loads((set_dir / SUMMARY_FILE).read_text())
    assert summary["complete"] is True
    assert summary["stopped"] is None
    assert summary["ragas_version"] == "0.4.3"
    assert summary["judge"] == "anthropic/claude-haiku-5.5"
    assert summary["calls"] == CALLS_FOR_ALL
    assert summary["usd"] == pytest.approx(CALLS_FOR_ALL * 0.001)
    assert summary["unknown_cost_calls"] == 0
    keyword = summary["modes"]["keyword"]["all"]
    assert keyword["context_precision_mean"] == 0.5  # (1.0 + 0.0) / 2, c3 skipped
    assert keyword["context_recall_mean"] == 0.5
    assert summary["modes"]["hybrid"]["all"]["context_recall_mean"] == 0.5  # (1.0 + 0.0) / 2


def test_request_has_no_temperature(tmp_path: Path) -> None:
    set_dir = write_set(tmp_path)
    server = FakeOpenRouter()
    run(set_dir, server, Budget(max_calls=100, max_usd=1.0))

    assert server.bodies
    for body in server.bodies:
        assert "temperature" not in body
        assert body["model"] == "anthropic/claude-haiku-5.5"
        assert body["usage"] == {"include": True}  # OpenRouter reports cost only if asked
        assert body["max_tokens"] == adapter.MAX_TOKENS
        assert "max_completion_tokens" not in body
    assert all(u.startswith("https://openrouter.ai/api/v1/") for u in server.urls)


@pytest.mark.parametrize(
    "argv",
    [
        ["--set", "s1"],
        ["--set", "s1", "--max-calls", "10"],
        ["--set", "s1", "--max-usd", "0.5"],
        ["--set", "s1", "--max-calls", "0", "--max-usd", "0.5"],
        ["--set", "s1", "--max-calls", "10", "--max-usd", "0"],
        ["--set", "s1", "--max-calls", "10", "--max-usd", "nan"],
    ],
)
def test_live_run_refuses_without_both_stops(tmp_path: Path, argv: list[str]) -> None:
    set_dir = write_set(tmp_path)
    server = FakeOpenRouter()
    asked: list[bool] = []

    def key() -> SecretStr:
        asked.append(True)
        return SecretStr("test-key")

    args = [*argv, "--data-dir", str(tmp_path / "data")]
    with pytest.raises(SystemExit) as exit_info:
        adapter.main(args, key_reader=key, transport=httpx.MockTransport(server))
    assert exit_info.value.code == 2
    assert asked == []  # the key is never read
    assert server.bodies == []
    assert not (set_dir / SUMMARY_FILE).exists()


def test_live_run_with_both_stops_runs(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    set_dir = write_set(tmp_path)
    server = FakeOpenRouter()
    args = ["--set", "s1", "--max-calls", "50", "--max-usd", "0.5"]
    code = adapter.main(
        [*args, "--data-dir", str(tmp_path / "data")],
        key_reader=lambda: SecretStr("secret-test-key"),
        transport=httpx.MockTransport(server),
    )
    assert code == 0
    assert len(server.bodies) == CALLS_FOR_ALL
    assert json.loads((set_dir / SUMMARY_FILE).read_text())["complete"] is True
    assert "secret-test-key" not in capsys.readouterr().out


def test_stops_at_the_call_count(tmp_path: Path) -> None:
    set_dir = write_set(tmp_path)
    server = FakeOpenRouter()
    result = run(set_dir, server, Budget(max_calls=5, max_usd=1.0))

    assert len(server.bodies) == 5  # the sixth call is never sent
    assert result.stopped is not None and result.stopped.startswith("call-count stop")
    summary = json.loads((set_dir / SUMMARY_FILE).read_text())
    assert summary["complete"] is False
    assert summary["stopped"] == result.stopped
    assert summary["calls"] == 5
    assert summary["lines_scored"] == 1  # the first line (4 calls) finished, the second not
    assert len((set_dir / SCORES_FILE).read_text().splitlines()) == 1


def test_stops_at_the_dollar_stop(tmp_path: Path) -> None:
    set_dir = write_set(tmp_path)
    server = FakeOpenRouter(cost=0.001)
    # A call starts only if spent + worst case (0.002) stays within 0.0055: calls 1-4 do
    # (0.003 + 0.002 = 0.005), the fifth would not (0.004 + 0.002 = 0.006).
    budget = Budget(max_calls=100, max_usd=0.0055, worst_call_usd=0.002)
    result = run(set_dir, server, budget)

    assert len(server.bodies) == 4
    assert result.stopped is not None and result.stopped.startswith("dollar stop")
    summary = json.loads((set_dir / SUMMARY_FILE).read_text())
    assert summary["stopped"] == result.stopped
    assert summary["usd"] == pytest.approx(0.004)
    assert summary["usd"] <= summary["stops"]["max_usd"]


def test_unreported_cost_counts_at_the_worst_case(tmp_path: Path) -> None:
    set_dir = write_set(tmp_path)
    server = FakeOpenRouter(cost=None)
    budget = Budget(max_calls=100, max_usd=0.035, worst_call_usd=0.01)
    result = run(set_dir, server, budget)

    assert len(server.bodies) == 3  # 0.03 + 0.01 > 0.035 stops the fourth
    assert result.stopped is not None and result.stopped.startswith("dollar stop")
    summary = json.loads((set_dir / SUMMARY_FILE).read_text())
    assert summary["unknown_cost_calls"] == 3
    assert summary["usd"] == pytest.approx(0.03)


def test_malformed_contexts_file_is_refused_before_the_key(tmp_path: Path) -> None:
    set_dir = write_set(tmp_path)
    (set_dir / CONTEXTS_FILE).write_text('{"secret idea": 1}\n', encoding="utf-8")
    with pytest.raises(adapter.ContextsError, match="line 1") as info:
        adapter.main(
            [
                "--set",
                "s1",
                "--max-calls",
                "5",
                "--max-usd",
                "0.1",
                "--data-dir",
                str(tmp_path / "data"),
            ],
            key_reader=lambda: pytest.fail("key read"),
        )
    assert "secret idea" not in str(info.value)
