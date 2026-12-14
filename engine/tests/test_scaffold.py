"""The package imports (scaffold smoke test)."""

import app_factory


def test_package_imports() -> None:
    assert app_factory.__doc__
