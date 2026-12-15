import json
from typing import Any

import aiohttp


class FakeResponse:
    def __init__(
        self,
        status: int = 200,
        *,
        json_data: Any | None = None,
        text_data: str | None = None,
    ) -> None:
        self.status = status
        self._json_data = json_data
        self._text_data = text_data

    async def json(self):
        if self._json_data is None:
            raise ValueError("No JSON payload")
        return self._json_data

    async def text(self) -> str:
        if self._text_data is not None:
            return self._text_data
        return json.dumps(self._json_data)

    def raise_for_status(self) -> None:
        if self.status >= 400:
            raise aiohttp.ClientError(f"HTTP {self.status}")


class _RequestContext:
    def __init__(self, response: FakeResponse) -> None:
        self._response = response

    async def __aenter__(self) -> FakeResponse:
        return self._response

    async def __aexit__(self, *_args) -> bool:
        return False


class FakeSession:
    """Minimal aiohttp.ClientSession stand-in for service tests."""

    def __init__(self, handler) -> None:
        self._handler = handler

    def _request(self, method: str, url: str, **kwargs) -> _RequestContext:
        return _RequestContext(self._handler(method, str(url), kwargs))

    def get(self, url: str, **kwargs) -> _RequestContext:
        return self._request("GET", url, **kwargs)

    def post(self, url: str, **kwargs) -> _RequestContext:
        return self._request("POST", url, **kwargs)

    def delete(self, url: str, **kwargs) -> _RequestContext:
        return self._request("DELETE", url, **kwargs)
