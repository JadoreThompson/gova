from __future__ import annotations

from collections.abc import Iterable
import logging

from fastapi import HTTPException
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from core.exception import ExceptionHandler, load_exception_handlers


class ExceptionHandlerMiddleware(BaseHTTPMiddleware):
    """Convert service exceptions into their configured HTTP responses."""

    def __init__(
        self,
        app,
        handlers: Iterable[type[ExceptionHandler]] | None = None,
    ):
        super().__init__(app)
        self.exception_map = load_exception_handlers(handlers)
        self._logger = logging.getLogger(self.__class__.__name__)

    async def dispatch(
        self, request: Request, call_next: RequestResponseEndpoint
    ) -> Response:
        try:
            return await call_next(request)
        except Exception as exc:
            http_exception = self._resolve(exc)
            if http_exception is None:
                self._logger.error("An error occurred", exc_info=exc)
                return JSONResponse(
                    status_code=500,
                    content={"detail": "Internal Server Error"},
                )

            content: dict[str, object] = {"detail": http_exception.detail}
            code = getattr(http_exception, "code", None)
            if code is not None:
                content["code"] = code.value if hasattr(code, "value") else code

            return JSONResponse(
                status_code=http_exception.status_code,
                content=content,
                headers=http_exception.headers,
            )

    def _resolve(self, exc: Exception) -> HTTPException | None:
        for exc_type in type(exc).__mro__:
            if exc_type in self.exception_map:
                response = self.exception_map[exc_type]
                return response(exc) if callable(response) else response
