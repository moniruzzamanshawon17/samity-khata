"""Settle online payments that never came back. Run every 5-10 minutes, e.g.
as a Render Cron Job:

    python -m scripts.reconcile_payments

For each payment still pending after a couple of minutes it asks the provider
(bKash "query payment"): money taken -> the repayment is recorded (or flagged
for a refund); approved but never executed -> executed now; nobody approved
it for PAYMENT_EXPIRE_MINUTES -> marked expired. Safe to run any time.
"""

import asyncio
import logging
from dataclasses import asdict

from app.db.session import SessionLocal, engine
from app.integrations.payments import get_payment_provider
from app.modules.payments.services import PaymentService


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    try:
        async with SessionLocal() as session:
            result = await PaymentService(session, get_payment_provider()).reconcile()
        print(", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in asdict(result).items()))
    finally:
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
