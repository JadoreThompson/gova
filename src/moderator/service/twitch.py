import asyncio
import logging
import uuid
from collections import deque

import twitchio

from config import KAFKA_MODERATOR_ACTIONS_TOPIC
from core.db.session import get_db_session
from event.publisher import EventPublisher
from moderator.action.base import SYSTEM_REQUESTER
from moderator.action.setting import ActionSettings, requires_approval
from moderator.action.twitch import TwitchAction, TwitchActionType
from moderator.agent.twitch import evaluate_twitch_message
from moderator.service.base import BaseModeratorService
from moderator.conversation.twitch import MinifiedTwitchMessage
from moderator.enums import ModeratorPlatform
from moderator.event import TwitchActionRequestedEvent


class TwitchModeratorService(BaseModeratorService):
    def __init__(
        self,
        id: uuid.UUID,
        channel_id: str,
        policy: str,
        event_publisher: EventPublisher,
        bot_id: str | None = None,
        batch_window: int = 60,
        action_configs: dict[TwitchActionType, ActionSettings] | None = None,
        history_limit: int = 200,
    ):
        self._id = id
        self._channel_id = str(channel_id)
        self._policy = policy
        self._event_publisher = event_publisher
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

    def get_policy(self) -> str:
        return self._policy

    async def process_message(self, message: twitchio.ChatMessage):
        if self._bot_id and str(message.chatter.id) == str(self._bot_id):
            return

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

        if evaluation.action is not None:
            await self.request_action(evaluation.action, message)

    async def request_action(
        self, action: TwitchAction, message: twitchio.ChatMessage
    ) -> None:
        """Requests execution of ``action`` against ``message``.

        The runtime never performs actions itself: ActionEventConsumer executes
        them, or holds them for approval when the action settings require it.
        """
        event = TwitchActionRequestedEvent(
            moderator_id=self._id,
            action=action,
            broadcaster_id=str(message.broadcaster.id),
            message_id=str(message.id),
            requester=SYSTEM_REQUESTER,
            requires_approval=requires_approval(action.type, self._action_configs),
        )
        async with get_db_session() as db_sess:
            await self._event_publisher.publish(
                event, KAFKA_MODERATOR_ACTIONS_TOPIC, db_sess
            )
