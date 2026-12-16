import aiohttp
import pytest

from core.email.base import EmailService
from core.email.brevo import BrevoEmailService
from core.email.exception import EmailDeliveryException
from tests.twitch.aiohttp_fake import FakeResponse, FakeSession


def test_email_service_is_abstract():
    with pytest.raises(TypeError):
        EmailService()


@pytest.mark.asyncio(loop_scope="session")
async def test_brevo_send_email_posts_request():
    captured: dict[str, object] = {}

    def handler(method, url, kwargs):
        captured["method"] = method
        captured["url"] = url
        captured["headers"] = kwargs["headers"]
        captured["body"] = kwargs["json"]
        return FakeResponse(201, json_data={"messageId": "message-1"})

    service = BrevoEmailService(
        api_key="test-api-key",
        sender_email="sender@example.com",
        sender_name="Gova",
        api_url="https://api.brevo.test/v3/smtp/email",
        client=FakeSession(handler),
    )
    await service.send_email(
        "recipient@example.com",
        "Reset your password",
        "Click the link to reset your password.",
    )

    assert captured["method"] == "POST"
    assert captured["url"] == "https://api.brevo.test/v3/smtp/email"
    assert captured["headers"]["api-key"] == "test-api-key"
    assert captured["body"] == {
        "sender": {"name": "Gova", "email": "sender@example.com"},
        "to": [{"email": "recipient@example.com"}],
        "subject": "Reset your password",
        "textContent": "Click the link to reset your password.",
    }


@pytest.mark.asyncio(loop_scope="session")
async def test_brevo_send_email_raises_on_error_response():
    def handler(method, url, kwargs):
        return FakeResponse(401, json_data={"message": "Invalid key"})

    service = BrevoEmailService(
        api_key="bad-key",
        client=FakeSession(handler),
    )

    with pytest.raises(EmailDeliveryException):
        await service.send_email(
            "recipient@example.com", "Subject", "Body"
        )


@pytest.mark.asyncio(loop_scope="session")
async def test_brevo_send_email_raises_on_network_error():
    def handler(method, url, kwargs):
        raise aiohttp.ClientError("network error")

    service = BrevoEmailService(client=FakeSession(handler))

    with pytest.raises(EmailDeliveryException):
        await service.send_email(
            "recipient@example.com", "Subject", "Body"
        )
