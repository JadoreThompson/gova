import aiohttp

from config import (
    BREVO_API_KEY,
    BREVO_API_URL,
    EMAIL_FROM_ADDRESS,
    EMAIL_FROM_NAME,
)
from core.email.base import EmailService
from core.email.exception import EmailDeliveryException


class BrevoEmailService(EmailService):
    def __init__(
        self,
        api_key: str = BREVO_API_KEY,
        sender_email: str = EMAIL_FROM_ADDRESS,
        sender_name: str = EMAIL_FROM_NAME,
        api_url: str = BREVO_API_URL,
        client: aiohttp.ClientSession | None = None,
    ) -> None:
        self._api_key = api_key
        self._sender_email = sender_email
        self._sender_name = sender_name
        self._api_url = api_url
        self._client = client

    async def send_email(self, recipient: str, subject: str, body: str) -> None:
        payload = {
            "sender": {
                "name": self._sender_name,
                "email": self._sender_email,
            },
            "to": [{"email": recipient}],
            "subject": subject,
            "textContent": body,
        }
        headers = {
            "accept": "application/json",
            "content-type": "application/json",
            "api-key": self._api_key,
        }

        client = self._client
        owns_client = client is None
        if client is None:
            timeout = aiohttp.ClientTimeout(total=10)
            client = aiohttp.ClientSession(timeout=timeout)

        try:
            async with client.post(
                self._api_url, json=payload, headers=headers
            ) as response:
                if response.status >= 400:
                    raise EmailDeliveryException()
        except (aiohttp.ClientError, TimeoutError) as exc:
            raise EmailDeliveryException() from exc
        finally:
            if owns_client:
                await client.close()
