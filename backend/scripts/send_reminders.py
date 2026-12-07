"""Send today's SMS reminders for every samity. Run once a day, e.g. as a
Render Cron Job at 09:00 Asia/Dhaka:

    python -m scripts.send_reminders

Safe to run more than once: a reminder that was sent is never sent again.
"""

import asyncio
import logging

from app.db.session import SessionLocal, engine
from app.integrations.notify import get_sms_sender
from app.modules.reminders.services import ReminderService


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    try:
        async with SessionLocal() as session:
            sent, failed = await ReminderService(session).send(get_sms_sender(), samity_id=None)
        print(f"sent {sent} reminder(s), {failed} failed (they will be retried next run)")
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
