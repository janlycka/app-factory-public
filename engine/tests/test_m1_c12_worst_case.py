"""C12: the worst-case number of model calls per run (ADR-002 section 11).

M2 fix 1: review makes up to `plugs.REVIEW_CALLS_PER_ATTEMPT` (2) calls per attempt, the
call with the screenshot and once more without it (ADR-005 10.11), so the bound without
kills is 204 (was 195); with kills it stays 800 (the builder's 20 is still the largest).

M8 (ADR-014 section 2): the `layouts` stage adds one light call per attempt: 207 without
kills. M8 review fix 2: each adjust at the spec approval adds one more light call, at most
`wireframe.ADJUSTS_MAX` (3) per run, not per attempt (the `adjusts` count is the run's):
210 without kills, 803 with them."""

from app_factory import plugs, wireframe
from app_factory.caps import Caps, WorstCase, worst_case_calls

MAX_FIX_ROUNDS = 2  # ADR-002 section 2; graph.py (T3) owns the constant


def per_stage(caps: Caps) -> dict[str, int]:
    return {
        "shape": 1,
        "layouts": 1,
        "build": caps.max_builder_calls,
        "review": plugs.REVIEW_CALLS_PER_ATTEMPT,
        "learn": 1,
    }


def test_review_makes_at_most_two_calls() -> None:
    assert plugs.REVIEW_CALLS_PER_ATTEMPT == 2


def test_defaults_give_207_and_800() -> None:
    caps = Caps()
    # 3 attempts x (shape 1 + layouts 1 + 3 rounds x build 20 + 3 rounds x review 2
    # + learn 1) = 207
    assert worst_case_calls(caps, per_stage(caps), MAX_FIX_ROUNDS) == WorstCase(
        without_kills=207, with_kills=800
    )


def test_adjusts_add_at_most_three_calls_per_run() -> None:
    assert wireframe.ADJUSTS_MAX == 3
    caps = Caps()
    worst = worst_case_calls(caps, per_stage(caps), MAX_FIX_ROUNDS)
    # 207 + 3 adjusts x 1 light call = 210; with kills 800 + 3 = 803 (a resumed adjust
    # never repeats its finished call, so a kill adds none)
    assert worst.without_kills + wireframe.ADJUSTS_MAX == 210
    assert worst.with_kills + wireframe.ADJUSTS_MAX == 803


def test_computed_from_caps() -> None:
    caps = Caps(max_retries=0, max_builder_calls=5, max_steps=10)
    # 1 attempt x (shape 1 + layouts 1 + 3 rounds x build 5 + 3 rounds x review 2
    # + learn 1) = 24
    assert worst_case_calls(caps, per_stage(caps), MAX_FIX_ROUNDS) == WorstCase(24, 50)


def test_no_fix_rounds() -> None:
    caps = Caps()
    assert worst_case_calls(caps, per_stage(caps), 0).without_kills == 3 * (1 + 1 + 20 + 2 + 1)


def test_no_calls() -> None:
    assert worst_case_calls(Caps(), {}, 2) == WorstCase(0, 0)
