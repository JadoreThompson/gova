import logging
import uuid

import discord

from moderator.enums import ModeratorPlatform
from config import KAFKA_MODERATOR_ACTIONS_TOPIC
from core.db.session import get_db_session
from event.publisher import EventPublisher
from moderator.action.base import SYSTEM_REQUESTER
from moderator.action.discord import DiscordAction, DiscordActionType
from moderator.action.setting import ActionSettings, requires_approval
from moderator.agent.discord import evaluate_discord_message
from moderator.service.base import BaseModeratorService
from moderator.conversation.discord import MinifiedDiscordMessage
from moderator.conversation.manager import ConversationManager
from moderator.event import DiscordActionRequestedEvent


class DiscordModeratorService(BaseModeratorService):
    def __init__(
        self,
        id: uuid.UUID,
        conversation_manager: ConversationManager,
        guild_id: int,
        policy: str,
        event_publisher: EventPublisher,
        batch_window: int = 60,
        action_configs: dict[DiscordActionType, ActionSettings] | None = None,
    ):
        """
        Args:
            conversation_manager (ConversationManager): _description_
            guild_id (int): _description_
            policy (str): _description_
            batch_window (int, optional): In seconds, the time window for batching messages. Defaults to 60.
        """
        self._id = id
        self._guild_id = guild_id
        self._conversation_manager = conversation_manager
        self._policy = policy
        self._event_publisher = event_publisher
        self._batch_window = batch_window
        self._action_configs = action_configs or {}
        self._logger = logging.getLogger(f"{self.__class__.__name__}::{self._id}")

    @property
    def id(self) -> uuid.UUID:
        return self._id

    @property
    def platform_community_id(self) -> str:
        return str(self._guild_id)

    @property
    def platform(self):
        return ModeratorPlatform.DISCORD

    def set_policy(self, policy: str):
        self._policy = policy

    def get_policy(self) -> str:
        return self._policy

    async def process_message(self, message: discord.Message):
        if message.guild.id != self._guild_id:
            raise ValueError(
                f"Message {message.id} from guild {message.guild.id} is not from the configured guild {self._guild_id}"
            )

        messages = [
            MinifiedDiscordMessage.from_discord_message(msg)
            for msg in await self._get_message_conversation(message)
        ]
        evaluation = await evaluate_discord_message(
            MinifiedDiscordMessage.from_discord_message(message),
            messages,
            self._policy,
        )

        if evaluation.action is not None:
            await self.request_action(evaluation.action, message)

    async def _get_message_conversation(
        self, message: discord.Message
    ) -> list[discord.Message]:
        max_messages = 200
        recent_limit = 100
        buffer: dict[int, discord.Message] = {}

        def add(candidate: discord.Message) -> bool:
            if candidate.id == message.id or candidate.id in buffer:
                return False
            if len(buffer) >= max_messages:
                return False
            buffer[candidate.id] = candidate
            return True

        async def resolve_parent(
            current: discord.Message,
        ) -> discord.Message | None:
            reference = current.reference
            if reference is None or reference.message_id is None:
                return None

            resolved = reference.resolved
            if isinstance(resolved, discord.Message):
                return resolved

            channel = current.channel
            if reference.channel_id is not None and reference.channel_id != channel.id:
                channel = current.guild.get_channel(reference.channel_id) or channel

            try:
                return await channel.fetch_message(reference.message_id)
            except discord.HTTPException:
                return None

        async def walk_reply_chain(start: discord.Message) -> None:
            current = start
            while len(buffer) < max_messages:
                parent = await resolve_parent(current)
                if parent is None or not add(parent):
                    break
                current = parent

        await walk_reply_chain(message)

        if len(buffer) < max_messages:
            async for recent in message.channel.history(limit=recent_limit):
                if len(buffer) >= max_messages:
                    break
                add(recent)
                await walk_reply_chain(recent)

        return sorted(buffer.values(), key=lambda msg: msg.created_at)

    async def request_action(
        self, action: DiscordAction, message: discord.Message
    ) -> None:
        """Requests execution of ``action`` against ``message``.

        The runtime never performs actions itself: ActionEventConsumer executes
        them, or holds them for approval when the action settings require it.
        """
        event = DiscordActionRequestedEvent(
            moderator_id=self._id,
            action=action,
            guild_id=message.guild.id,
            channel_id=message.channel.id,
            message_id=message.id,
            requester=SYSTEM_REQUESTER,
            requires_approval=requires_approval(action.type, self._action_configs),
        )
        async with get_db_session() as db_sess:
            await self._event_publisher.publish(
                event, KAFKA_MODERATOR_ACTIONS_TOPIC, db_sess
            )
