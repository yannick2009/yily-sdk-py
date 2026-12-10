from importlib.metadata import version

import yily


def test_package_exposes_version() -> None:
    assert isinstance(yily.__version__, str)
    assert yily.__version__ == version("yily-sdk")
