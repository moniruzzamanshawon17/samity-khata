from dataclasses import dataclass
from typing import Protocol


class NotifyError(RuntimeError):
    """The message could not be handed to the provider."""


@dataclass(frozen=True)
class EmailMessage:
    to: str
    subject: str
    body: str


@dataclass(frozen=True)
class SmsMessage:
    to: str  # Bangladeshi mobile number, e.g. 01712345678
    body: str


class EmailSender(Protocol):
    async def send(self, message: EmailMessage) -> None: ...


class SmsSender(Protocol):
    async def send(self, message: SmsMessage) -> None: ...
