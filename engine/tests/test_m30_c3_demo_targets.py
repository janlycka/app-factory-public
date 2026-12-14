"""M30 C3 (ADR-030 section 3): demo-011, demo-012 and demo-013 ship with
`targets: [flutter-android]`. A rulebook seeded before M30 gets the line added once, when
the engine opens it, but only to a copy that is exactly the shipped file without that
line; an edited copy is left as it is."""

from pathlib import Path

from app_factory import rulebook
from app_factory.record import open_record
from app_factory.rulebook import Rulebook

PHONE = ("demo-011", "demo-012", "demo-013")
LINE = "targets: [flutter-android]\n"


def _shipped(rid: str) -> str:
    return rulebook.demo_files()[f"{rid}.md"]


def _old(rid: str) -> str:
    """The shipped file as it was before M30: without the `targets` line."""
    return _shipped(rid).replace(LINE, "")


def test_the_phone_demo_rules_ship_limited_to_phones(tmp_path: Path) -> None:
    folder = tmp_path / "rules"
    rulebook.seed_demo(folder, None)
    rules, problems = Rulebook(folder).load()
    assert problems == []
    by_id = {r.id: r for r in rules}
    for rid in PHONE:
        assert LINE in _shipped(rid)
        assert by_id[rid].targets == ["flutter-android"]
    others = [r for r in rules if r.id not in PHONE]
    assert len(others) == 10 and all(r.targets is None for r in others)


def test_an_old_seeded_rulebook_gets_the_line_once_only_where_unchanged(tmp_path: Path) -> None:
    rec = open_record(tmp_path / "f.sqlite")
    try:
        folder = tmp_path / "rules"
        Rulebook.open(folder, rec)  # seeded
        # as it was before M30: demo-011 and demo-012 unchanged, demo-013 edited by hand
        for rid in ("demo-011", "demo-012"):
            (folder / f"{rid}.md").write_text(_old(rid), encoding="utf-8")
        edited = _old("demo-013").replace("48 by 48 dp", "44 by 44 dp")
        (folder / "demo-013.md").write_text(edited, encoding="utf-8")
        before = {p.name: p.read_text(encoding="utf-8") for p in folder.glob("*.md")}

        Rulebook.open(folder, rec)
        for rid in ("demo-011", "demo-012"):
            assert (folder / f"{rid}.md").read_text(encoding="utf-8") == _shipped(rid)
        assert (folder / "demo-013.md").read_text(encoding="utf-8") == edited
        for name, text in before.items():
            if name not in ("demo-011.md", "demo-012.md"):
                assert (folder / name).read_text(encoding="utf-8") == text
        assert not list(folder.glob(".*.tmp"))
        history = [h["decision"] for h in rec.rule_history("demo-011")]

        after_first = {p.name: p.read_text(encoding="utf-8") for p in folder.glob("*.md")}
        Rulebook.open(folder, rec)  # idempotent
        assert {p.name: p.read_text(encoding="utf-8") for p in folder.glob("*.md")} == after_first
        assert [h["decision"] for h in rec.rule_history("demo-011")] == history == ["seed"]
    finally:
        rec.close()


def test_a_symlinked_copy_is_not_written_through(tmp_path: Path) -> None:
    folder = tmp_path / "rules"
    rulebook.seed_demo(folder, None)
    outside = tmp_path / "outside.md"
    outside.write_text(_old("demo-011"), encoding="utf-8")
    (folder / "demo-011.md").unlink()
    (folder / "demo-011.md").symlink_to(outside)
    rulebook.seed_demo(folder, None)
    assert outside.read_text(encoding="utf-8") == _old("demo-011")
    assert (folder / "demo-011.md").is_symlink()
