import pytest

from moderator.action.setting import ActionSettings, requires_approval


@pytest.mark.parametrize(
    ("configs", "expected"),
    [
        ({}, False),
        ({"kick": ActionSettings(requires_approval=False)}, False),
        ({"kick": ActionSettings(requires_approval=True)}, True),
        ({"reply": ActionSettings(requires_approval=False)}, True),
    ],
)
def test_requires_approval(configs, expected):
    assert requires_approval("kick", configs) is expected
