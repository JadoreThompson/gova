from abc import ABC, abstractmethod

from moderator.event import ModeratorActionProposal
from moderator.service.base import BaseModeratorService
from moderator.enums import ModeratorPlatform
from moderator.service.schema import ChannelMessage


class PlatformAdapter(ABC):
    """Platform-specific bridge between channel messages and moderators."""

    @property
    @abstractmethod
    def platform(self) -> ModeratorPlatform: ...

    @abstractmethod
    async def process_message(
        self, message: ChannelMessage, moderator: BaseModeratorService
    ) -> ModeratorActionProposal | None: ...
