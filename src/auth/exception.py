from fastapi import HTTPException, status

from auth.enums import AuthErrorCode
from core.exception import APIHTTPException, ExceptionHandler
from security.jwt.exception import JwtException


class InvalidCredentialsException(Exception):
    def __init__(self):
        super().__init__("Invalid credentials")


class InvalidPasswordResetTokenException(Exception):
    def __init__(self, message: str = "Invalid or expired password reset token"):
        super().__init__(message)


class PasswordMismatchException(Exception):
    def __init__(self):
        super().__init__("Passwords do not match")


class EmailNotVerifiedException(Exception):
    def __init__(self):
        super().__init__("Email not verified")


class InvalidVerificationCodeException(Exception):
    def __init__(self, message: str = "Invalid or expired verification code"):
        super().__init__(message)


class TwitchAuthException(Exception):
    def __init__(self, message: str = "Twitch authentication failed"):
        super().__init__(message)


class DiscordAuthException(Exception):
    def __init__(self, message: str = "Discord authentication failed"):
        super().__init__(message)


DiscordOAuthException = DiscordAuthException


class DiscordMissingScopesException(DiscordAuthException):
    def __init__(self, missing_scopes: list[str] | tuple[str, ...]):
        self.missing_scopes = tuple(missing_scopes)
        super().__init__(
            "Missing required Discord OAuth scopes: "
            + ", ".join(self.missing_scopes)
        )


MissingDiscordScopesException = DiscordMissingScopesException


class AuthExceptionHandler(ExceptionHandler):
    exceptions = {
        InvalidCredentialsException: HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
        ),
        InvalidPasswordResetTokenException: HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired password reset token",
        ),
        PasswordMismatchException: HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Passwords do not match",
        ),
        EmailNotVerifiedException: APIHTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Email not verified",
            code=AuthErrorCode.EMAIL_NOT_VERIFIED,
        ),
        InvalidVerificationCodeException: HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired verification code",
        ),
        JwtException: HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
        ),
        TwitchAuthException: HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Twitch authentication failed",
        ),
        DiscordAuthException: lambda exc: APIHTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ),
        DiscordMissingScopesException: lambda exc: APIHTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ),
    }
