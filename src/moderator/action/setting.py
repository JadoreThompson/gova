from collections.abc import Mapping

from pydantic import BaseModel


class ActionSettings(BaseModel):
    """
    Settings for actions in the moderator system.
    """

    requires_approval: bool


def requires_approval(
    action_type: str, action_configs: Mapping[str, ActionSettings]
) -> bool:
    """Whether an action of ``action_type`` must be approved before it runs.

    With no configuration every action may run. Once actions are configured,
    unlisted action types are held for approval rather than run unchecked.
    """
    if not action_configs:
        return False
    settings = action_configs.get(action_type)
    return settings is None or settings.requires_approval
