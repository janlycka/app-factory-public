"""P7 (ADR-007 sections 2, 5): settings and schema 5. Both sources set is a `SettingsError`
naming both; poll seconds below 15 are refused; `GITHUB_TOKEN` is read from the env file
only (never the process) and stripped from child processes; schema 5 migration keeps old
runs (`source` null)."""

import sqlite3
from pathlib import Path

import pytest

from app_factory import config, ideas
from app_factory.caps import Caps
from app_factory.config import IdeasSettings, Settings
from app_factory.errors import SettingsError
from app_factory.record import SCHEMA_VERSION, open_record


def _settings(tmp_path: Path, **env: str) -> Settings:
    return Settings.from_env({"FACTORY_DATA_DIR": str(tmp_path / "data"), **env})


def test_defaults_are_off(tmp_path: Path) -> None:
    s = _settings(tmp_path).ideas
    assert s == IdeasSettings()
    assert s.enabled is False
    assert s.poll_seconds == 60
    assert s.autostart is False
    assert s.daily_runs == 5
    assert s.folders == ("personal", "portfolio", "throwaway")


def test_every_variable_is_read(tmp_path: Path) -> None:
    s = _settings(
        tmp_path,
        FACTORY_IDEAS_REPO="someone/ideas-fixture",
        FACTORY_IDEAS_SINCE="idea-042",
        FACTORY_IDEAS_FOLDERS="throwaway, portfolio",
        FACTORY_IDEAS_POLL_SECONDS="15",
        FACTORY_IDEAS_AUTOSTART="1",
        FACTORY_IDEAS_DAILY_RUNS="2",
    ).ideas
    assert s.repo == "someone/ideas-fixture"
    assert s.since == 42
    assert s.folders == ("throwaway", "portfolio")
    assert s.poll_seconds == 15
    assert s.autostart is True
    assert s.daily_runs == 2
    assert s.enabled is True


def test_variables_come_from_the_env_file(tmp_path: Path) -> None:
    env_file = tmp_path / "x.env"
    env_file.write_text(f"FACTORY_IDEAS_DIR={tmp_path / 'clone'}\nFACTORY_IDEAS_AUTOSTART=1\n")
    s = _settings(tmp_path, FACTORY_ENV_FILE=str(env_file)).ideas
    assert s.folder == tmp_path / "clone"
    assert s.autostart is True


def test_both_sources_is_an_error_naming_both(tmp_path: Path) -> None:
    with pytest.raises(SettingsError) as info:
        _settings(tmp_path, FACTORY_IDEAS_REPO="a/b", FACTORY_IDEAS_DIR=str(tmp_path))
    assert set(info.value.fields) == {"FACTORY_IDEAS_REPO", "FACTORY_IDEAS_DIR"}


@pytest.mark.parametrize(
    "name,value",
    [
        ("FACTORY_IDEAS_POLL_SECONDS", "14"),
        ("FACTORY_IDEAS_POLL_SECONDS", "0"),
        ("FACTORY_IDEAS_POLL_SECONDS", "soon"),
        ("FACTORY_IDEAS_SINCE", "wish-003"),
        ("FACTORY_IDEAS_FOLDERS", "throwaway,secrets"),
        ("FACTORY_IDEAS_FOLDERS", ""),
        ("FACTORY_IDEAS_REPO", "not a repo"),
        ("FACTORY_IDEAS_AUTOSTART", "maybe"),
        ("FACTORY_IDEAS_DAILY_RUNS", "-1"),
    ],
)
def test_bad_values_are_refused_naming_the_variable(tmp_path: Path, name: str, value: str) -> None:
    env = {name: value}
    if name != "FACTORY_IDEAS_REPO":
        env["FACTORY_IDEAS_DIR"] = str(tmp_path)
    if value == "" and name == "FACTORY_IDEAS_FOLDERS":
        env[name] = " , "
    with pytest.raises(SettingsError) as info:
        _settings(tmp_path, **env)
    assert info.value.fields == [name]
    assert value.strip(" ,") == "" or value not in str(info.value)


def test_github_token_only_from_the_env_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-007 section 2: a broad token in the shell is never used."""
    env_file = tmp_path / "x.env"
    env_file.write_text("GITHUB_TOKEN=from-the-file\n")
    monkeypatch.setenv("GITHUB_TOKEN", "from-the-process")
    assert config.github_token(env_file) == "from-the-file"
    assert config.github_token(tmp_path / "none.env") is None


def test_github_token_is_stripped_from_children() -> None:
    env = config.child_env({"GITHUB_TOKEN": "x", "GH_TOKEN": "y", "PATH": "/bin"})
    assert env == {"PATH": "/bin"}


def test_the_source_built_from_settings(tmp_path: Path) -> None:
    env_file = tmp_path / "x.env"
    env_file.write_text("GITHUB_TOKEN=tok\n")
    s = Settings.for_data_dir(tmp_path / "d", env_file=env_file)
    assert ideas.source_from_settings(s) is None
    import dataclasses

    gh = ideas.source_from_settings(dataclasses.replace(s, ideas=IdeasSettings(repo="a/b")))
    assert isinstance(gh, ideas.GitHubIdeasSource)
    assert gh.key == "github:a/b"
    local = ideas.source_from_settings(dataclasses.replace(s, ideas=IdeasSettings(folder=tmp_path)))
    assert isinstance(local, ideas.LocalIdeasSource)


def _make_v4(path: Path) -> None:
    rec = open_record(path)
    try:
        rec.create_run("r1", "an idea", Caps())
        rec.append_event("r1", "run_started", None, {"source": "typed"})
    finally:
        rec.close()
    with sqlite3.connect(path) as conn:
        conn.execute("DROP TABLE ideas_in")
        conn.execute("DROP TABLE idea_sources")
        conn.execute("ALTER TABLE runs DROP COLUMN source")
        conn.execute("UPDATE schema_version SET version = 4")


def test_schema_5_migration_keeps_old_runs(tmp_path: Path) -> None:
    assert SCHEMA_VERSION >= 5  # 6 since M6a (ADR-009 section 7)
    path = tmp_path / "old.sqlite"
    _make_v4(path)
    rec = open_record(path)
    try:
        assert rec.schema_version() == SCHEMA_VERSION
        (summary,) = rec.runs()
        assert summary.run_id == "r1"
        assert summary.source == {"kind": "typed"}
        with sqlite3.connect(path) as conn:
            (raw,) = conn.execute("SELECT source FROM runs WHERE id = 'r1'").fetchone()
            tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master")}
        assert raw is None
        assert {"ideas_in", "idea_sources"} <= tables
        assert rec.migrate() == SCHEMA_VERSION
    finally:
        rec.close()


def test_env_example_documents_the_ideas_block() -> None:
    text = (config.REPO_ROOT / ".env.example").read_text(encoding="utf-8")
    for name in (
        "FACTORY_IDEAS_REPO",
        "FACTORY_IDEAS_DIR",
        "FACTORY_IDEAS_SINCE",
        "FACTORY_IDEAS_FOLDERS",
        "FACTORY_IDEAS_POLL_SECONDS",
        "FACTORY_IDEAS_AUTOSTART",
        "FACTORY_IDEAS_DAILY_RUNS",
    ):
        assert f"# {name}=" in text, name
    assert "# GITHUB_TOKEN=\n" in text
    assert "Contents: read-only" in text
    # commented out: the example leaves intake from the phone off
    assert config.ideas_settings_from(config.read_env_file(config.REPO_ROOT / ".env.example")) == (
        IdeasSettings()
    )
