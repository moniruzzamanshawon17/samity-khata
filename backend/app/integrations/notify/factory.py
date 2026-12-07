from app.core.config import get_settings
from app.integrations.notify.base import EmailSender, SmsSender
from app.integrations.notify.console import ConsoleEmailSender, ConsoleSmsSender


def get_email_sender() -> EmailSender:
    settings = get_settings()
    if settings.EMAIL_BACKEND == "smtp" and settings.SMTP_HOST:
        from app.integrations.notify.smtp import SmtpEmailSender

        password = settings.SMTP_PASSWORD.get_secret_value() if settings.SMTP_PASSWORD else None
        return SmtpEmailSender(
            settings.SMTP_HOST, settings.SMTP_PORT, settings.SMTP_USER, password, settings.EMAIL_FROM
        )
    return ConsoleEmailSender()


def get_sms_sender() -> SmsSender:
    settings = get_settings()
    if settings.SMS_BACKEND == "http" and settings.SMS_API_URL and settings.SMS_API_KEY:
        from app.integrations.notify.sms_http import HttpSmsSender

        return HttpSmsSender(settings.SMS_API_URL, settings.SMS_API_KEY.get_secret_value(), settings.SMS_SENDER_ID)
    return ConsoleSmsSender()
