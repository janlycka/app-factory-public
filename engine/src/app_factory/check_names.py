"""The fixed list of checks (hard rule 3, ADR-005 section 1). The built-in builder's
`run_check` tool accepts only these names; no tool accepts a command line."""

CHECK_NAMES: tuple[str, ...] = (
    "index-exists",
    "page-opens",
    "console-clean",
    "no-external-requests",
    "has-content",
)

PROBE = "criteria"
"""The progress probe (ADR-009 sections 3-4): the fixed checks except the screenshot, plus
every criterion. Not in `CHECK_NAMES`: a full run loops over that list."""

TOOL_CHECK_NAMES: tuple[str, ...] = (*CHECK_NAMES, PROBE)
"""What the builder's `run_check` tool accepts: the fixed checks and the probe."""

FLUTTER_CHECK_NAMES: tuple[str, ...] = (
    "pub-get",
    "flutter-analyze",
    "flutter-test",
    "flutter-build-debug",
    "emulator-run",
)
"""The fixed checks of a phone app (ADR-019 section 7.1), each with fixed argv. In a result
the criterion items (`criterion:<id>`) come between `flutter-analyze` and `flutter-test`."""
FLUTTER_PROBE_NAMES: tuple[str, ...] = ("pub-get", "flutter-analyze", "flutter-test")
"""What the probe (`only="criteria"`) runs of them, besides the criterion items (7.2)."""

WIREFRAME_ORDER = "wireframe-order"
INFO_CHECKS: tuple[str, ...] = (WIREFRAME_ORDER,)
"""Information beside the checks (ADR-014 section 4), never a gate: not in `CHECK_NAMES`
or `TOOL_CHECK_NAMES`, never run by the probe or as a single check, left out of `passed`
and of the items. A full check with a wireframe returns them as `info`."""
WIREFRAME_MS = 10_000
"""The whole `wireframe-order` budget in the check subprocess; past it the item fails as
`timeout`. The parent's timeout grows by it when a wireframe is sent (M8 review fix 3)."""
INFO_DETAIL_MAX = 200
"""Characters of an information item's detail (ADR-014 section 4): long enough to name
the missing labels and the first pair out of order. The gating fixed checks keep
`checks_web.FIXED_DETAIL_MAX`."""
