"""M57 I1 and V4 (docs/milestones/M57.criteria.md). I1: the icon prompt asks for the app's
navy background (#14213D, the desktop's `AppTheme.navy`), not a colour the model picks.
V4: `/apps` gives the Apps table its columns: `created_at`, `last_run_at`, `target`."""

from app_factory import icons
from app_factory.caps import Caps
from app_factory.record import Record


def test_i1_the_icon_prompt_asks_for_a_navy_background() -> None:
    text = icons.prompt_for({"title": "Tea Timer", "text": "Rings three times."})
    rules = text[: text.index("<spec>")]
    assert "flat navy colour, #14213D" in rules
    assert "one flat colour" not in rules


def test_v4_apps_list_created_last_run_and_target(record: Record) -> None:
    app_id = record.create_run("r-20261205-000001", "a tea timer", Caps())
    (app,) = record.apps()
    assert app["app_id"] == app_id
    assert app["created_at"] and app["last_run_at"]
    assert app["target"] is None  # no run recorded a target yet
    record.set_plan_facts("r-20261205-000001", "web-small", [], [])
    (app,) = record.apps()
    assert app["target"] == "web-small"
