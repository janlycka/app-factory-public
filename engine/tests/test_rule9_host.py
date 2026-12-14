"""C5b, hard rule 9 (host): `serve()` refuses any bind address but 127.0.0.1, before binding.

Only guard tests live here: with `-p off_rule9_host` every test must fail. uvicorn's
`Server.run` is replaced, so with the guard off `serve()` returns instead of binding.
"""

from __future__ import annotations

import pytest
import uvicorn

from app_factory import api, errors
from fakes_api import make_app


@pytest.mark.parametrize("host", ["0.0.0.0", "::", "192.168.1.10", "localhost", "::1"])
def test_serve_refuses_a_non_loopback_host(host: str, monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[str] = []
    monkeypatch.setattr(uvicorn.Server, "run", lambda self, *a, **k: ran.append("run"))
    app, _, _ = make_app()
    with pytest.raises(errors.HostNotAllowedError):
        api.serve(app, host=host, port=8765)
    assert ran == []
