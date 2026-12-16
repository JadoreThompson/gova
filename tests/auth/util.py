import hashlib
import uuid
from dataclasses import dataclass
from urllib.parse import parse_qs, urlparse

from auth.schema import ForgotPasswordRequest, ResetPasswordRequest
from core.email.base import EmailService
from user.schema import UserCreate


@dataclass
class SentEmail:
    recipient: str
    subject: str
    body: str


class FakeEmailService(EmailService):
    def __init__(self) -> None:
        self.sent: list[SentEmail] = []

    async def send_email(self, recipient: str, subject: str, body: str) -> None:
        self.sent.append(
            SentEmail(recipient=recipient, subject=subject, body=body)
        )


def make_create(**overrides) -> UserCreate:
    suffix = uuid.uuid4().hex
    values = {
        "username": f"user-{suffix}",
        "email": f"{suffix}@example.com",
        "password": "password-1",
    }
    values.update(overrides)
    return UserCreate(**values)


def make_forgot_password(email: str) -> ForgotPasswordRequest:
    return ForgotPasswordRequest(email=email)


def make_reset_password(
    password: str = "new-password-1",
    confirm_password: str | None = None,
) -> ResetPasswordRequest:
    return ResetPasswordRequest(
        password=password,
        confirm_password=password
        if confirm_password is None
        else confirm_password,
    )


def extract_reset_token(email: SentEmail) -> str:
    for line in email.body.splitlines():
        candidate = line.strip()
        parsed = urlparse(candidate)
        if parsed.path.endswith("/reset-password"):
            tokens = parse_qs(parsed.query).get("token")
            if tokens:
                return tokens[0]
    raise AssertionError("Reset token not found in email body")


def reset_token_key(token: str) -> str:
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    return f"auth:password_reset:token:{token_hash}"


def reset_user_key(user_id: uuid.UUID) -> str:
    return f"auth:password_reset:user:{user_id}"
