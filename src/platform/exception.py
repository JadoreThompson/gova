from fastapi import status

from core.exception import APIHTTPException, ExceptionHandler
from moderator.enums import ModeratorPlatform
from platform.enums import PlatformErrorCode


def _platform_name(platform: ModeratorPlatform) -> str:
    return {
        ModeratorPlatform.DISCORD: "Discord",
        ModeratorPlatform.TWITCH: "Twitch",
        ModeratorPlatform.YOUTUBE: "YouTube",
    }.get(platform, str(platform).title())


class PlatformNotConnectedException(Exception):
    def __init__(self, platform: ModeratorPlatform):
        self.platform = platform
        super().__init__(f"{_platform_name(platform)} account is not connected")


class PlatformReconnectRequiredException(Exception):
    def __init__(self, platform: ModeratorPlatform):
        self.platform = platform
        super().__init__(
            f"{_platform_name(platform)} connection must be re-authorized"
        )


class PlatformExceptionHandler(ExceptionHandler):
    exceptions = {
        PlatformNotConnectedException: lambda exc: APIHTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
            code=PlatformErrorCode.PLATFORM_NOT_CONNECTED,
        ),
        PlatformReconnectRequiredException: lambda exc: APIHTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            code=PlatformErrorCode.PLATFORM_RECONNECT_REQUIRED,
        ),
    }
