import logging

from app.integrations.notify.base import EmailMessage, SmsMessage

logger = logging.getLogger("app.notify")

# Everything "sent" by the console senders, newest last. Tests read and clear it.
outbox: list[EmailMessage | SmsMessage] = []


class ConsoleEmailSender:
    async def send(self, message: EmailMessage) -> None:
        outbox.append(message)
        logger.info("EMAIL to=%s subject=%s\n%s", message.to, message.subject, message.body)


class ConsoleSmsSender:
    async def send(self, message: SmsMessage) -> None:
        outbox.append(message)
        logger.info("SMS to=%s\n%s", message.to, message.body)
