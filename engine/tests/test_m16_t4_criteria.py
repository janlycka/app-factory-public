"""T4: phone criteria (ADR-019 section 3). Keys `^[a-z][a-z0-9-]{0,39}$` pass; a CSS
selector is dropped with a reason naming the field, not the value; a `count` value must
end in `-`; `press` and `reload` are refused; a criterion with no steps whose
expectations are only `absent` or `count` 0 is dropped ("passes on an empty app"), while
one with a step, or with `visible`, `text` or `count` above 0, is kept; `validate_fixed`
refuses rather than drops; `describe` reads keys in plain words; the web language is
unchanged."""

from typing import Any

import pytest

from app_factory import criteria

PHONE = "flutter-android"


def _one(c: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    return criteria.validate([c], target=PHONE)


@pytest.mark.parametrize("key", ["a", "add-set", "set-row-0", "x" * 40, "item-check-12", "a1-b2"])
def test_widget_keys_pass(key: str) -> None:
    kept, dropped = _one({"says": "shows", "expect": [{"visible": key}]})
    assert dropped == [] and kept[0]["expect"] == [{"visible": key}]


@pytest.mark.parametrize(
    ("raw", "field"),
    [
        ({"says": "s", "expect": [{"visible": "#add"}]}, "expect.0.visible"),
        ({"says": "s", "expect": [{"visible": ".row"}]}, "expect.0.visible"),
        ({"says": "s", "expect": [{"text": "ul li", "contains": "x"}]}, "expect.0.text"),
        ({"says": "s", "steps": [{"click": "Add"}], "expect": [{"visible": "a"}]}, "steps.0.click"),
        (
            {"says": "s", "steps": [{"fill": "1st", "value": "v"}], "expect": [{"visible": "a"}]},
            "steps.0.fill",
        ),
        ({"says": "s", "expect": [{"visible": "x" * 41}]}, "expect.0.visible"),
        ({"says": "s", "expect": [{"visible": "a_b"}]}, "expect.0.visible"),
    ],
)
def test_a_css_selector_is_dropped_naming_the_field_not_the_value(
    raw: dict[str, Any], field: str
) -> None:
    kept, dropped = _one(raw)
    assert kept == []
    (d,) = dropped
    assert d["reason"].startswith(field)
    for value in ("#add", ".row", "ul li", "Add", "1st", "a_b", "x" * 41):
        assert value not in d["reason"]


def test_a_count_needs_a_key_prefix_ending_in_a_dash() -> None:
    kept, dropped = _one({"says": "s", "expect": [{"count": "set-row", "equals": 2}]})
    assert kept == [] and dropped[0]["reason"].startswith("expect.0.count")
    kept, dropped = _one({"says": "s", "expect": [{"count": "set-row-", "equals": 2}]})
    assert dropped == [] and kept[0]["expect"] == [{"count": "set-row-", "equals": 2}]


@pytest.mark.parametrize(
    ("step", "field"),
    [
        ({"press": "name", "key": "Enter"}, "steps.0.press"),
        ({"reload": True}, "steps.0.reload"),
    ],
)
def test_press_and_reload_are_refused(step: dict[str, Any], field: str) -> None:
    kept, dropped = _one({"says": "s", "steps": [step], "expect": [{"visible": "a"}]})
    assert kept == [] and dropped[0]["reason"].startswith(field)


@pytest.mark.parametrize(
    "expect",
    [
        [{"absent": "error"}],
        [{"count": "row-", "equals": 0}],
        [{"absent": "error"}, {"count": "row-", "equals": 0}],
    ],
)
def test_a_criterion_that_passes_on_an_empty_app_is_dropped(expect: list[Any]) -> None:
    kept, dropped = _one({"says": "Nothing is wrong", "steps": [], "expect": expect})
    assert kept == []
    assert dropped == [{"says": "Nothing is wrong", "reason": "criterion: passes on an empty app"}]


@pytest.mark.parametrize(
    "raw",
    [
        {"says": "s", "steps": [{"click": "add"}], "expect": [{"absent": "error"}]},
        {"says": "s", "expect": [{"absent": "error"}, {"visible": "add"}]},
        {"says": "s", "expect": [{"absent": "error"}, {"text": "total", "contains": "0"}]},
        {"says": "s", "expect": [{"count": "row-", "equals": 1}]},
    ],
)
def test_a_step_or_a_positive_expectation_keeps_it(raw: dict[str, Any]) -> None:
    kept, dropped = _one(raw)
    assert dropped == [] and len(kept) == 1 and kept[0]["id"] == "c01"


def test_ids_count_only_the_kept_ones() -> None:
    kept, dropped = criteria.validate(
        [
            {"says": "web", "expect": [{"visible": "#x"}]},
            {"says": "one", "expect": [{"visible": "a"}]},
            {"says": "empty", "expect": [{"absent": "a"}]},
            {"says": "two", "steps": [{"click": "b"}], "expect": [{"absent": "a"}]},
        ],
        target=PHONE,
    )
    assert [(c["id"], c["says"]) for c in kept] == [("c01", "one"), ("c02", "two")]
    assert [d["says"] for d in dropped] == ["web", "empty"]


@pytest.mark.parametrize(
    ("raw", "words"),
    [
        ({"says": "s", "expect": [{"visible": "#x"}]}, "expect.0.visible"),
        ({"says": "s", "expect": [{"absent": "x"}]}, "passes on an empty app"),
        ({"says": "s", "steps": [{"reload": True}], "expect": [{"visible": "x"}]}, "reload"),
    ],
)
def test_validate_fixed_refuses_rather_than_drops(raw: dict[str, Any], words: str) -> None:
    good = {"says": "ok", "expect": [{"visible": "a"}]}
    with pytest.raises(ValueError, match=words) as exc:
        criteria.validate_fixed([good, raw], target=PHONE)
    assert "criteria[1]" in str(exc.value)
    assert "#x" not in str(exc.value)
    assert criteria.validate_fixed([good], target=PHONE)[0]["id"] == "c01"


def test_describe_reads_keys_in_plain_words() -> None:
    c = {
        "id": "c02",
        "says": "Adding a set lists it",
        "steps": [{"fill": "exercise", "value": "Squat"}, {"click": "add-set"}],
        "expect": [
            {"visible": "set-row-0"},
            {"absent": "error"},
            {"text": "total", "contains": "Volume"},
            {"count": "set-row-", "equals": 1},
        ],
    }
    text = criteria.describe(c, target=PHONE)
    assert text.startswith("- c02: Adding a set lists it\n")
    assert 'enter "Squat" in exercise' in text
    assert "tap add-set" in text
    assert "set-row-0 is on screen" in text
    assert "error is not on screen" in text
    assert 'total shows "Volume"' in text
    assert "exactly 1 widgets with keys starting set-row-" in text
    # the web words stay as they were
    assert "click add-set" in criteria.describe(c)


def test_the_web_language_is_unchanged() -> None:
    web = [
        {"says": "css", "expect": [{"visible": "#add"}, {"count": "ul li", "equals": 0}]},
        {"says": "press", "steps": [{"press": "#n", "key": "Enter"}], "expect": [{"absent": "x"}]},
        {"says": "absent only", "expect": [{"absent": ".error"}]},
    ]
    assert criteria.validate(web) == criteria.validate(web, target="web-small")
    kept, dropped = criteria.validate(web)
    assert len(kept) == 3 and dropped == []
