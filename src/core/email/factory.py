from config import EMAIL_BACKEND
from core.email.base import EmailService
from core.email.brevo import BrevoEmailService
from core.email.smtp import SmtpEmailService


def create_email_service() -> EmailService:
    if EMAIL_BACKEND == "smtp":
        return SmtpEmailService()
    if EMAIL_BACKEND == "brevo":
        return BrevoEmailService()
    raise ValueError(f"Unsupported EMAIL_BACKEND: {EMAIL_BACKEND!r}")
