"""Errors of the engine (ADR-002 section 12). Messages name fields, ids and classes, never
user text or model text. Model-layer errors are ported from Senate
(`src/senate/graph/errors.py`)."""


class EngineError(Exception):
    """Base for errors raised by engine code. A stage that raises one records a failed
    attempt and is retried within the retry cap."""


# --- model layer (ported from Senate src/senate/graph/errors.py) ---


class ModelNotConfiguredError(EngineError):
    """A required setting (a model id or the API key) is empty. Names the variable."""


class SettingsError(ValueError):
    """A model-server setting is missing or invalid (ADR-004 section 2). `fields` names the
    settings (an API field name or an environment variable), never a value. A ValueError,
    not an `EngineError`: a stage that meets one is not retried; the run is left
    interrupted, resumable once the setting is fixed. API 422 "invalid settings"."""

    def __init__(self, fields: list[str], message: str | None = None) -> None:
        super().__init__(message or "invalid settings: " + ", ".join(fields))
        self.fields = fields


class ScriptedModeError(Exception):
    """A model call was asked for in scripted mode (API 409 "scripted mode")."""


class TooSoonError(Exception):
    """A connection test came less than its interval after the last one (API 429)."""


class ModelDeadlineError(EngineError):
    """A model call gave no answer within its wall-clock deadline. Names who and the seconds."""


SERVER_TIMED_OUT = "the model server timed out"
"""The fixed reason of a call cut by a timeout (M24 B2): the server's (HTTP 504 or 408, or a
body naming a timeout), the client's or the engine's deadline. Never the server's text."""


class ModelTransientError(EngineError):
    """A model call failed in a way a retry may cure: no connection, the client's own
    timeout, a 5xx, a 429 or a 408 from the server (ADR-005, As built M2 fix 1; M24). An
    `EngineError`, so the stage retries within the retry cap. Names the caller and the
    provider's error class, never its message; `status` is the HTTP status when the server
    answered; `retry_after` the server's `Retry-After` in seconds when it sent one as a
    number; `timed_out` whether a timeout cut the request (M24 B2)."""

    def __init__(
        self,
        what: str,
        cause: str,
        status: int | None = None,
        *,
        retry_after: float | None = None,
        timed_out: bool = False,
    ) -> None:
        super().__init__(f"{what} failed for now ({cause})")
        self.cause = cause
        self.status = status
        self.retry_after = retry_after
        self.timed_out = timed_out


class ModelProviderError(Exception):
    """A model server refused a stage's call in a way a retry would not cure (a 400, 401,
    403 or 404). Raised by the stage wrapper in place of the provider's own error, from
    None, so the server's text never reaches the run's checkpoint (hard rule 6; M24 review
    fix 4). Names the stage and the provider's error class only. Not an `EngineError`: the
    run is left interrupted, resumable once the cause is fixed."""


class WaitInterruptedError(Exception):
    """The wait before a stage's retry was cut short because the engine is closing (M24
    B1). Not an `EngineError`: the run is left interrupted, and resuming retries the stage."""


class StructuredOutputError(EngineError):
    """A model gave no valid structured reply. Names the caller and the schema, never the text."""


class ModelRefusedError(EngineError):
    """The model declined to answer (Anthropic's `stop_reason` `refusal`; ADR-008 section 3).
    The call is booked as failed with error `refused`, its cost from the usage. Names the
    caller only, never the reply."""


class MeterError(Exception):
    """The meter failed while booking a model call. `received` keeps what the call returned.
    Not an `EngineError`: the call may have succeeded and been paid, so it is never retried;
    the stage wrapper stops the run with reason `refused:meter`."""

    def __init__(self, message: str, *, received: object = None) -> None:
        super().__init__(message)
        self.received = received


class ScriptExhaustedError(AssertionError):
    """Scripted model only: no reply for this role. An AssertionError so no engine code
    catches it by accident."""


class ScriptError(AssertionError):
    """Scripted model only: the script is wrong (for example, it calls an unbound tool)."""


# --- engine ---


class CapReachedError(Exception):
    """A cap was reached inside a stage (the budget check before a model call). Not an
    `EngineError`: it is not retried; the stage wrapper routes the run to `stopped`."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class ReviewFallbackCappedError(CapReachedError):
    """A cap blocked text-only review after the provider rejected the screenshot."""


class GuardStopError(Exception):
    """Hard rule 11: the build loops or stalls (ADR-009 section 5). Not an `EngineError`:
    a retried attempt would loop again. The stage wrapper routes the run to `stopped`.
    `reason` is fixed text (`guard.reason`); `detail` names a path, tool or check, escaped
    and short, and goes only into the `guard_stop` event."""

    def __init__(self, kind: str, reason: str, detail: str) -> None:
        super().__init__(reason)
        self.kind = kind
        self.reason = reason
        self.detail = detail


class OutsideStopError(Exception):
    """An outside builder cannot go on (ADR-017 section 4.6): the program is missing, the
    target is not `web-small`, the workspace holds a link or an agent file before an
    invocation, or `.git` could not be held. `reason` is fixed text, never tool output. Not
    an `EngineError`: the stage wrapper routes the run to `stopped`, never retried."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class FlutterStopError(OutsideStopError):
    """A phone app cannot go on (ADR-019 sections 4.3, 6.3): the machine is not ready for
    Flutter (`flutter: <first missing item>`), a criterion test passes on an empty app, or
    the criteria tests do not compile. `reason` is fixed text, never tool output. An
    `OutsideStopError`, so the stage wrapper stops the run and never retries it."""


class NotApprovedError(Exception):
    """Hard rule 1: building without an approved spec, or publishing without a publish
    approval. Not an `EngineError`: never retried."""


class DeviceRefusedError(Exception):
    """A device route refused before any `adb` or Flutter command (ADR-021 section 1).
    `reason` is one of `devices`' fixed texts, never the request's values; the API answers
    409 `{"detail": {"error": reason}}`."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class MarkDoneRefusedError(Exception):
    """Marking an idea done in the ideas repo is refused before anything is written
    (ADR-033): not delivered, not from the configured ideas repo, already answered, or a
    write already going. `reason` is a fixed text; the API answers 409
    `{"detail": {"error": reason}}`."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class WorkspaceEscapeError(Exception):
    """Hard rule 2: a path resolves outside the run's workspace."""


class HostNotAllowedError(Exception):
    """Hard rule 9: the API may bind only to 127.0.0.1."""


class LayoutError(Exception):
    """Hard rule 9: the data layout would let a workspace reach the env file or the token."""


class RunNotFoundError(Exception):
    """No run with this id."""


class RunNotWaitingError(Exception):
    """The run is not waiting on this kind of approval (or has finished)."""


class RunBusyError(Exception):
    """Another live process or thread owns the run."""


class RunNotResumableError(RunNotWaitingError):
    """M60 B1: the run cannot be resumed or discarded in its state (API 409 "run not
    resumable" with `reason`, fixed text). A `RunNotWaitingError`, so a caller that treats
    "cannot go on" as one case (the CLI, older tests) still does."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class AppNotFoundError(Exception):
    """No app with this id (ADR-013; API 404 "app not found")."""


class RequestNotFoundError(Exception):
    """The app has no request from the phone with this id (ADR-013; API 404 "request not
    found")."""


class FollowUpRefusedError(Exception):
    """A follow-up run is refused, nothing created (ADR-013 section 2; API 409). `reason`
    is one of the fixed reasons in `record`, never the request's text."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class AdjustLimitError(Exception):
    """An adjust answer when no adjust is left (ADR-014 section 3; API 409 "adjust limit
    reached"). Refused before anything runs."""


class InvalidAnswerError(Exception):
    """An approval answer failed validation. Names the fields only; `message`, when given,
    is fixed text (ADR-019 section 2.2: "start a new idea with the other target")."""

    def __init__(self, fields: list[str], message: str | None = None) -> None:
        text = "invalid answer: " + ", ".join(fields)
        super().__init__(f"{text} ({message})" if message else text)
        self.fields = fields


# --- rules (ADR-003 section 6) ---


class RuleNotFoundError(Exception):
    """No usable rule file with this id (API 404)."""


class RuleStateError(Exception):
    """The decision is not allowed from the rule's current status (API 409)."""


class InvalidRuleError(EngineError):
    """A rule or a decision failed validation. Names the fields only, never a value (API
    422). An `EngineError`, so the learn stage that meets one retries within its cap."""

    def __init__(self, fields: list[str]) -> None:
        super().__init__("invalid rule: " + ", ".join(fields))
        self.fields = fields


# --- ideas from the phone (ADR-007) ---


class PollBusyError(Exception):
    """Another poll of the same source holds the lease (API 409 "poll busy")."""


class IdeasOffError(Exception):
    """Intake from the phone is off: no source is set (API 409 "ideas off")."""


class IdeaNotFoundError(Exception):
    """No pulled or skipped idea has this id (API 404 "idea not found")."""


class IdeaNotStartableError(Exception):
    """The idea already has a run, or was skipped (API 409)."""


class DailyCapReachedError(Exception):
    """Auto-start has started its daily number of runs (counted in the transaction that
    would create the next one)."""


class IconRefusedError(Exception):
    """An icon route refused before anything was drawn or built (ADR-021 section 4).
    `reason` is one of `icons`' fixed texts or a cap reason; the API answers 409
    `{"detail": {"error": reason}}`."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class IconsOffError(Exception):
    """The engine behind the API has no icons (a test fake): the icon routes answer 404."""


class PitchRefusedError(Exception):
    """A pitch route refused before anything was drawn (ADR-026 section 3). `reason` is one
    of `pitch`'s fixed texts; the API answers 409 `{"detail": reason}`."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason
