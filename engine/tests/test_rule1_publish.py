"""C8b, hard rule 1 (publish): nothing leaves the machine without its own approval.
`Engine.publish` refuses without a `publish` approval and the publisher is not called;
after `approve_publish` it is called once; `deliver` never calls it. Switch-off:
`off_rule1_publish` (every test here goes red)."""

from pathlib import Path

import pytest

from app_factory.config import Settings
from app_factory.errors import NotApprovedError
from app_factory.plugs import FakePublisher
from app_factory.runner import Engine, auto_approve


def test_publish_needs_its_own_approval(tmp_settings: Settings) -> None:
    engine = Engine(tmp_settings)
    try:
        publisher = engine.plugs.publisher
        assert isinstance(publisher, FakePublisher)
        run_id = engine.start("a todo app")
        assert auto_approve(engine, run_id).summary.status == "delivered"
        assert publisher.calls == []  # deliver never publishes

        with pytest.raises(NotApprovedError):
            engine.publish(run_id)
        assert publisher.calls == []

        engine.approve_publish(run_id, "test")
        engine.publish(run_id)
        ws = Path(engine.state(run_id).values["delivered"]["workspace"])
        assert publisher.calls == [(run_id, ws)]
    finally:
        engine.close()
