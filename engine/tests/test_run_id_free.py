"""A new run id is one the record does not hold yet (a collision in evaluation B's
baseline, 5 December night: six hex digits, about 470 runs in one record)."""

import itertools

import pytest

from app_factory import runner
from app_factory.caps import Caps
from app_factory.record import open_record


def test_a_taken_id_is_skipped(tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:  # type: ignore[no-untyped-def]
    record = open_record(tmp_path / "record.db")
    try:
        ids = itertools.chain(["r-20261205-aaaaaa", "r-20261205-aaaaaa"], ["r-20261205-bbbbbb"])
        monkeypatch.setattr(runner, "new_run_id", lambda: next(ids))
        first = runner.free_run_id(record)
        record.create_run(first, "x", Caps())
        assert runner.free_run_id(record) == "r-20261205-bbbbbb"
    finally:
        record.close()
