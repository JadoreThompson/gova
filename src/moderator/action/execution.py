from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ActionExecutionResult:
    performed: bool
    already_performed: bool = False
    details: dict[str, Any] = field(default_factory=dict)


class ActionExecutionError(Exception):
    """Raised when a platform action cannot be completed."""

    def __init__(self, message: str, *, retryable: bool = True) -> None:
        super().__init__(message)
        self.retryable = retryable
