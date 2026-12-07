import asyncio
import smtplib
from email.message import EmailMessage as MimeMessage

from app.integrations.notify.base import EmailMessage, NotifyError


class SmtpEmailSender:
    def __init__(self, host: str, port: int, user: str | None, password: str | None, sender: str) -> None:
        self.host, self.port, self.user, self.password, self.sender = host, port, user, password, sender

    async def send(self, message: EmailMessage) -> None:
        mime = MimeMessage()
        mime["From"], mime["To"], mime["Subject"] = self.sender, message.to, message.subject
        mime.set_content(message.body)
        # smtplib blocks, so run it in a worker thread instead of stalling the event loop.
        try:
            await asyncio.to_thread(self._send_blocking, mime)
        except (OSError, smtplib.SMTPException) as exc:
            raise NotifyError(f"SMTP send failed: {exc}") from exc

    def _send_blocking(self, mime: MimeMessage) -> None:
        with smtplib.SMTP(self.host, self.port, timeout=15) as smtp:
            smtp.starttls()
            if self.user and self.password:
                smtp.login(self.user, self.password)
            smtp.send_message(mime)
