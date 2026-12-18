import uuid

from core.db.session import get_db_session
from event.publisher import AIOKafkaEventPublisher
from moderator.action.base import SYSTEM_REQUESTER
from moderator.action.discord import (
    DiscordKickAction,
    DiscordReplyAction,
    DiscordTimeoutAction,
)
from moderator.action.twitch import TwitchBanAction
from moderator.enums import ModeratorActionStatus
from moderator.event import DiscordActionRequestedEvent, TwitchActionRequestedEvent
from moderator.model import ModeratorAction
from moderator.service.action import ModeratorActionService
from moderator.service.audit import ModeratorActionAuditService

from ..util import make_moderator

GUILD_ID = 111
CHANNEL_ID = 222
MESSAGE_ID = 333
USER_ID = 444
BROADCASTER_ID = "b-111"
TWITCH_MESSAGE_ID = "msg-1"
TWITCH_USER_ID = "u-444"

DISCORD_ACTIONS = {
    "reply": lambda: DiscordReplyAction(content="Please keep it civil."),
    "kick": lambda: DiscordKickAction(user_id=USER_ID),
    "timeout": lambda: DiscordTimeoutAction(user_id=USER_ID, duration=600),
}


def make_discord_event(
    moderator_id: uuid.UUID, action=None, **overrides
) -> DiscordActionRequestedEvent:
    values = {
        "moderator_id": moderator_id,
        "action": action or DiscordKickAction(user_id=USER_ID),
        "guild_id": GUILD_ID,
        "channel_id": CHANNEL_ID,
        "message_id": MESSAGE_ID,
        "requester": SYSTEM_REQUESTER,
    }
    values.update(overrides)
    return DiscordActionRequestedEvent(**values)


def make_twitch_event(
    moderator_id: uuid.UUID, action=None, **overrides
) -> TwitchActionRequestedEvent:
    values = {
        "moderator_id": moderator_id,
        "action": action or TwitchBanAction(user_id=TWITCH_USER_ID, reason="spam"),
        "broadcaster_id": BROADCASTER_ID,
        "message_id": TWITCH_MESSAGE_ID,
        "requester": SYSTEM_REQUESTER,
    }
    values.update(overrides)
    return TwitchActionRequestedEvent(**values)


def make_action_service(moderator_service, event_publisher=None) -> ModeratorActionService:
    return ModeratorActionService(
        moderator_service,
        ModeratorActionAuditService(),
        event_publisher or AIOKafkaEventPublisher(),
    )


def make_audit_service() -> ModeratorActionAuditService:
    return ModeratorActionAuditService()


async def make_platform_moderator(moderator_service, user_id, platform):
    return await make_moderator(moderator_service, user_id, platform=platform)


async def persist_events(action_service, *events) -> None:
    async with get_db_session() as db_sess:
        await action_service.create_many(list(events), db_sess)


async def set_status(action_id: uuid.UUID, status: ModeratorActionStatus) -> None:
    async with get_db_session() as db_sess:
        action = await db_sess.get(ModeratorAction, action_id)
        action.status = status


async def set_created_at(action_id: uuid.UUID, created_at) -> None:
    async with get_db_session() as db_sess:
        action = await db_sess.get(ModeratorAction, action_id)
        action.created_at = created_at


async def get_row(action_id: uuid.UUID) -> ModeratorAction | None:
    async with get_db_session() as db_sess:
        return await db_sess.get(ModeratorAction, action_id)


