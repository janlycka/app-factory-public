"""F7 (M5 review): `idea-1` and `idea-001` are the same idea; ids are stored as
`idea-{n:03d}`, from `ideas.db` and from a person's Start alike."""

import dataclasses
from collections.abc import Iterator
from pathlib import Path

import pytest

from app_factory import ideas
from app_factory.config import IdeasSettings, Settings
from app_factory.runner import Engine
from ideas_fixtures import row, spec, write_folder


def test_row_ids_are_normalised() -> None:
    for raw in ("idea-1", "idea-001", "idea-0001"):
        assert ideas.IdeaRow.from_mapping({"id": raw}).id == "idea-001"
    assert ideas.IdeaRow.from_mapping({"id": "idea-1234"}).id == "idea-1234"
    assert ideas.IdeaRow.from_mapping({"id": "wish-1"}).id == "wish-1"
    assert ideas.normalise_id("idea-2") == "idea-002"


@pytest.fixture
def engine(tmp_settings: Settings, tmp_path: Path) -> Iterator[Engine]:
    folder = tmp_path / "ideas"
    write_folder(folder, [row(1)])
    eng = Engine(dataclasses.replace(tmp_settings, ideas=IdeasSettings(folder=folder)))
    yield eng
    eng.close()


def test_short_and_padded_ids_are_one_idea(engine: Engine) -> None:
    source = engine.ideas.source
    assert isinstance(source, ideas.LocalIdeasSource)
    folder = source.folder
    engine.ideas.poll()
    specs = {"throwaway/tea.md": spec("Tea")}
    write_folder(folder, [row(1), row("idea-2", "tea")], specs)
    engine.ideas.poll()
    write_folder(folder, [row(1), row("idea-002", "tea")], specs)
    engine.ideas.poll()
    (item,) = engine.ideas.status()["ideas"]
    assert item["idea_id"] == "idea-002"
    run_id = engine.ideas.start("idea-2", background=False)
    assert engine.view(run_id).summary.source["idea_id"] == "idea-002"  # type: ignore[index]
