from __future__ import annotations

import importlib
import inspect
from collections.abc import Callable, Iterable, Mapping

from fastapi import HTTPException

from config import SRC_FOLDER

ExceptionResponse = HTTPException | Callable[[Exception], HTTPException]


class APIHTTPException(HTTPException):
    """HTTPException that can carry a machine-readable error code."""

    def __init__(
        self,
        status_code: int,
        detail: str | None = None,
        *,
        code: str | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> None:
        super().__init__(
            status_code=status_code,
            detail=detail,
            headers=dict(headers) if headers is not None else None,
        )
        self.code = code


class ExceptionHandler:
    """Base class for package-level exception handlers.

    Subclasses declare an ``exceptions`` mapping of service exceptions to
    either the ``HTTPException`` that should be returned for them or a callable
    that builds the response from the raised exception.
    """

    exceptions: Mapping[type[Exception], ExceptionResponse] = {}

    @classmethod
    def mapping(cls) -> Mapping[type[Exception], ExceptionResponse]:
        return cls.exceptions


def discover_exception_handlers() -> Iterable[type[ExceptionHandler]]:
    """Find ``ExceptionHandler`` subclasses in packages that have a router."""
    for path in SRC_FOLDER.iterdir():
        if not path.is_dir() or not (path / "router.py").is_file():
            continue
        if not (path / "exception.py").is_file():
            continue

        module = importlib.import_module(f"{path.name}.exception")
        for _, obj in inspect.getmembers(module, inspect.isclass):
            if (
                issubclass(obj, ExceptionHandler)
                and obj is not ExceptionHandler
                and obj.__module__ == module.__name__
            ):
                yield obj


def load_exception_handlers(
    handlers: Iterable[type[ExceptionHandler]] | None = None,
) -> dict[type[Exception], ExceptionResponse]:
    """Build an exception-to-response map from the given handlers."""
    handler_classes = (
        handlers if handlers is not None else discover_exception_handlers()
    )

    exception_map: dict[type[Exception], ExceptionResponse] = {}
    for handler in handler_classes:
        exception_map.update(handler.mapping())
    return exception_map
