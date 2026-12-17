import sys
import uuid
from datetime import datetime, UTC
from pathlib import Path

_APP_PLATFORM_INIT = (
    Path(__file__).resolve().parent.parent / "platform" / "__init__.py"
).resolve()


def get_datetime() -> datetime:
    """
    Returns the current datetime in UTC.
    """
    return datetime.now(tz=UTC)


def get_uuid() -> uuid.UUID:
    """
    Returns a new random UUID.
    """
    return uuid.uuid4()


# TODO: Rename platform package
def use_application_platform_package() -> None:
    """Make ``platform.*`` imports resolve to the application package.

    Test runners and servers import the standard library ``platform`` module
    before application code runs. Dropping it from ``sys.modules`` lets the
    next import load ``src/platform``, whose ``__init__`` re-exports the
    standard library API for libraries that import it later.
    """
    module = sys.modules.get("platform")
    if module is None:
        return

    module_file = getattr(module, "__file__", None)
    if module_file is not None:
        try:
            if Path(module_file).resolve() == _APP_PLATFORM_INIT:
                return
        except OSError:
            pass

    del sys.modules["platform"]
