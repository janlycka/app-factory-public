"""R1 of evaluation A's round 1 (M6d criteria): code leaves outside addresses out of the
spec. A sentence of the text, an item of said / implied / gaps / questions, or a proposed
criterion that names one is dropped; the title keeps its words without the address. File
names and code stay. `shape_reply` returns the cleaned reply and its count; the shape node
stores the count as `outside_dropped`."""

import dataclasses
from typing import Any

import pytest

from app_factory import nodes, outside, scenarios
from app_factory.config import Settings
from app_factory.runner import Engine
from app_factory.scripted import ScriptedModels, structured
from app_factory.state import ShapeReply

CDN = "https://cdn.jsdelivr.net/npm/canvas-confetti"


@pytest.mark.parametrize(
    "text",
    [
        CDN,
        "http://example.com",
        "//cdn.example.net/lib.js",
        "cdn.jsdelivr.net/npm/canvas-confetti",
        "www.example.org",
        "example.com",
        "fonts.googleapis.com",
        "ftp://files.example.io/x",
    ],
)
def test_an_outside_address_is_found(text: str) -> None:
    assert outside.names_one(f"A script tag loads {text} for fun.")


@pytest.mark.parametrize(
    "text",
    [
        "Save to index.html and app.js.",
        "Use localStorage.setItem and Date.now().",
        "Big text, e.g. 48px; i.e. readable.",
        "The list keeps 3.5 items on average.",
        "Store as data.json in the browser.",
        "The heading says Quote of the day.",
        "Version 1.2.3 of the page.",
        "Read items.at(-1) and console.info the rest.",
    ],
)
def test_file_names_and_code_stay(text: str) -> None:
    assert not outside.names_one(text)


def test_the_reply_is_cleaned_and_counted() -> None:
    reply = ShapeReply(
        title=f"Quote of the day ({CDN})",
        said=["a quote a day", f"confetti from {CDN}"],
        implied=["big text"],
        gaps=["see www.example.org for ideas"],
        text=(
            "A page shows one quote a day. "
            f"A script tag loads {CDN} so it looks festive.\n"
            "The quote is chosen by the date. It is big!"
        ),
        questions=["Which quotes?", "Use cdn.example.net/x?"],
        criteria=[
            {"says": "Has a heading", "expect": [{"visible": "h1"}]},
            {"says": "Loads example.com/lib.js", "expect": [{"visible": "script"}]},
        ],
    )
    cleaned, dropped = outside.clean(reply)
    assert dropped == 6
    assert cleaned.title == "Quote of the day"
    assert cleaned.said == ["a quote a day"]
    assert cleaned.implied == ["big text"]
    assert cleaned.gaps == []
    assert cleaned.text == (
        "A page shows one quote a day.\nThe quote is chosen by the date. It is big!"
    )
    assert cleaned.questions == ["Which quotes?"]
    assert [c["says"] for c in cleaned.criteria] == ["Has a heading"]


def test_a_clean_reply_is_unchanged() -> None:
    reply = ShapeReply(title="Coin flip", said=["two names"], text="A page. It flips.")
    cleaned, dropped = outside.clean(reply)
    assert dropped == 0
    assert cleaned.model_dump() == reply.model_dump()
    assert cleaned.text == "A page. It flips."


class _Sink:
    def budget(self) -> str | None:
        return None

    def book(self, call: Any) -> None:
        pass


def _shape(**kw: Any) -> dict[str, Any]:
    args: dict[str, Any] = {"title": "Quotes", "text": "One quote a day.", "criteria": []}
    args.update(kw)
    return args


def test_shape_reply_returns_the_cleaned_reply() -> None:
    models = ScriptedModels(
        {"shape": structured(ShapeReply, _shape(text=f"One quote a day. Load {CDN}."))}
    )
    reply = nodes.shape_reply([], "an idea", models("shape", "light"), _Sink())
    assert reply.text == "One quote a day."
    assert reply.outside_dropped == 1
    assert "outside_dropped" not in reply.model_dump()
    assert "outside_dropped" not in ShapeReply.model_json_schema()["properties"]


def test_the_shape_node_stores_the_count(tmp_settings: Settings) -> None:
    settings = dataclasses.replace(tmp_settings, scenario="criteria")
    sc = scenarios.load("criteria", settings.data_dir)
    assert isinstance(sc.models, ScriptedModels)
    sc.models._replies["shape"] = structured(
        ShapeReply, _shape(text=f"One quote a day. Load {CDN} for confetti.")
    )
    engine = Engine(settings, plugs=sc.plugs, models=sc.models)
    try:
        view = engine.view(engine.start("x"))
        assert view.pending is not None
        spec = view.pending["spec"]
        assert spec["text"] == "One quote a day."
        assert spec["outside_dropped"] == 1
    finally:
        engine.close()
