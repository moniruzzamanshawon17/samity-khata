import httpx

from app.integrations.notify.base import NotifyError, SmsMessage


class HttpSmsSender:
    """A generic HTTP SMS gateway, as most Bangladeshi providers offer
    (BulkSMSBD, SSL Wireless, Alpha SMS...): one POST with the key, sender id,
    number and text. Adjust the field names in `payload` to your provider."""

    def __init__(self, url: str, api_key: str, sender_id: str | None) -> None:
        self.url, self.api_key, self.sender_id = url, api_key, sender_id

    def payload(self, message: SmsMessage) -> dict[str, str]:
        data = {"api_key": self.api_key, "number": message.to, "message": message.body}
        if self.sender_id:
            data["senderid"] = self.sender_id
        return data

    async def send(self, message: SmsMessage) -> None:
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                response = await client.post(self.url, data=self.payload(message))
                response.raise_for_status()
        except httpx.HTTPError as exc:
            raise NotifyError(f"SMS gateway failed: {exc}") from exc
