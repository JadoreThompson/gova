from typing import Any

from pydantic import BaseModel, ValidationError


class ActionSettings(BaseModel):
    """
    Settings for actions in the moderator system.
    """

    requires_approval: bool


def parse_action_configs(
    raw: dict[str, dict] | None,
) -> dict[str, ActionSettings]:
    configs: dict[str, ActionSettings] = {}
    for key, value in (raw or {}).items():
        try:
            configs[str(key)] = ActionSettings.model_validate(value)
        except ValidationError:
            # An invalid config is unsafe; leave it out so the safe default
            # (requires_approval=True) applies.
            continue
    return configs


def requires_approval(
    action_type: Any,
    configs: dict[str, ActionSettings] | None,
) -> bool:
    value = getattr(action_type, "value", action_type)
    settings = (configs or {}).get(str(value))
    if settings is None:
        return True
    return settings.requires_approval
