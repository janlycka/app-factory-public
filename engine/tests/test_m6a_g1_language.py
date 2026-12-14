"""G1 (ADR-009 section 1): `criteria.py` accepts the fixed language and refuses everything
else (JavaScript, `>>`, engine prefixes, XPath, over-long fields, too many steps); ids are
set by code, and a proposal cannot carry one."""

from typing import Any

import pytest

from app_factory import criteria
from app_factory.criteria import CriterionProposal


def ok(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "says": "Adding a task shows it in the list",
        "steps": [
            {"fill": "#new", "value": "milk"},
            {"press": "#new", "key": "Enter"},
            {"click": "button.add"},
            {"reload": True},
        ],
        "expect": [
            {"visible": "ul li"},
            {"absent": ".error"},
            {"text": "ul li:first-child", "contains": "milk"},
            {"count": "ul li", "equals": 1},
        ],
    }
    base.update(over)
    return base


def test_the_whole_language_is_accepted() -> None:
    accepted, dropped = criteria.validate([ok()])
    assert dropped == []
    assert accepted[0]["id"] == "c01"
    assert criteria.parse(accepted)[0].says == ok()["says"]


def test_expect_only_is_enough() -> None:
    accepted, _ = criteria.validate([{"says": "Has a title", "expect": [{"visible": "h1"}]}])
    assert accepted[0]["steps"] == []


@pytest.mark.parametrize(
    "selector",
    [
        "text=Add",
        "xpath=//button",
        "id=new",
        "css=#new",
        "data-testid=x",
        "  text = Add",
        "#list >> li",
        "a[href='javascript:alert(1)']",
        "JAVASCRIPT:x",
        "//button",
        "../li",
        "(//li)[1]",
        "li\nbutton",
        "",
        "   ",
        "a" * 201,
    ],
)
def test_bad_selectors_are_refused(selector: str) -> None:
    raw = ok(expect=[{"visible": selector}])
    accepted, dropped = criteria.validate([raw])
    assert accepted == []
    assert len(dropped) == 1
    assert selector.strip() == "" or selector not in dropped[0]["reason"]


@pytest.mark.parametrize(
    "selector", ["#new", "ul > li:nth-child(2)", "input[type=number]", "a[href='/x=1']"]
)
def test_plain_css_is_accepted(selector: str) -> None:
    accepted, dropped = criteria.validate([ok(expect=[{"visible": selector}])])
    assert dropped == [] and len(accepted) == 1


@pytest.mark.parametrize(
    "raw",
    [
        ok(says=""),
        ok(says="x" * 121),
        ok(steps=[{"click": "a"}] * 9),
        ok(expect=[]),
        ok(expect=[{"visible": "a"}] * 5),
        ok(steps=[{"fill": "#a", "value": "v" * 201}]),
        ok(steps=[{"press": "#a", "key": "F12"}]),
        ok(steps=[{"reload": False}]),
        ok(steps=[{"eval": "document.cookie"}]),
        ok(steps=[{"click": "a", "script": "x()"}]),
        ok(steps=[{"goto": "https://example.com"}]),
        ok(expect=[{"count": "li", "equals": 101}]),
        ok(expect=[{"count": "li", "equals": -1}]),
        ok(expect=[{"count": "li", "equals": "3"}]),
        ok(expect=[{"text": "h1", "contains": ""}]),
        ok(id="c09"),
        ok(command="rm -rf /"),
    ],
)
def test_everything_else_is_refused(raw: dict[str, Any]) -> None:
    accepted, dropped = criteria.validate([raw])
    assert accepted == [] and len(dropped) == 1


def test_a_proposal_has_no_id_field() -> None:
    assert "id" not in CriterionProposal.model_fields
    with pytest.raises(ValueError):
        CriterionProposal.model_validate(ok(id="c01"))


def test_ids_are_set_by_code_in_order_of_the_accepted() -> None:
    accepted, dropped = criteria.validate([ok(), "not a dict", ok(says=""), ok(), ok()])
    assert [c["id"] for c in accepted] == ["c01", "c02", "c03"]
    assert dropped[0]["reason"] == "criterion: not an object"


def test_dropped_reasons_name_fields_not_values() -> None:
    _, dropped = criteria.validate([ok(steps=[{"click": "text=SECRET-VALUE"}])])
    assert "SECRET-VALUE" not in dropped[0]["reason"]
    assert dropped[0]["says"] == ok()["says"]


def test_at_most_twelve_proposals() -> None:
    accepted, dropped = criteria.validate([ok()] * 14)
    assert len(accepted) == criteria.PROPOSALS_MAX == 12
    assert accepted[-1]["id"] == "c12"
    assert [d["reason"] for d in dropped] == ["too many criteria"] * 2


def test_fixed_criteria_refuse_rather_than_drop() -> None:
    assert [c["id"] for c in criteria.validate_fixed([ok(), ok()])] == ["c01", "c02"]
    with pytest.raises(ValueError, match=r"criteria\[1\]"):
        criteria.validate_fixed([ok(), ok(says="")])
    with pytest.raises(ValueError):
        criteria.validate_fixed([])
    with pytest.raises(ValueError):
        criteria.validate_fixed([ok()] * 21)


def test_parse_refuses_a_tampered_stored_criterion() -> None:
    accepted, _ = criteria.validate([ok()])
    tampered = [{**accepted[0], "expect": [{"visible": "xpath=//a"}]}]
    with pytest.raises(ValueError):
        criteria.parse(tampered)


def test_playwright_selector_is_always_css() -> None:
    assert criteria.playwright_selector("#new") == "css=#new"
    with pytest.raises(ValueError):
        criteria.playwright_selector("//a")


def test_results_and_progress() -> None:
    items = [
        {"name": "index-exists", "passed": True},
        {"name": "criterion:c01", "passed": True},
        {"name": "criterion:c02", "passed": False},
    ]
    assert criteria.results(items) == {"c01": True, "c02": False}
    assert criteria.progress(items) == (2, 3)


def test_a_long_list_is_read_only_up_to_a_limit() -> None:
    """Review finding 5 (5 December): 500 proposals are not all validated or listed."""
    accepted, dropped = criteria.validate([ok()] * 500)
    assert len(accepted) == 12
    assert len(dropped) == 1 + (criteria.LOOKED_AT_MAX - 12)
    assert dropped[0]["reason"] == f"{500 - criteria.LOOKED_AT_MAX} more not read"
