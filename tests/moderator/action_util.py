import uuid

from core.db.session import get_db_session
from moderator.action.enums import ActionStatus
from moderator.action.model import ModeratorAction


def make_action_values(
    moderator_id: uuid.UUID,
    *,
    action_type: str = "reply",
    status: ActionStatus = ActionStatus.AWAITING_APPROVAL,
    platform: str = "discord",
    platform_user_id: str | None = "author-1",
    message_id: str | None = "message-1",
    action_params: dict | None = None,
    context: dict | None = None,
) -> dict:
    return {
        "id": uuid.uuid4(),
        "moderator_id": moderator_id,
        "platform": platform,
        "platform_user_id": platform_user_id,
        "message_id": message_id,
        "action_type": action_type,
        "action_params": action_params
        or {"type": "reply", "content": "Be nice.", "reply_to": 1},
        "context": context or {"guild_id": "1", "channel_id": "2"},
        "status": status.value,
        "reason": "Violated policy",
    }


async def create_action(moderator_id: uuid.UUID, **overrides) -> uuid.UUID:
    values = make_action_values(moderator_id, **overrides)
    async with get_db_session() as db_sess:
        action = ModeratorAction(**values)
        db_sess.add(action)
        await db_sess.flush()
        action_id = action.id
    return action_id
