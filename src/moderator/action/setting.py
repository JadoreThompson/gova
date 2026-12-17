from typing import Any

from pydantic import BaseModel, ValidationError


class ActionSettings(BaseModel):
    """
    Settings for actions in the moderator system.
    """

    requires_approval: bool


def parse_action_configs(
    raw: dict[Any, Any] | None,
) -> dict[str, ActionSettings]:
    configs: dict[str, ActionSettings] = {}
    for key, value in (raw or {}).items():
        normalized_key = str(getattr(key, "value", key))
        try:
            configs[normalized_key] = ActionSettings.model_validate(value)
        except ValidationError:
            # An invalid config is unsafe; leave it out so the safe default
            # (requires_approval=True) applies.
            continue
    return configs


def requires_approval(
    action_type: Any,
    configs: dict[Any, Any] | None,
) -> bool:
    value = str(getattr(action_type, "value", action_type))
    settings: Any = None
    for key, candidate in (configs or {}).items():
        if str(getattr(key, "value", key)) == value:
            settings = candidate
            break
    if settings is None:
        return True
    if isinstance(settings, ActionSettings):
        return settings.requires_approval
    if isinstance(settings, dict):
        try:
            return ActionSettings.model_validate(settings).requires_approval
        except ValidationError:
            return True
    return bool(getattr(settings, "requires_approval", True))
