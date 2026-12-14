"""Review F1 (M16 task 4): the screenshot route opens the artifacts root as a directory
descriptor and the run folder and the screenshot relative to it with `O_NOFOLLOW`. A run
folder that is a symlink to a sibling run, a hard-linked screenshot, or a run folder
swapped for a symlink after the check each give 404, never the other run's bytes."""

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app_factory import api
from fakes_api import AUTH, GRAPH, TOKEN, FakeEngine, FakeEvents

RUN = "r-20261207-abc123"
SIBLING = "r-20261207-def456"
PNG = b"\x89PNG\r\n\x1a\n" + b"other-run-bytes" * 8
OWN = b"\x89PNG\r\n\x1a\nown"


def _client(artifacts: Path) -> TestClient:
    app = api.create_app(
        FakeEngine(), FakeEvents(), TOKEN, GRAPH, poll_seconds=0.01, artifacts_dir=artifacts
    )
    return TestClient(app, raise_server_exceptions=False)


def _no_image(resp: object) -> None:
    assert resp.status_code == 404  # type: ignore[attr-defined]
    assert PNG not in resp.content  # type: ignore[attr-defined]


def _sibling(artifacts: Path) -> None:
    (artifacts / SIBLING).mkdir(parents=True)
    (artifacts / SIBLING / "screenshot-r0.png").write_bytes(PNG)


def test_a_run_folder_linked_to_a_sibling_run_is_404(tmp_path: Path) -> None:
    artifacts = tmp_path / "artifacts"
    _sibling(artifacts)
    (artifacts / RUN).symlink_to(artifacts / SIBLING)
    _no_image(_client(artifacts).get(f"/runs/{RUN}/screenshot?round=0", headers=AUTH))
    # the sibling itself is still served
    resp = _client(artifacts).get(f"/runs/{SIBLING}/screenshot?round=0", headers=AUTH)
    assert resp.status_code == 200 and resp.content == PNG


def test_a_relative_link_to_a_sibling_run_is_404(tmp_path: Path) -> None:
    artifacts = tmp_path / "artifacts"
    _sibling(artifacts)
    os.symlink(SIBLING, artifacts / RUN)
    _no_image(_client(artifacts).get(f"/runs/{RUN}/screenshot?round=0", headers=AUTH))


def test_a_hard_linked_screenshot_is_404(tmp_path: Path) -> None:
    artifacts = tmp_path / "artifacts"
    (artifacts / RUN).mkdir(parents=True)
    other = tmp_path / "other.png"
    other.write_bytes(PNG)
    os.link(other, artifacts / RUN / "screenshot-r0.png")
    _no_image(_client(artifacts).get(f"/runs/{RUN}/screenshot?round=0", headers=AUTH))


def test_an_artifacts_root_reached_through_a_link_still_serves(tmp_path: Path) -> None:
    """The root itself may be a link (a data folder on another disk); only the run folder
    and the screenshot must not be."""
    real = tmp_path / "real"
    (real / RUN).mkdir(parents=True)
    (real / RUN / "screenshot-r0.png").write_bytes(OWN)
    (tmp_path / "artifacts").symlink_to(real)
    resp = _client(tmp_path / "artifacts").get(f"/runs/{RUN}/screenshot?round=0", headers=AUTH)
    assert resp.status_code == 200 and resp.content == OWN


def test_the_run_folder_swapped_for_a_link_after_the_check_is_404(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Swap the real run folder for a link to a sibling at the moment the route opens the
    screenshot: an open by path name follows it; an open relative to the held run folder
    descriptor does not."""
    artifacts = tmp_path / "artifacts"
    (artifacts / RUN).mkdir(parents=True)
    (artifacts / RUN / "screenshot-r0.png").write_bytes(OWN)
    _sibling(artifacts)
    real_open = os.open
    swapped: list[bool] = []

    def swapping_open(path: object, flags: int, *args: object, **kwargs: object) -> int:
        if str(path).endswith("screenshot-r0.png") and not swapped:
            swapped.append(True)
            (artifacts / RUN).rename(tmp_path / "moved")
            (artifacts / RUN).symlink_to(artifacts / SIBLING)
        return real_open(path, flags, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(os, "open", swapping_open)
    resp = _client(artifacts).get(f"/runs/{RUN}/screenshot?round=0", headers=AUTH)
    assert swapped
    assert PNG not in resp.content
