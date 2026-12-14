"""Review F6 (M16 task 4): a run folder whose entry is a symlink loop gives 404, never a
500 (Python 3.12's `Path.resolve()` raises `RuntimeError` on a loop)."""

import os
from pathlib import Path

from fastapi.testclient import TestClient

from app_factory import api
from fakes_api import AUTH, GRAPH, TOKEN, FakeEngine, FakeEvents

RUN = "r-20261207-abc123"


def _status(artifacts: Path) -> int:
    app = api.create_app(
        FakeEngine(), FakeEvents(), TOKEN, GRAPH, poll_seconds=0.01, artifacts_dir=artifacts
    )
    client = TestClient(app, raise_server_exceptions=False)
    return client.get(f"/runs/{RUN}/screenshot?round=0", headers=AUTH).status_code


def test_a_run_folder_that_links_to_itself_is_404(tmp_path: Path) -> None:
    artifacts = tmp_path / "artifacts"
    artifacts.mkdir()
    os.symlink(RUN, artifacts / RUN)
    assert _status(artifacts) == 404


def test_two_run_folders_linked_to_each_other_is_404(tmp_path: Path) -> None:
    artifacts = tmp_path / "artifacts"
    artifacts.mkdir()
    os.symlink("r-20261207-def456", artifacts / RUN)
    os.symlink(RUN, artifacts / "r-20261207-def456")
    assert _status(artifacts) == 404


def test_a_screenshot_that_links_to_itself_is_404(tmp_path: Path) -> None:
    artifacts = tmp_path / "artifacts"
    (artifacts / RUN).mkdir(parents=True)
    os.symlink("screenshot-r0.png", artifacts / RUN / "screenshot-r0.png")
    assert _status(artifacts) == 404


def test_an_artifacts_root_that_links_to_itself_is_404(tmp_path: Path) -> None:
    os.symlink("artifacts", tmp_path / "artifacts")
    assert _status(tmp_path / "artifacts") == 404
