from abc import ABC, abstractmethod
from typing import Any

from moderator.action.execution import ActionExecutionResult
from moderator.enums import ModeratorPlatform


class PlatformActionExecutor(ABC):
    """Executes moderation actions against a platform."""

    @property
    @abstractmethod
    def platform(self) -> ModeratorPlatform: ...

    @abstractmethod
    async def execute_action(
        self,
        action: Any,
        context: dict[str, Any],
        platform_user_id: str | None,
    ) -> ActionExecutionResult: ...
