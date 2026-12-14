"""M3 R2: the demo rulebook (ADR-003 section 3; section 13 item 9) ships as package data,
loads with no problem, is seeded only into a folder with no rule file, never overwrites,
and `check_layout` refuses a rulebook folder inside the workspaces folder."""

import dataclasses
import sqlite3
from importlib import resources
from pathlib import Path

import pytest

from app_factory import config, rulebook
from app_factory.config import Settings
from app_factory.errors import LayoutError
from app_factory.record import open_record
from app_factory.rulebook import Rulebook

IDS = [f"demo-{n:03d}" for n in range(1, 14)]


def test_the_demo_files_ship_as_package_data() -> None:
    folder = resources.files("app_factory") / "rulebook_demo"
    names = sorted(f.name for f in folder.iterdir() if f.name.endswith(".md"))
    assert names == [f"{i}.md" for i in IDS]


def _seeded(tmp_path: Path) -> list[rulebook.Rule]:
    folder = tmp_path / "rules"
    assert rulebook.seed_demo(folder, None) == 13
    rules, problems = Rulebook(folder).load()
    assert problems == []
    return rules


def test_demo_statuses_scopes_and_check(tmp_path: Path) -> None:
    rules = {r.id: r for r in _seeded(tmp_path)}
    assert sorted(rules) == IDS
    status = {i: rules[i].status for i in IDS}
    assert [status[i] for i in IDS[:8]] == ["approved"] * 8
    assert status["demo-009"] == "proposed"
    assert status["demo-010"] == "retired"
    assert [status[i] for i in IDS[10:]] == ["approved"] * 3  # the phone rules (M16)
    approved = [rules[i] for i in IDS[:8]]
    taste = {r.scope for r in approved if r.group == "taste"}
    house = {r.scope for r in approved if r.group == "house"}
    assert len(taste) >= 4
    assert house == {"stack", "known-bugs"}
    assert rules["demo-004"].check == "(?i)lorem ipsum"
    assert rules["demo-001"].checkable_from in ("diff", "both")
    kinds = {r.checkable_from for r in approved}
    assert {"screenshot", "neither"} <= kinds
    assert all(r.source.from_ == "demo" for r in rules.values())


def test_seed_copies_into_an_empty_folder_and_logs_each(tmp_path: Path) -> None:
    rec = open_record(tmp_path / "f.sqlite")
    try:
        folder = tmp_path / "rules"
        folder.mkdir()
        (folder / "notes.txt").write_text("not a rule file")
        assert rulebook.seed_demo(folder, rec) == 13
        assert sorted(p.stem for p in folder.glob("*.md")) == IDS
        hist = rec.rule_history("demo-009")
        assert [(h["decision"], h["status"], h["by"]) for h in hist] == [
            ("seed", "proposed", "engine")
        ]
        with sqlite3.connect(rec.path) as conn:
            assert conn.execute("SELECT COUNT(*) FROM rule_status").fetchone() == (13,)
        # a second seed does nothing
        assert rulebook.seed_demo(folder, rec) == 0
    finally:
        rec.close()


def test_seed_never_overwrites_and_a_deleted_rule_never_comes_back(tmp_path: Path) -> None:
    folder = tmp_path / "rules"
    rulebook.seed_demo(folder, None)
    changed = (folder / "demo-001.md").read_text().replace("status: approved", "status: retired")
    (folder / "demo-001.md").write_text(changed)
    (folder / "demo-002.md").unlink()
    assert rulebook.seed_demo(folder, None) == 0
    assert (folder / "demo-001.md").read_text() == changed
    assert not (folder / "demo-002.md").exists()


def test_rulebook_open_seeds_once(tmp_path: Path) -> None:
    rec = open_record(tmp_path / "f.sqlite")
    try:
        book = Rulebook.open(tmp_path / "rules", rec)
        assert len(book.load()[0]) == 13
        Rulebook.open(tmp_path / "rules", rec)
        assert len(rec.rule_history("demo-001")) == 1
    finally:
        rec.close()


def test_rulebook_dir_setting(tmp_path: Path) -> None:
    s = Settings.from_env({"FACTORY_DATA_DIR": str(tmp_path / "d")})
    assert s.rulebook_dir == tmp_path / "d" / "rulebook"
    s = Settings.from_env(
        {"FACTORY_DATA_DIR": str(tmp_path / "d"), "FACTORY_RULEBOOK_DIR": str(tmp_path / "r")}
    )
    assert s.rulebook_dir == tmp_path / "r"
    config.check_layout(s)


def test_check_layout_refuses_a_rulebook_inside_the_workspaces(
    tmp_settings: Settings, tmp_path: Path
) -> None:
    ws = tmp_settings.workspaces_dir
    for inside in (ws, ws / "r-1" / "rules"):
        bad = dataclasses.replace(tmp_settings, rulebook_dir=inside)
        with pytest.raises(LayoutError, match="rulebook_dir") as info:
            config.check_layout(bad)
        assert str(tmp_path) not in str(info.value)
    # a symlink that resolves inside the workspaces folder
    ws.mkdir(parents=True)
    (ws / "r-1").mkdir()
    link = tmp_path / "rules-link"
    link.symlink_to(ws / "r-1")
    with pytest.raises(LayoutError, match="rulebook_dir"):
        config.check_layout(dataclasses.replace(tmp_settings, rulebook_dir=link))
