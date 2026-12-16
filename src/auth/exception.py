from fastapi import HTTPException, status

from core.exception import ExceptionHandler
from security.jwt.exception import JwtException


class InvalidCredentialsException(Exception):
    def __init__(self):
        super().__init__("Invalid credentials")


class TwitchAuthException(Exception):
    def __init__(self, message: str = "Twitch authentication failed"):
        super().__init__(message)


class AuthExceptionHandler(ExceptionHandler):
    exceptions = {
        InvalidCredentialsException: HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
        ),
        JwtException: HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
        ),
        TwitchAuthException: HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Twitch authentication failed",
        ),
    }
