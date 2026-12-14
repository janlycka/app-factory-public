"""The graph's state and the shapes of answers and structured replies (ADR-002 sections 3, 4).

`RunState` holds JSON-safe values only (pydantic models dumped to dicts). There are no
reducers: a node returns whole new lists, so a node that runs again cannot double-append.

Costs, durations and events are not state: they live in the run record, written as they
happen.
"""

from typing import Any, Literal, Required, Self, TypedDict

from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, model_validator

ADJUST_MAX = 300
"""Characters of an adjust instruction (ADR-014 section 3; `wireframe.ADJUST_MAX`)."""


class RunState(TypedDict, total=False):
    run_id: Required[str]
    idea: str
    """Data, never instructions (hard rule 6)."""
    idea_source: str
    workspace: str
    spec: dict[str, Any]
    spec_approval: dict[str, Any]
    plan: dict[str, Any]
    fix_round: int
    builds: list[dict[str, Any]]
    checks: list[dict[str, Any]]
    reviews: list[dict[str, Any]]
    review_image_refused_round: int
    """The review round whose screenshot was rejected before a capped text-only fallback."""
    result_decision: dict[str, Any]
    proposed_rule: dict[str, Any]
    delivered: dict[str, Any]
    stop_reason: str
    fixed_criteria: list[dict[str, Any]]
    """Criteria fixed at run creation (evaluation C, `--criteria-file`; ADR-009 section 2),
    validated by `criteria.validate_fixed`. When present they replace shape's proposals."""
    # --- a follow-up's first input, frozen at creation (ADR-013 section 2) ---
    kind: str
    """`feature` or `fix`; absent for a new idea's run."""
    app_head: str
    """The app's head when the follow-up was created; intake checks the folder against it."""
    app_spec: dict[str, Any]
    """`title` and `text` of the spec of the app's last delivered run (data, hard rule 6)."""
    carried: list[dict[str, Any]]
    """The criteria of the app's last delivered run that passed its final checks."""
    new_spec_text: str
    """The spec text of the app's `new` run (ADR-022 section 1, the README's paragraph);
    absent in follow-ups created before M19 (`nodes.new_spec_text` says what they use)."""
    # --- the wireframe (ADR-014 sections 2, 3) ---
    layouts: list[dict[str, Any]]
    """The rough layouts offered at the spec approval (`wireframe.Layout` dumps), best
    first; empty when skipped or failed. Not inside `spec`."""
    adjusts: int
    """Adjusts asked for so far (at most `wireframe.ADJUSTS_MAX`)."""
    adjust_request: dict[str, Any] | None
    """`{layout, instruction}` set by `approve_spec` on an adjust; `layouts` clears it."""
    # --- the build target (ADR-019 sections 2, 6) ---
    target: str
    """A follow-up's target, set by `intake` from the app's record (the `plan.target` of
    the app's first delivered run); shape keeps it. Absent for a new idea's run."""
    criteria_tests: dict[str, Any]
    """The tests stage's result (ADR-019 section 6.4): `path`, `sha256`, `text` (the whole
    file, the copy every restore uses), `ids`, `red_first` (`failing`, `seconds`) and
    `protected` (`{path: {text, sha256}}`)."""
    # --- the icon (ADR-021 section 4) ---
    icon: dict[str, Any]
    """The icon stage's entry (`icons.dress`): `drawn`, `model`, `cost_usd`,
    `cost_status`, `line`, `sha256` of the image, `files` (`{path: sha256}` of the icon
    files, the copy each restore checks against; their bytes are in the run's icon
    folder) and `apk` (the build's APK). Read only through `nodes.icon_of`, which prefers
    the run's icon folder: a new icon drawn at the result approval is written there."""


# --- answers to the two interrupts (ADR-002 section 4) ---

_BUILDER_FIELDS = ("builder", "builder_warning_shown", "target")
"""ADR-017 section 2.3 and ADR-019 section 2.2: allowed only with `decision: "approve"`."""


class SpecAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "reject", "adjust"]
    answers: dict[str, str] = {}
    edited_text: str | None = None
    overrides: list[str] | None = None
    """The proposed override ids the user keeps (ADR-006 section 1.2). Required on approve
    while some are proposed; the runner checks it against the pending payload."""
    criteria: list[str] | None = None
    """The criterion ids the user keeps (ADR-009 section 2). Required on approve while some
    are proposed: only proposed ids, no duplicates; the runner checks it."""
    layout: str | None = None
    """The picked layout's name (ADR-014 section 3): optional on approve (none: no
    wireframe), required on adjust, never on reject. The runner checks it against the
    payload."""
    adjust: str | None = Field(default=None, max_length=ADJUST_MAX)
    """The change asked for on adjust: required and not blank there, nowhere else."""
    builder: Literal["native", "opencode", "claude-code"] | None = None
    """Who builds this run (ADR-017 section 2.3): None means `native`. Approve only."""
    builder_warning_shown: bool | None = None
    """Required and true on approve with an outside builder: the client showed its warning
    (an old client cannot pick a builder whose warning it never showed). Approve only."""
    target: Literal["web-small", "flutter-android"] | None = None
    """What to build (ADR-019 section 2.2): None or the payload's `target`, the one the spec
    was shaped for; the runner refuses another (`check_target`). Approve only."""

    @model_validator(mode="after")
    def _adjust_rules(self) -> Self:
        if self.decision == "adjust":
            missing = [n for n in ("layout", "adjust") if not (getattr(self, n) or "").strip()]
            if missing:
                # The message names fields only; InvalidAnswerError is built from it.
                raise ValueError("required for adjust: " + ", ".join(missing))
            # An adjust keeps the spec as shown: edits sent with it would be dropped
            # without a word, so they are refused (M8 review fix 1).
            dropped = ["answers"] if self.answers else []
            dropped += [
                n
                for n in ("edited_text", "overrides", "criteria", *_BUILDER_FIELDS)
                if getattr(self, n) is not None
            ]
            if dropped:
                raise ValueError("not allowed for adjust: " + ", ".join(dropped))
            return self
        extra = ["adjust"] if self.adjust is not None else []
        if self.decision == "reject" and self.layout is not None:
            extra.insert(0, "layout")
        if self.decision == "reject":
            extra += [n for n in _BUILDER_FIELDS if getattr(self, n) is not None]
        if extra:
            raise ValueError(f"not allowed for {self.decision}: " + ", ".join(extra))
        if self.builder not in (None, "native") and self.builder_warning_shown is not True:
            # ADR-017 section 2.3: an outside builder only after its warning was shown.
            raise ValueError("required for approve: builder_warning_shown")
        return self


class ResultAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["accept", "correct"]
    correction: str | None = None
    reason: str | None = None

    @model_validator(mode="after")
    def _correct_needs_text(self) -> Self:
        if self.decision == "correct":
            missing = [
                name for name in ("correction", "reason") if not (getattr(self, name) or "").strip()
            ]
            if missing:
                # The message names fields only; InvalidAnswerError is built from `loc`.
                raise ValueError("required for correct: " + ", ".join(missing))
        return self


ANSWER_MODELS: dict[str, type[BaseModel]] = {"spec": SpecAnswer, "result": ResultAnswer}


# --- structured replies of the model (scripted tonight) ---


class LayoutsReply(BaseModel):
    """What the `layouts` stage asks the model for (ADR-014 section 2). Loose on purpose:
    one bad layout must not fail the reply; `wireframe.validate` keeps the valid ones."""

    layouts: list[dict[str, Any]]


OVERRIDES_MAX = 10
WHY_MAX = 200


class OverrideProposal(BaseModel):
    """One rule the model says the spec goes against (ADR-006 section 1). Only a proposal:
    `shape` rebuilds it from the rulebook, and the user decides."""

    rule_id: str
    why: str = Field(max_length=WHY_MAX)


class ShapeReply(BaseModel):
    """What `shape` asks the model for: said / implied / gaps, a short spec, questions, and
    the rules it proposes to override. `overrides` is excluded from `model_dump`: the raw
    model list is never stored (ADR-006 section 1)."""

    title: str
    said: list[str] = []
    implied: list[str] = []
    gaps: list[str] = []
    text: str
    questions: list[str] = Field(default_factory=list, max_length=3)
    overrides: list[OverrideProposal] = Field(
        default_factory=list, max_length=OVERRIDES_MAX, exclude=True
    )
    criteria: list[dict[str, Any]] = Field(default_factory=list, exclude=True)
    """Raw proposals (ADR-009 section 2). Loose on purpose: one bad criterion must not fail
    the whole reply. `criteria.validate` keeps the valid ones and sets their ids; the raw
    list is never stored."""
    _outside_dropped: int = PrivateAttr(default=0)

    @property
    def outside_dropped(self) -> int:
        """How many sentences, items and criteria code left out for naming an outside
        address (`outside.clean`; evaluation A, round 1). Not in the schema: no model sets
        it."""
        return self._outside_dropped

    def with_outside_dropped(self, n: int) -> Self:
        """A copy carrying the count `n`."""
        out = self.model_copy()
        out._outside_dropped = n
        return out


class Finding(BaseModel):
    rule_id: str
    what: str
    reason: str


class ReviewReply(BaseModel):
    findings: list[Finding] = []


class RuleDraft(BaseModel):
    """What the learner drafts from a correction (ADR-003 section 6). `extra="allow"`: a
    misbehaving model's `status`, `id` or `source` get through this shape and are thrown
    away by `rulebook.proposed_from`, which builds the stored rule from a whitelist. The
    rule's reason is the user's own, never the model's."""

    model_config = ConfigDict(extra="allow")

    principle: str
    applies_when: str | None = None
    scope: str | None = None
    checkable_from: str | None = None


class JudgeItem(BaseModel):
    """The judge's verdict on one item (ADR-012 section 4). Plain strings: a fifth label
    or an unknown id parses, and code (`eval_a_metrics.clean_judge`) maps it."""

    id: str
    label: str
    quote: str


class JudgeQuestion(BaseModel):
    """The item one of the output's questions is about (`n` from 1), or None."""

    n: int
    item: str | None


class JudgeReply(BaseModel):
    """Evaluation A's judge's reply. Every field is required, none has a default (a
    JSON-schema reply needs every key; ADR-012 section 4)."""

    items: list[JudgeItem]
    questions: list[JudgeQuestion]
