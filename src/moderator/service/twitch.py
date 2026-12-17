import asyncio
import logging
import uuid
from collections import deque

import twitchio

from event.publisher import EventPublisher
from moderator.action.setting import (
    ActionSettings,
    requires_approval,
)
from moderator.agent.twitch import evaluate_twitch_message
from moderator.conversation.twitch import MinifiedTwitchMessage
from moderator.enums import ModeratorPlatform
from moderator.event import ModeratorActionProposal
from moderator.service.base import BaseModeratorService


class TwitchModeratorService(BaseModeratorService):
    def __init__(
        self,
        id: uuid.UUID,
        channel_id: str,
        policy: str,
        event_publisher: EventPublisher | None = None,
        bot_id: str | None = None,
        batch_window: int = 60,
        action_configs: dict[str, ActionSettings] | None = None,
        history_limit: int = 200,
    ):
        self._id = id
        self._channel_id = str(channel_id)
        self._policy = policy
        self._bot_id = bot_id
        self._batch_window = batch_window
        self._action_configs = action_configs or {}
        self._history: deque[MinifiedTwitchMessage] = deque(maxlen=history_limit)
        self._lock = asyncio.Lock()
        self._logger = logging.getLogger(f"{self.__class__.__name__}::{self._id}")

    @property
    def id(self) -> uuid.UUID:
        return self._id

    @property
    def platform_community_id(self) -> str:
        return self._channel_id

    @property
    def platform(self) -> ModeratorPlatform:
        return ModeratorPlatform.TWITCH

    def set_policy(self, policy: str):
        self._policy = policy

    def set_action_configs(self, action_configs: dict[str, ActionSettings]):
        self._action_configs = action_configs

    def get_policy(self) -> str:
        return self._policy

    async def process_message(
        self, message: twitchio.ChatMessage
    ) -> ModeratorActionProposal | None:
        if self._bot_id and str(message.chatter.id) == str(self._bot_id):
            return None

        async with self._lock:
            if str(message.broadcaster.id) != self._channel_id:
                raise ValueError(
                    f"Message {message.id} from channel {message.broadcaster.id} "
                    f"is not from the configured channel {self._channel_id}"
                )
            messages = list(self._history)
            target = MinifiedTwitchMessage.from_twitch_message(message)
            self._history.append(target)

        evaluation = await evaluate_twitch_message(
            target,
            messages,
            self._policy,
        )

        if evaluation.action is None:
            return None

        action = evaluation.action
        target_user_id = getattr(action, "user_id", None)
        reply = getattr(message, "reply", None)
        return ModeratorActionProposal(
            platform=self.platform,
            action=action,
            message_id=str(message.id),
            platform_user_id=str(
                target_user_id
                if target_user_id is not None
                else message.chatter.id
            ),
            context={
                "broadcaster_id": str(message.broadcaster.id),
                "broadcaster_login": getattr(message.broadcaster, "name", None),
                "chatter_id": str(message.chatter.id),
                "chatter_login": getattr(message.chatter, "name", None),
                "author_name": getattr(message.chatter, "display_name", None)
                or getattr(message.chatter, "name", None),
                "message_content": message.text,
                "reply_to_message_id": (
                    str(reply.parent_message_id) if reply is not None else None
                ),
            },
            reason=evaluation.reason,
            requires_approval=requires_approval(
                action.type, self._action_configs
            ),
        )
