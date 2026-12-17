from abc import ABC, abstractmethod

from moderator.action.discord import DiscordAction
from moderator.action.twitch import TwitchAction
from moderator.executor.schema import ActionResult


class PlatformActionExecutor[ActionT: (DiscordAction, TwitchAction)](ABC):
    """Performs moderator actions on a platform.

    ``action`` only carries the action's own parameters. Where the action is
    performed (guild, channel, target message, ...) is execution context that
    each implementation receives through its own extra arguments, so the action
    models stay free of platform context.
    """

    @abstractmethod
    async def execute_action(
        self, action: ActionT, *args, **kwargs
    ) -> ActionResult: ...
