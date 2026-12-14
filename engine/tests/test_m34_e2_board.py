"""M34 E2 (ADR-031): `GET /board` runs `FACTORY_BOARD_SCRIPT` with `--json` only.

Unset or missing: 404 `board not set up`. Set: the script's JSON under `board`. A script
that exits non-zero, prints no JSON or runs past the deadline: 502 with a reason. Two
requests within 5 s run the script once. Without the token: 401. The board scripts are
tiny Python files in `tmp_path`; no network."""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app_factory import api, board
from app_factory.config import Settings
from fakes_api import AUTH, GRAPH, TOKEN, FakeEngine, FakeEvents

PRINT_ARGS = """\
import json, os, sys
count = os.path.join(os.path.dirname(os.path.abspath(__file__)), "count")
with open(count, "a") as f:
    f.write("x")
print(json.dumps({"argv": sys.argv[1:], "lines": [{"name": "build", "count": 3}],
                  "api_key_seen": "OPENROUTER_API_KEY" in os.environ}))
"""


def _client(b: board.Board | None = None) -> TestClient:
    return TestClient(api.create_app(FakeEngine(), FakeEvents(), TOKEN, GRAPH, board=b))  # type: ignore[arg-type]


def _script(tmp_path: Path, body: str) -> Path:
    path = tmp_path / "board_script.py"
    path.write_text(body, encoding="utf-8")
    return path


def _detail(resp: Any) -> dict[str, Any]:
    return resp.json()["detail"]


def test_unset_or_missing_is_404() -> None:
    resp = _client().get("/board", headers=AUTH)  # FakeEngine has no settings
    assert resp.status_code == 404
    assert _detail(resp)["error"] == "board not set up"
    resp = _client(board.Board(None)).get("/board", headers=AUTH)
    assert resp.status_code == 404
    resp = _client(board.Board(Path("/nonexistent/board.py"))).get("/board", headers=AUTH)
    assert resp.status_code == 404
    assert _detail(resp)["error"] == "board not set up"


def test_the_scripts_json_under_board(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-must-not-reach-the-script")
    client = _client(board.Board(_script(tmp_path, PRINT_ARGS)))
    resp = client.get("/board", headers=AUTH)
    assert resp.status_code == 200
    body = resp.json()
    assert set(body) == {"board", "read_at"}
    assert body["board"]["argv"] == ["--json"]  # only `--json`, nothing else
    assert body["board"]["lines"] == [{"name": "build", "count": 3}]
    assert body["board"]["api_key_seen"] is False  # hard rule 9: the child environment
    datetime.fromisoformat(body["read_at"])


def test_two_requests_within_five_seconds_run_the_script_once(tmp_path: Path) -> None:
    client = _client(board.Board(_script(tmp_path, PRINT_ARGS)))
    first = client.get("/board", headers=AUTH)
    second = client.get("/board", headers=AUTH)
    assert first.status_code == second.status_code == 200
    assert first.json() == second.json()
    assert (tmp_path / "count").read_text() == "x"


def test_after_the_cache_the_script_runs_again(tmp_path: Path) -> None:
    client = _client(board.Board(_script(tmp_path, PRINT_ARGS), cache_seconds=0.0))
    client.get("/board", headers=AUTH)
    client.get("/board", headers=AUTH)
    assert (tmp_path / "count").read_text() == "xx"


@pytest.mark.parametrize(
    ("body", "reason"),
    [
        ("import sys\nsys.exit(1)\n", "exited with 1"),
        ("print('not json at all')\n", "no JSON"),
        ("", "no JSON"),  # silent
    ],
)
def test_a_failing_or_silent_script_is_502(tmp_path: Path, body: str, reason: str) -> None:
    resp = _client(board.Board(_script(tmp_path, body))).get("/board", headers=AUTH)
    assert resp.status_code == 502
    assert reason in _detail(resp)["error"]


def test_a_slow_script_is_502(tmp_path: Path) -> None:
    slow = _script(tmp_path, "import time\ntime.sleep(10)\nprint('{}')\n")
    resp = _client(board.Board(slow, timeout=0.5)).get("/board", headers=AUTH)
    assert resp.status_code == 502
    assert "timed out" in _detail(resp)["error"]


def test_the_deadline_is_thirty_seconds() -> None:
    assert board.TIMEOUT_SECONDS == 30.0
    assert board.CACHE_SECONDS == 5.0
    assert board.Board(None).timeout == 30.0


def test_without_the_token_is_401(tmp_path: Path) -> None:
    client = _client(board.Board(_script(tmp_path, PRINT_ARGS)))
    assert client.get("/board").status_code == 401
    bad = client.get("/board", headers={"Authorization": "Bearer wrong-token-xxxxxxxx"})
    assert bad.status_code == 401
    assert not (tmp_path / "count").exists()  # the script never ran


def test_the_setting_from_the_environment(tmp_path: Path) -> None:
    def settings(**env: str) -> Settings:
        return Settings.from_env(
            {
                "FACTORY_DATA_DIR": str(tmp_path / "data"),
                "FACTORY_ENV_FILE": str(tmp_path / "none.env"),
                **env,
            }
        )

    assert settings().board_script is None
    assert settings(FACTORY_BOARD_SCRIPT="  ").board_script is None
    script = _script(tmp_path, PRINT_ARGS)
    s = settings(FACTORY_BOARD_SCRIPT=str(script))
    assert s.board_script == script

    class Engine:
        settings = s

    app = api.create_app(Engine(), FakeEvents(), TOKEN, GRAPH)  # type: ignore[arg-type]
    resp = TestClient(app).get("/board", headers=AUTH)
    assert resp.status_code == 200
    assert json.loads(resp.text)["board"]["argv"] == ["--json"]
