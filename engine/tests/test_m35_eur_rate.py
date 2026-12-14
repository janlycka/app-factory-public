"""M35 S1 (docs/milestones/M35.criteria.md): the Dashboard's cost in euro.

`FACTORY_EUR_PER_USD` (default 0.92) is an engine setting; `GET /metrics` gives it as
`eur_per_usd` so the desktop converts the known US-dollar cost. A rate that is not a
finite number above 0 is refused at start."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, replace
from pathlib import Path

import pytest

from app_factory import config, dashboard
from app_factory.config import Settings
from app_factory.record import Record, open_record
from app_factory.rulebook import Rulebook
from test_m23_metrics import NOW, Clock


@dataclass
class WithSettings:
    record: Record
    rulebook: Rulebook
    settings: Settings


@pytest.fixture
def env(tmp_path: Path) -> dict[str, str]:
    return {
        "FACTORY_DATA_DIR": str(tmp_path / "data"),
        "FACTORY_ENV_FILE": str(tmp_path / "settings"),
        "FACTORY_MODE": "scripted",
    }


def test_the_rate_defaults_to_0_92_and_is_read_from_the_environment(
    tmp_path: Path, env: dict[str, str]
) -> None:
    assert Settings.for_data_dir(tmp_path / "d").eur_per_usd == 0.92
    assert Settings.from_env(env).eur_per_usd == 0.92
    assert Settings.from_env({**env, "FACTORY_EUR_PER_USD": "0.95"}).eur_per_usd == 0.95
    assert Settings.from_env({**env, "FACTORY_EUR_PER_USD": ""}).eur_per_usd == 0.92
    example = config.read_env_file(config.REPO_ROOT / ".env.example")
    assert example["FACTORY_EUR_PER_USD"] == "0.92"


@pytest.mark.parametrize("bad", ["-1", "0", "nan", "inf", "euro"])
def test_a_rate_that_is_no_positive_number_is_refused(env: dict[str, str], bad: str) -> None:
    with pytest.raises(ValueError, match="FACTORY_EUR_PER_USD"):
        Settings.from_env({**env, "FACTORY_EUR_PER_USD": bad})


@pytest.fixture
def record(tmp_path: Path) -> Iterator[Record]:
    rec = open_record(tmp_path / "record.sqlite", clock=Clock())
    yield rec
    rec.close()


def test_metrics_give_the_engines_rate(tmp_path: Path, record: Record) -> None:
    settings = replace(Settings.for_data_dir(tmp_path / "d"), eur_per_usd=0.9)
    eng = WithSettings(record, Rulebook.open(tmp_path / "rulebook", record), settings)
    assert dashboard.metrics(eng, now=NOW)["eur_per_usd"] == 0.9


def test_metrics_without_settings_give_the_default_rate(tmp_path: Path, record: Record) -> None:
    @dataclass
    class Bare:
        record: Record
        rulebook: Rulebook

    eng = Bare(record, Rulebook.open(tmp_path / "rulebook", record))
    assert dashboard.metrics(eng, now=NOW)["eur_per_usd"] == config.EUR_PER_USD
