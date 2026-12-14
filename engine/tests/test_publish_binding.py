"""A publish approval is bound to the delivered commit: it is refused before delivery, it
records the commit, and `publish` refuses an approval given for another commit (or none)."""

from collections.abc import Iterator

import pytest

from app_factory.config import Settings
from app_factory.errors import NotApprovedError, RunNotWaitingError
from app_factory.plugs import FakePublisher
from app_factory.runner import Engine, auto_approve


@pytest.fixture
def engine(tmp_settings: Settings) -> Iterator[Engine]:
    engine = Engine(tmp_settings)
    yield engine
    engine.close()


def test_approve_publish_refused_before_delivery(engine: Engine) -> None:
    run_id = engine.start("a todo app")
    with pytest.raises(RunNotWaitingError):
        engine.approve_publish(run_id, "test")
    assert engine.record.approval_commits(run_id, "publish", "approve") == []
    assert "approval_given" not in [e.type for e in engine.record.events_after(0, run_id)]


def test_approve_publish_records_the_delivered_commit(engine: Engine) -> None:
    run_id = engine.start("a todo app")
    auto_approve(engine, run_id)
    engine.approve_publish(run_id, "test")
    commit = engine.state(run_id).values["delivered"]["commit"]
    assert engine.record.approval_commits(run_id, "publish", "approve") == [commit]


def test_publish_refuses_an_approval_for_another_commit(engine: Engine) -> None:
    run_id = engine.start("a todo app")
    auto_approve(engine, run_id)
    engine.record.record_approval(run_id, "publish", "approve", "test", None, commit="0" * 40)
    with pytest.raises(NotApprovedError):
        engine.publish(run_id)
    engine.record.record_approval(run_id, "publish", "approve", "test", None)  # no commit
    with pytest.raises(NotApprovedError):
        engine.publish(run_id)
    publisher = engine.plugs.publisher
    assert isinstance(publisher, FakePublisher) and publisher.calls == []
