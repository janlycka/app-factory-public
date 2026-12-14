"""G5: the guard (hard rule 11, ADR-009 section 5) on hand-made traces. Each of the four
signals stops on its trace and does not stop on its near miss; `backward_steps` counts the
returns; the order of checking is `STOP_KINDS`; details are escaped and short."""

import dataclasses
import itertools
import json

from app_factory import guard
from app_factory.caps import Caps
from app_factory.guard import Call, Step, Trace

CAPS = Caps()  # stall_steps 6, repeat_limit 3


def write(path: str, sha: str, changed: bool = True) -> Call:
    args = json.dumps({"content": sha, "path": path}, sort_keys=True)
    return Call("write_file", args, path=path, sha=sha, changed=changed)


def read(path: str) -> Call:
    return Call("read_file", json.dumps({"path": path}, sort_keys=True))


def check_call(name: str, detail: str | None) -> Call:
    failed = (name, detail) if detail is not None else None
    return Call("run_check", json.dumps({"name": name}), failed_check=failed)


def trace(*steps: Step) -> Trace:
    return Trace(list(steps))


def calls(*items: Call) -> Step:
    return Step(calls=items)


# --- loop:file ---


def test_one_rollback_is_no_stop_but_a_backward_step() -> None:
    t = trace(calls(write("a.js", "A")), calls(write("a.js", "B")), calls(write("a.js", "A")))
    assert guard.check(t, CAPS) is None
    assert guard.backward_steps(t) == 1


def test_a_b_a_b_stops_at_the_second_return() -> None:
    t = trace(*(calls(write("index.html", h)) for h in "ABAB"))
    stop = guard.check(t, CAPS)
    assert stop is not None and (stop.kind, stop.detail) == ("loop:file", "index.html")
    assert guard.backward_steps(t) == 2


def test_a_b_a_then_a_c_a_stops() -> None:
    t = trace(*(calls(write("x.css", h)) for h in "ABACA"))
    assert guard.check(trace(*t.steps[:4]), CAPS) is None
    stop = guard.check(t, CAPS)
    assert stop is not None and stop.kind == "loop:file"


def test_returns_on_two_paths_are_counted_per_path() -> None:
    t = trace(*(calls(write(p, h)) for p in ("a.js", "b.js") for h in "ABA"))
    assert guard.check(t, CAPS) is None
    assert guard.backward_steps(t) == 2


def test_a_write_that_changes_nothing_is_no_state() -> None:
    t = trace(
        calls(write("a.js", "A")),
        calls(write("a.js", "B")),
        calls(write("a.js", "B", changed=False)),
        calls(write("a.js", "A")),
    )
    assert guard.backward_steps(t) == 1
    assert guard.check(t, CAPS) is None


# --- loop:call ---


def test_three_identical_calls_stop() -> None:
    t = trace(calls(read("app.js")), calls(read("app.js")), calls(read("app.js")))
    stop = guard.check(t, CAPS)
    assert stop is not None and (stop.kind, stop.detail) == ("loop:call", "read_file")
    assert guard.check(trace(*t.steps[:2]), CAPS) is None


def test_three_identical_calls_in_one_step_stop() -> None:
    assert guard.check(trace(calls(*[read("a")] * 3)), CAPS) is not None


def test_three_repeats_with_a_changing_write_between_are_no_stop() -> None:
    t = trace(
        calls(read("app.js")),
        calls(read("app.js")),
        calls(write("app.js", "A")),
        calls(read("app.js")),
        calls(read("app.js")),
        calls(write("app.js", "B")),
        calls(read("app.js")),
    )
    assert guard.check(t, CAPS) is None


def test_a_write_that_changes_nothing_does_not_reset_the_count() -> None:
    t = trace(
        calls(read("a")),
        calls(read("a")),
        calls(write("b.js", "B")),
        calls(write("b.js", "B", changed=False)),
        calls(read("a")),
        calls(read("a")),
        calls(write("b.js", "B", changed=False)),
        calls(read("a")),
    )
    stop = guard.check(t, CAPS)
    assert stop is not None and stop.kind == "loop:call"


def test_the_same_write_three_times_is_a_loop_too() -> None:
    same = write("a.js", "A")
    unchanged = write("a.js", "A", changed=False)
    stop = guard.check(trace(calls(same), calls(unchanged), calls(unchanged)), CAPS)
    assert stop is not None and stop.kind == "loop:call"


def test_the_repeat_limit_comes_from_the_caps() -> None:
    t = trace(*[calls(read("a"))] * 4)
    assert guard.check(t, Caps(repeat_limit=5)) is None
    assert guard.check(trace(*t.steps, calls(read("a"))), Caps(repeat_limit=5)) is not None


# --- loop:check ---


def test_the_same_check_error_three_times_stops() -> None:
    t = trace(
        calls(check_call("page-opens", "timeout"), read("a")),
        calls(check_call("page-opens", "timeout"), read("b")),
        calls(check_call("page-opens", "timeout")),
    )
    stop = guard.check(t, CAPS)
    assert stop is not None and (stop.kind, stop.detail) == ("loop:check", "page-opens")


def test_the_engines_own_probes_never_count_as_repeats() -> None:
    """Review finding 2 (5 December): write, a refused done claim (two probes see the
    same failure), then one `run_check` by the model is a normal re-check, no stop."""
    probe = Step(passing=frozenset(), failed=(("console-clean", "error"),), total=5)
    t = trace(
        Step(
            calls=(write("index.html", "A"),),
            passing=frozenset(),
            failed=(("console-clean", "error"),),
            total=5,
        ),
        probe,
        calls(check_call("console-clean", "error")),
    )
    assert guard.check(t, CAPS) is None


def test_the_same_error_after_a_changing_write_is_no_stop() -> None:
    t = trace(
        calls(check_call("page-opens", "timeout")),
        calls(check_call("page-opens", "timeout"), read("a")),
        calls(write("index.html", "A")),
        calls(check_call("page-opens", "timeout"), read("b")),
    )
    assert guard.check(t, CAPS) is None


def test_a_different_detail_is_a_different_error() -> None:
    t = trace(
        calls(check_call("page-opens", "timeout")),
        calls(check_call("page-opens", "status 404"), read("a")),
        calls(check_call("page-opens", "timeout"), read("b")),
    )
    stop = guard.check(t, CAPS)  # the same call three times is loop:call, not loop:check
    assert stop is not None and stop.kind == "loop:call"
    assert guard.check(t, Caps(repeat_limit=4)) is None


def test_passed_checks_never_count() -> None:
    t = trace(*[calls(check_call("page-opens", None), read(str(i))) for i in range(5)])
    stop = guard.check(t, CAPS)
    assert stop is None or stop.kind != "loop:check"


# --- stall ---


def probed(*passing: str, failing: tuple[str, ...] = ("criterion:c02",)) -> Step:
    """A probed step after a changing write (a fresh content each time)."""
    return Step(
        calls=(write("index.html", f"v{next(_VERSIONS)}"),),
        passing=frozenset(passing),
        failed=tuple((f, "expect 1 visible: not found") for f in failing),
        total=len(passing) + len(failing),
    )


_VERSIONS = itertools.count()


def test_stall_steps_probed_steps_without_a_new_pass_stop() -> None:
    first = probed("index-exists", "criterion:c01")
    same = [probed("index-exists", "criterion:c01") for _ in range(6)]
    stop = guard.check(trace(first, *same), CAPS)
    assert stop is not None and (stop.kind, stop.detail) == ("stall", "criterion:c02")


def test_five_probed_steps_without_progress_are_no_stop() -> None:
    first = probed("index-exists", "criterion:c01")
    same = [probed("index-exists", "criterion:c01") for _ in range(5)]
    assert guard.check(trace(first, *same), CAPS) is None


def test_a_new_pass_starts_the_count_again() -> None:
    steps = [probed("index-exists")] + [probed("index-exists") for _ in range(4)]
    steps += [probed("index-exists", "criterion:c01", failing=("criterion:c03",))]
    steps += [probed("index-exists", "criterion:c01", failing=("criterion:c03",)) for _ in range(5)]
    assert guard.check(trace(*steps), CAPS) is None


def test_steps_without_the_probe_do_not_count() -> None:
    first = probed("index-exists")
    steps = [first]
    for _ in range(5):
        steps += [calls(read("a"), Call("list_files", str(len(steps)))), probed("index-exists")]
    assert guard.check(trace(*steps), CAPS) is None


def test_never_while_every_item_passes() -> None:
    every = [probed("index-exists", "criterion:c01", failing=()) for _ in range(30)]
    assert guard.check(trace(*every), CAPS) is None


def test_an_old_checker_with_no_items_never_stalls() -> None:
    empty = [Step(calls=(write("a.js", f"{i}"),), passing=frozenset(), total=0) for i in range(9)]
    assert guard.check(trace(*empty), CAPS) is None


def test_stall_steps_comes_from_the_caps() -> None:
    steps = [probed("index-exists")] + [probed("index-exists") for _ in range(2)]
    assert guard.check(trace(*steps), Caps(stall_steps=2)) is not None
    assert guard.check(trace(*steps), Caps(stall_steps=3)) is None


# --- order, reason, detail ---


def test_order_of_checking_is_stop_kinds() -> None:
    assert guard.STOP_KINDS == ("loop:file", "loop:check", "loop:call", "stall")
    # three identical failing checks: both loop:check and loop:call fire; the more
    # specific loop:check first
    t = trace(*[calls(check_call("page-opens", "timeout"))] * 3)
    stop = guard.check(t, CAPS)
    assert stop is not None and stop.kind == "loop:check"


def test_a_probe_that_could_not_run_is_no_stall() -> None:
    """Review finding 6: a broken checker is not the builder's stall."""
    broken = Step(
        calls=(write("index.html", "A"),),
        passing=frozenset(),
        failed=(("criteria", "the check could not run"),),
        total=1,
    )
    t = trace(
        *[dataclasses.replace(broken, calls=(write("index.html", str(k)),)) for k in range(12)]
    )
    assert guard.check(t, CAPS) is None


def test_reasons_are_fixed_text_with_the_caps_numbers() -> None:
    caps = Caps(stall_steps=4, repeat_limit=5)
    assert guard.reason("loop:file", caps) == "loop: a file went back to an earlier state twice"
    assert guard.reason("loop:call", caps) == "loop: the same tool call 5 times"
    assert guard.reason("loop:check", caps) == (
        "loop: the same check failed 5 times with the same error"
    )
    assert guard.reason("stall", caps) == "stall: 4 steps with no new criterion passing"


def test_details_are_escaped_and_short() -> None:
    path = "a\nb\x1b" + "x" * 200 + ".js"
    stop = guard.check(trace(*(calls(write(path, h)) for h in "ABAB")), CAPS)
    assert stop is not None
    assert "\n" not in stop.detail and "\x1b" not in stop.detail
    assert stop.detail.startswith("a\\nb\\x1b")
    assert len(stop.detail) <= guard.DETAIL_MAX
