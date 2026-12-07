"""Outgoing email and SMS, behind small interfaces so the rest of the app
doesn't care which provider is configured.

- console (default): writes the message to the log and keeps it in
  `outbox`, which is what development and the tests use.
- smtp / http: real delivery, chosen with EMAIL_BACKEND / SMS_BACKEND.
"""

from app.integrations.notify.base import EmailMessage, EmailSender, NotifyError, SmsMessage, SmsSender
from app.integrations.notify.console import ConsoleEmailSender, ConsoleSmsSender, outbox
from app.integrations.notify.factory import get_email_sender, get_sms_sender

__all__ = [
    "ConsoleEmailSender",
    "ConsoleSmsSender",
    "EmailMessage",
    "EmailSender",
    "NotifyError",
    "SmsMessage",
    "SmsSender",
    "get_email_sender",
    "get_sms_sender",
    "outbox",
]
