"""B2 (ADR-011 sections 2.1 and 2.5): every case of evaluation B's seeded set opens in the
real offline browser check (`WebChecker`, the same subprocess the review's screenshot comes
from) with the fixed checks passing, so the `<checks>` block never hints at an answer. No
model. Each page also fits the 1280x800 review image, so every element a demo-006 case is
about lies inside the first 800 px.

The cases run four at a time (each check is its own subprocess and Chromium); the whole set
took about 60 s on this machine (with another evaluation running beside it).
"""

import shutil
import struct
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from app_factory import eval_b_cases
from app_factory.check_names import CHECK_NAMES
from app_factory.checks_web import WebChecker
from app_factory.config import Settings
from app_factory.plugs import CheckRequest

pytestmark = pytest.mark.browser

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "evals" / "b" / "cases.json"
WORKERS = 4
VIEWPORT_HEIGHT = 800


def _png_height(path: Path) -> int:
    data = path.read_bytes()[:24]
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">I", data[20:24])[0]


def _check(settings: Settings, case: eval_b_cases.Case) -> tuple[str, dict[str, Any]]:
    # Each case on a copy, as the harness does (ADR-011 section 4: workspaces).
    workspace = settings.data_dir / "workspaces" / case.id
    shutil.copytree(case.folder, workspace)
    artifacts = settings.artifacts_dir / case.id
    artifacts.mkdir(parents=True)
    request = CheckRequest(
        run_id=case.id,
        workspace=workspace,
        round=0,
        artifacts=artifacts,
        data_dir=settings.data_dir,
    )
    return case.id, WebChecker().check(request)


def test_every_case_opens_with_the_fixed_checks_passing(tmp_settings: Settings) -> None:
    cases, _, _ = eval_b_cases.load(CASES)
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        results = dict(pool.map(lambda c: _check(tmp_settings, c), cases))
    failed = {
        cid: [i for i in result["items"] if not i["passed"]]
        for cid, result in results.items()
        if not result["passed"]
    }
    assert not failed
    for case in cases:
        result = results[case.id]
        assert [i["name"] for i in result["items"]] == list(CHECK_NAMES), case.id
        assert result["review_image"] == f"artifacts/{case.id}/review-r0.jpg", case.id
        assert result["screenshot"] == f"artifacts/{case.id}/screenshot-r0.png", case.id
        shot = tmp_settings.data_dir / result["screenshot"]
        assert _png_height(shot) <= VIEWPORT_HEIGHT, case.id
