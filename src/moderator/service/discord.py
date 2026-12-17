import logging
import uuid

import discord

from event.publisher import EventPublisher
from moderator.action.setting import (
    ActionSettings,
    requires_approval,
)
from moderator.agent.discord import evaluate_discord_message
from moderator.conversation.discord import MinifiedDiscordMessage
from moderator.conversation.manager import ConversationManager
from moderator.enums import ModeratorPlatform
from moderator.event import ModeratorActionProposal
from moderator.service.base import BaseModeratorService


class DiscordModeratorService(BaseModeratorService):
    def __init__(
        self,
        id: uuid.UUID,
        conversation_manager: ConversationManager,
        guild_id: int,
        policy: str,
        event_publisher: EventPublisher | None = None,
        batch_window: int = 60,
        action_configs: dict[str, ActionSettings] | None = None,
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

    def set_action_configs(self, action_configs: dict[str, ActionSettings]):
        self._action_configs = action_configs

    def get_policy(self) -> str:
        return self._policy

    async def process_message(
        self, message: discord.Message
    ) -> ModeratorActionProposal | None:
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

        if evaluation.action is None:
            return None

        action = evaluation.action
        target_user_id = getattr(action, "user_id", None)
        return ModeratorActionProposal(
            platform=self.platform,
            action=action,
            message_id=message.id,
            platform_user_id=str(
                target_user_id
                if target_user_id is not None
                else message.author.id
            ),
            context={
                "guild_id": str(message.guild.id),
                "channel_id": str(message.channel.id),
                "author_id": str(message.author.id),
                "author_name": getattr(message.author, "name", None),
                "message_content": message.content,
            },
            reason=evaluation.reason,
            requires_approval=requires_approval(
                action.type, self._action_configs
            ),
        )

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
