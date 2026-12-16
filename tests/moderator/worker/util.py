from unittest.mock import AsyncMock

from moderator.enums import ModeratorPlatform
from moderator.service.manager import ModeratorManagerService
from moderator.worker.worker import ModeratorWorker


def make_worker(
    *,
    host: str = "127.0.0.1",
    port: int = 9100,
    platform: ModeratorPlatform = ModeratorPlatform.DISCORD,
    moderator_manager_service: ModeratorManagerService | None = None,
) -> ModeratorWorker:
    return ModeratorWorker(
        host=host,
        port=port,
        platform=platform,
        moderator_manager_service=moderator_manager_service
        or AsyncMock(spec=ModeratorManagerService),
        pipeline=AsyncMock(),
    )
