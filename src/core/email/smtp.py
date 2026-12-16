from collections.abc import Awaitable, Callable
from email.message import EmailMessage
from email.utils import formataddr
from typing import Any

import aiosmtplib

from config import (
    EMAIL_FROM_ADDRESS,
    EMAIL_FROM_NAME,
    SMTP_HOST,
    SMTP_PASSWORD,
    SMTP_PORT,
    SMTP_START_TLS,
    SMTP_TIMEOUT_SECS,
    SMTP_USERNAME,
)
from core.email.base import EmailService
from core.email.exception import EmailDeliveryException

EmailSender = Callable[..., Awaitable[Any]]


class SmtpEmailService(EmailService):
    """Sends email through an SMTP server."""

    def __init__(
        self,
        host: str = SMTP_HOST,
        port: int = SMTP_PORT,
        username: str = SMTP_USERNAME,
        password: str = SMTP_PASSWORD,
        sender_email: str = EMAIL_FROM_ADDRESS,
        sender_name: str = EMAIL_FROM_NAME,
        start_tls: bool = SMTP_START_TLS,
        timeout: float = SMTP_TIMEOUT_SECS,
        send: EmailSender | None = None,
    ) -> None:
        self._host = host
        self._port = port
        self._username = username
        self._password = password
        self._sender_email = sender_email
        self._sender_name = sender_name
        self._start_tls = start_tls
        self._timeout = timeout
        self._send = send

    async def send_email(self, recipient: str, subject: str, body: str) -> None:
        message = EmailMessage()
        message["From"] = formataddr((self._sender_name, self._sender_email))
        message["To"] = recipient
        message["Subject"] = subject
        message.set_content(body)

        send = self._send or aiosmtplib.send
        try:
            await send(
                message,
                hostname=self._host,
                port=self._port,
                username=self._username or None,
                password=self._password or None,
                start_tls=self._start_tls,
                timeout=self._timeout,
            )
        except (aiosmtplib.SMTPException, OSError, TimeoutError) as exc:
            raise EmailDeliveryException() from exc
