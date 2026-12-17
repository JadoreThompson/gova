from abc import ABC, abstractmethod

from moderator.action.discord import DiscordAction
from moderator.action.twitch import TwitchAction
from moderator.executor.schema import ActionResult


class PlatformActionExecutor[ActionT: (DiscordAction, TwitchAction)](ABC):
    @abstractmethod
    async def execute_action(self, action: ActionT) -> ActionResult: ...
