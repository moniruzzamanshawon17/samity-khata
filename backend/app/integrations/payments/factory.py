from app.core.config import get_settings
from app.integrations.payments.base import PaymentError, PaymentProvider
from app.integrations.payments.fake import FakePaymentProvider


def get_payment_provider() -> PaymentProvider:
    settings = get_settings()
    if settings.PAYMENT_PROVIDER == "bkash":
        from app.integrations.payments.bkash import BkashProvider

        if not (settings.BKASH_APP_KEY and settings.BKASH_APP_SECRET and settings.BKASH_USERNAME
                and settings.BKASH_PASSWORD):
            raise PaymentError("bKash is selected but BKASH_* settings are missing")
        return BkashProvider(
            settings.BKASH_BASE_URL,
            settings.BKASH_APP_KEY,
            settings.BKASH_APP_SECRET.get_secret_value(),
            settings.BKASH_USERNAME,
            settings.BKASH_PASSWORD.get_secret_value(),
        )
    return FakePaymentProvider(f"{settings.API_PUBLIC_URL.rstrip('/')}/api/v1/payments/test-checkout")
