"""Review F4 (M16 task 4): a demo rulebook seeded before M16 (ten demo rules, their `seed`
rows) gets `demo-011` to `demo-013` when it is next opened, once: each only where neither a
local file nor a status history exists for that id. Local edits and deliberate removals
stay."""

from pathlib import Path

from app_factory import rulebook
from app_factory.record import Record, open_record
from app_factory.rulebook import Rulebook

PHONE = ("demo-011", "demo-012", "demo-013")


def _old_install(folder: Path, record: Record) -> None:
    """A rulebook seeded before M16: the first ten demo files and their `seed` rows."""
    folder.mkdir(parents=True)
    for name, text in rulebook.demo_files().items():
        rid = Path(name).stem
        if rid in PHONE:
            continue
        (folder / name).write_text(text, encoding="utf-8")
        record.add_rule_status(rid, "approved", "seed", "engine", "demo rulebook")


def _ids(folder: Path, record: Record) -> set[str]:
    rules, problems = Rulebook(folder, record).load()
    assert problems == []
    return {r.id for r in rules}


def test_an_old_demo_rulebook_gets_the_phone_rules(tmp_path: Path) -> None:
    rec = open_record(tmp_path / "f.sqlite")
    try:
        folder = tmp_path / "rules"
        _old_install(folder, rec)
        assert rec.rules_seeded()
        Rulebook.open(folder, rec)
        rules = {r.id: r for r in Rulebook(folder, rec).load()[0]}
        for rid in PHONE:
            assert rules[rid].status == "approved"
            assert (folder / f"{rid}.md").read_text(encoding="utf-8") == (
                rulebook.demo_files()[f"{rid}.md"]
            )
            assert [h["decision"] for h in rec.rule_history(rid)] == ["seed"]
        assert len(rules) == 13
    finally:
        rec.close()


def test_the_migration_runs_once(tmp_path: Path) -> None:
    rec = open_record(tmp_path / "f.sqlite")
    try:
        folder = tmp_path / "rules"
        _old_install(folder, rec)
        assert rulebook.seed_demo(folder, rec) == 3
        assert rulebook.seed_demo(folder, rec) == 0
        assert [h["decision"] for h in rec.rule_history("demo-011")] == ["seed"]
    finally:
        rec.close()


def test_a_deliberate_removal_after_the_migration_stays(tmp_path: Path) -> None:
    rec = open_record(tmp_path / "f.sqlite")
    try:
        folder = tmp_path / "rules"
        _old_install(folder, rec)
        Rulebook.open(folder, rec)
        (folder / "demo-012.md").unlink()
        Rulebook.open(folder, rec)
        assert not (folder / "demo-012.md").exists()
        assert "demo-012" not in _ids(folder, rec)
    finally:
        rec.close()


def test_an_id_with_history_but_no_file_is_not_added(tmp_path: Path) -> None:
    rec = open_record(tmp_path / "f.sqlite")
    try:
        folder = tmp_path / "rules"
        _old_install(folder, rec)
        rec.add_rule_status("demo-013", "retired", "retire", "jan", "not for me")
        Rulebook.open(folder, rec)
        assert not (folder / "demo-013.md").exists()
        assert (folder / "demo-011.md").exists() and (folder / "demo-012.md").exists()
    finally:
        rec.close()


def test_a_local_file_is_never_overwritten(tmp_path: Path) -> None:
    rec = open_record(tmp_path / "f.sqlite")
    try:
        folder = tmp_path / "rules"
        _old_install(folder, rec)
        mine = rulebook.demo_files()["demo-011.md"].replace(
            "Nothing overflows the screen", "Nothing at all overflows the screen"
        )
        (folder / "demo-011.md").write_text(mine, encoding="utf-8")
        # the same id under another file name counts as a local file too
        other = rulebook.demo_files()["demo-013.md"]
        (folder / "my-phone-rule.md").write_text(other, encoding="utf-8")
        Rulebook.open(folder, rec)
        assert (folder / "demo-011.md").read_text(encoding="utf-8") == mine
        assert not (folder / "demo-013.md").exists()
        assert (folder / "demo-012.md").exists()
        assert rec.rule_history("demo-011") == []
        assert rec.rule_history("demo-013") == []
    finally:
        rec.close()


def test_a_fresh_rulebook_is_still_seeded_whole(tmp_path: Path) -> None:
    rec = open_record(tmp_path / "f.sqlite")
    try:
        assert rulebook.seed_demo(tmp_path / "rules", rec) == 13
        assert rulebook.seed_demo(tmp_path / "rules", rec) == 0
    finally:
        rec.close()
