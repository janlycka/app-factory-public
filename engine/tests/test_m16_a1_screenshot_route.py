"""M16 A1 (ADR-019 section 12): `GET /runs/{run_id}/screenshot?round=n` needs the token
(and is served only on 127.0.0.1, as every route); it serves
`<artifacts>/<run_id>/screenshot-r<n>.png` as `image/png`; a bad run id, a round outside 0
to 9, a missing file, a symlink in its place or a folder in its place each give 404 and no
image bytes."""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app_factory import api, errors, graph
from app_factory.config import Settings
from app_factory.runner import Engine
from fakes_api import AUTH, GRAPH, TOKEN, FakeEngine, FakeEvents

RUN = "r-20261207-abc123"
PNG = b"\x89PNG\r\n\x1a\n" + b"screenshot-bytes" * 8


def _client(artifacts: Path) -> TestClient:
    app = api.create_app(
        FakeEngine(), FakeEvents(), TOKEN, GRAPH, poll_seconds=0.01, artifacts_dir=artifacts
    )
    return TestClient(app)


def _shot(artifacts: Path, run_id: str = RUN, rnd: int = 0, data: bytes = PNG) -> Path:
    folder = artifacts / run_id
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"screenshot-r{rnd}.png"
    path.write_bytes(data)
    return path


def _no_image(resp: object) -> None:
    assert resp.status_code == 404  # type: ignore[attr-defined]
    assert PNG not in resp.content  # type: ignore[attr-defined]
    assert resp.headers.get("content-type") != "image/png"  # type: ignore[attr-defined]


def test_serves_the_rounds_screenshot_as_png(tmp_path: Path) -> None:
    artifacts = tmp_path / "artifacts"
    _shot(artifacts, rnd=0)
    _shot(artifacts, rnd=2, data=PNG + b"two")
    client = _client(artifacts)
    resp = client.get(f"/runs/{RUN}/screenshot", params={"round": 0}, headers=AUTH)
    assert resp.status_code == 200
    assert resp.headers["content-type"] == "image/png"
    assert resp.content == PNG
    resp = client.get(f"/runs/{RUN}/screenshot?round=2", headers=AUTH)
    assert resp.status_code == 200 and resp.content == PNG + b"two"


def test_needs_the_token(tmp_path: Path) -> None:
    artifacts = tmp_path / "artifacts"
    _shot(artifacts)
    client = _client(artifacts)
    resp = client.get(f"/runs/{RUN}/screenshot?round=0")
    assert resp.status_code == 401 and PNG not in resp.content
    resp = client.get(f"/runs/{RUN}/screenshot?round=0", headers={"Authorization": "Bearer wrong"})
    assert resp.status_code == 401 and PNG not in resp.content


def test_the_app_with_the_route_is_served_only_on_loopback(tmp_path: Path) -> None:
    app = _client(tmp_path / "artifacts").app
    with pytest.raises(errors.HostNotAllowedError):
        api.serve(app, "0.0.0.0", 0)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "run_id",
    [
        "r-1",
        "R-20261207-ABC123",
        "r-20261207-abc1234",
        "..",
        "r-20261207-abc123..",
        "%2e%2e",
        "r-20261207-abc12%00",
    ],
)
def test_a_bad_run_id_is_404(tmp_path: Path, run_id: str) -> None:
    artifacts = tmp_path / "artifacts"
    _shot(artifacts)
    # a file where a traversal would land, to prove it is never read
    (tmp_path / "screenshot-r0.png").write_bytes(PNG)
    _no_image(_client(artifacts).get(f"/runs/{run_id}/screenshot?round=0", headers=AUTH))


@pytest.mark.parametrize("rnd", ["-1", "10", "01", "a", "1.0", "", "0x1", " 1"])
def test_a_round_outside_0_to_9_is_404(tmp_path: Path, rnd: str) -> None:
    artifacts = tmp_path / "artifacts"
    for n in range(10):
        _shot(artifacts, rnd=n)
    _shot(artifacts, rnd=10)
    (artifacts / RUN / "screenshot-r01.png").write_bytes(PNG)
    _no_image(
        _client(artifacts).get(f"/runs/{RUN}/screenshot", params={"round": rnd}, headers=AUTH)
    )


def test_no_round_is_404(tmp_path: Path) -> None:
    artifacts = tmp_path / "artifacts"
    _shot(artifacts)
    _no_image(_client(artifacts).get(f"/runs/{RUN}/screenshot", headers=AUTH))


def test_a_missing_file_or_run_is_404(tmp_path: Path) -> None:
    artifacts = tmp_path / "artifacts"
    _shot(artifacts, rnd=0)
    client = _client(artifacts)
    _no_image(client.get(f"/runs/{RUN}/screenshot?round=1", headers=AUTH))
    _no_image(client.get("/runs/r-20261207-000000/screenshot?round=0", headers=AUTH))


def test_a_symlink_in_its_place_is_404(tmp_path: Path) -> None:
    artifacts = tmp_path / "artifacts"
    outside = tmp_path / "secret.png"
    outside.write_bytes(PNG)
    (artifacts / RUN).mkdir(parents=True)
    (artifacts / RUN / "screenshot-r0.png").symlink_to(outside)
    _no_image(_client(artifacts).get(f"/runs/{RUN}/screenshot?round=0", headers=AUTH))


def test_a_linked_run_folder_is_404(tmp_path: Path) -> None:
    artifacts = tmp_path / "artifacts"
    artifacts.mkdir()
    elsewhere = tmp_path / "elsewhere"
    _shot(elsewhere, run_id="x")
    (artifacts / RUN).symlink_to(elsewhere / "x")
    _no_image(_client(artifacts).get(f"/runs/{RUN}/screenshot?round=0", headers=AUTH))


def test_a_folder_in_its_place_is_404(tmp_path: Path) -> None:
    artifacts = tmp_path / "artifacts"
    (artifacts / RUN / "screenshot-r0.png").mkdir(parents=True)
    _no_image(_client(artifacts).get(f"/runs/{RUN}/screenshot?round=0", headers=AUTH))


def test_a_file_over_10_mb_is_404(tmp_path: Path) -> None:
    artifacts = tmp_path / "artifacts"
    _shot(artifacts, data=PNG + b"\0" * (10 * 1024 * 1024))
    _no_image(_client(artifacts).get(f"/runs/{RUN}/screenshot?round=0", headers=AUTH))


def test_without_an_artifacts_folder_every_screenshot_is_404() -> None:
    app = api.create_app(FakeEngine(), FakeEvents(), TOKEN, GRAPH, poll_seconds=0.01)
    _no_image(TestClient(app).get(f"/runs/{RUN}/screenshot?round=0", headers=AUTH))


def test_the_engine_s_own_artifacts_folder_by_default(tmp_settings: Settings) -> None:
    engine = Engine(tmp_settings)
    try:
        _shot(tmp_settings.artifacts_dir, rnd=3)
        app = api.create_app(engine, engine.record, TOKEN, graph.graph_description())
        resp = TestClient(app).get(f"/runs/{RUN}/screenshot?round=3", headers=AUTH)
        assert resp.status_code == 200 and resp.content == PNG
    finally:
        engine.close()
