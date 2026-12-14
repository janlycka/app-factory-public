"""L3 (ADR-004 section 4; 10.3, 10.6, 10.13): cost is decided by the URL the call used.
OpenRouter's `usage.cost` is booked as known; a custom server on a local host is $0 known
(`local`); a custom server elsewhere is unknown whatever it reports, and counts at the worst
case. Schema 4 (`model_calls.server`, `runs.model_server`) migrates from 3 keeping every
row."""

import sqlite3
from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from app_factory import caps, cost, models
from app_factory.caps import Caps
from app_factory.config import ModelServer
from app_factory.record import SCHEMA_VERSION, migrate, open_record
from app_factory.scripted import with_usage
from app_factory.types import ModelCallRecord, RunUsage
from stub_openai import Recorder, mock_transport

OPENROUTER = "https://openrouter.ai/api/v1"
HAIKU = "anthropic/claude-haiku-5.5"


class ListSink:
    def __init__(self) -> None:
        self.booked: list[ModelCallRecord] = []

    def budget(self) -> str | None:
        return None

    def book(self, call: ModelCallRecord) -> None:
        self.booked.append(call)


def _reply(cost_usd: float | None) -> AIMessage:
    return with_usage(AIMessage(content="ok"), 1000, 500, reported_cost_usd=cost_usd)


# --- the pure rule ---


def test_openrouter_reported_cost_is_known() -> None:
    assert cost.call_cost_at(OPENROUTER, HAIKU, _reply(0.0123)) == (0.0123, "reported")


def test_openrouter_without_cost_uses_the_price_table() -> None:
    value, status = cost.call_cost_at(OPENROUTER, HAIKU, _reply(None))
    assert status == "estimate"
    assert value == pytest.approx((1000 * 0.10 + 500 * 0.50) / 1e6)
    assert cost.call_cost_at(OPENROUTER, "some/unpriced", _reply(None)) == (None, "unknown")
    assert cost.call_cost_at(OPENROUTER, HAIKU, None) == (None, "unknown")


@pytest.mark.parametrize(
    "url",
    ["http://127.0.0.1:11434/v1", "http://localhost:1234/v1", "http://192.168.1.20:8000/v1"],
)
def test_a_local_custom_server_is_known_zero(url: str) -> None:
    assert cost.call_cost_at(url, "qwen3:8b", _reply(None)) == (0.0, "local")
    assert cost.call_cost_at(url, "qwen3:8b", None) == (0.0, "local")


@pytest.mark.parametrize("reported", [0.0, 0.5, None])
def test_a_remote_custom_server_is_unknown_whatever_it_says(reported: float | None) -> None:
    url = "https://models.example.com/v1"
    assert cost.call_cost_at(url, HAIKU, _reply(reported)) == (None, "unknown")


def test_no_url_keeps_the_scripted_rules() -> None:
    assert cost.call_cost_at(None, "scripted-light", None) == (0.0, "scripted")
    assert cost.call_cost_at(None, HAIKU, _reply(0.01)) == (0.01, "reported")


def test_unknown_calls_count_at_the_worst_case() -> None:
    limits = Caps(max_cost_usd=caps.UNKNOWN_CALL_WORST_USD)
    assert caps.check_budget(limits, RunUsage(unknown_calls=1)) == "cap:cost"
    assert caps.check_budget(limits, RunUsage(cost_known_usd=0.0, unknown_calls=0)) is None


# --- through the entry point, with a real ChatOpenAI and a mock transport ---


def _call(server: ModelServer, tmp_path: Path, *, cost_usd: float | None = None) -> ListSink:
    env_file = tmp_path / "keys.env"
    env_file.write_text("OPENROUTER_API_KEY=sk-or-test\n")
    provider = models.live_provider(
        server, env_file=env_file, transport=mock_transport(Recorder(), cost=cost_usd)
    )
    sink = ListSink()
    models.invoke_model(
        provider("shape", "light"), [HumanMessage("hi")], seconds=10, what="t", role="t", sink=sink
    )
    return sink


def test_booked_openrouter_call(tmp_path: Path) -> None:
    sink = _call(ModelServer("openrouter", OPENROUTER, HAIKU, HAIKU), tmp_path, cost_usd=0.002)
    (booked,) = sink.booked
    assert (booked.server, booked.cost_usd, booked.cost_status) == ("openrouter", 0.002, "reported")
    assert (booked.input_tokens, booked.output_tokens) == (10, 5)


def test_booked_local_call(tmp_path: Path) -> None:
    server = ModelServer("custom", "http://192.168.1.20:11434/v1", "q", "q")
    (booked,) = _call(server, tmp_path).booked
    assert (booked.server, booked.cost_usd, booked.cost_status) == ("custom", 0.0, "local")


def test_booked_remote_custom_call_reporting_zero(tmp_path: Path) -> None:
    server = ModelServer("custom", "https://models.example.com/v1", HAIKU, HAIKU)
    (booked,) = _call(server, tmp_path, cost_usd=0.0).booked
    assert (booked.server, booked.cost_usd, booked.cost_status) == ("custom", None, "unknown")


# --- schema 4 ---


def test_schema_version_is_at_least_4() -> None:
    assert SCHEMA_VERSION >= 4  # 5 since M5 (ADR-007 section 5)


def _make_v3(path: Path) -> None:
    """A version-3 record: `model_calls` without `server`, `runs` without `model_server`."""
    with sqlite3.connect(path) as conn:
        conn.executescript(
            """
            CREATE TABLE schema_version (version INTEGER NOT NULL);
            INSERT INTO schema_version VALUES (3);
            CREATE TABLE runs (id TEXT PRIMARY KEY, idea TEXT NOT NULL, created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL, status TEXT NOT NULL, stop_reason TEXT,
              caps TEXT NOT NULL, owner_pid INTEGER, owner_started INTEGER,
              owner_thread INTEGER);
            INSERT INTO runs VALUES ('r1', 'idea', '2026-12-04T10:00:00.000Z',
              '2026-12-04T10:00:00.000Z', 'delivered', NULL, '{}', NULL, NULL, NULL);
            CREATE TABLE model_calls (id INTEGER PRIMARY KEY AUTOINCREMENT,
              run_id TEXT NOT NULL, stage TEXT NOT NULL, round INTEGER NOT NULL,
              attempt INTEGER NOT NULL, role TEXT NOT NULL, model_id TEXT NOT NULL,
              at TEXT NOT NULL, duration_ms INTEGER NOT NULL, outcome TEXT NOT NULL,
              input_tokens INTEGER, output_tokens INTEGER, cost_usd REAL,
              cost_status TEXT NOT NULL, error TEXT);
            INSERT INTO model_calls (run_id, stage, round, attempt, role, model_id, at,
              duration_ms, outcome, cost_usd, cost_status) VALUES ('r1', 'shape', 0, 1,
              'shape', 'scripted-light', '2026-12-04T10:00:00.000Z', 3, 'ok', 0.0, 'scripted');
            INSERT INTO model_calls (run_id, stage, round, attempt, role, model_id, at,
              duration_ms, outcome, cost_usd, cost_status) VALUES ('r1', 'review', 0, 1,
              'reviewer:r0', 'x', '2026-12-04T10:00:01.000Z', 3, 'ok', NULL, 'unknown');
            """
        )


def test_a_v3_record_migrates_to_v4_keeping_every_row(tmp_path: Path) -> None:
    path = tmp_path / "v3.sqlite"
    _make_v3(path)
    rec = open_record(path)
    try:
        assert rec.schema_version() == SCHEMA_VERSION
        usage = rec.usage("r1")
        assert (usage.unknown_calls, usage.cost_known_usd) == (1, 0.0)
        assert rec.model_server("r1") is None
    finally:
        rec.close()
    with sqlite3.connect(path) as conn:
        rows = conn.execute("SELECT role, server FROM model_calls ORDER BY id").fetchall()
        assert rows == [("shape", "scripted"), ("reviewer:r0", "scripted")]
        assert conn.execute("SELECT COUNT(*) FROM runs").fetchone() == (1,)
        assert migrate(conn) == SCHEMA_VERSION
        assert migrate(conn) == SCHEMA_VERSION
        assert conn.execute("SELECT COUNT(*) FROM model_calls").fetchone() == (2,)


def test_runs_keep_their_model_server_and_calls_their_server(tmp_path: Path) -> None:
    rec = open_record(tmp_path / "f.sqlite")
    try:
        server = ModelServer("custom", "http://127.0.0.1:11434/v1", "big", "small")
        rec.create_run("r1", "idea", Caps(), model_server=server.to_dict())
        rec.create_run("r2", "idea", Caps())
        assert rec.model_server("r1") == server.to_dict()
        assert rec.model_server("r2") is None
        call = ModelCallRecord.model_validate(
            {
                "role": "shape",
                "model_id": "small",
                "at": "2026-12-04T10:00:00Z",
                "duration_ms": 1,
                "outcome": "ok",
                "cost_usd": 0.0,
                "cost_status": "local",
                "server": "custom",
            }
        )
        rec.sink("r1", "shape", 0, 1).book(call)
        (event,) = [e for e in rec.events_after(0, "r1") if e.type == "model_call"]
        assert event.data["server"] == "custom"
        assert event.data["cost_status"] == "local"
        assert rec.usage("r1").cost_known_usd == 0.0
        assert rec.usage("r1").unknown_calls == 0
    finally:
        rec.close()
