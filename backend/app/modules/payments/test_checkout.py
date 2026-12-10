"""Test checkout page for PAYMENT_PROVIDER=fake.

Walks the member through the same steps as bKash (wallet number -> OTP ->
PIN -> back to the app) so the payment flow can be tried and demoed without
merchant credentials. Plain server-rendered HTML, no JavaScript. It is clearly
labelled as a test and returns 404 unless the fake provider is selected.
"""

import re
from html import escape
from typing import Annotated, Literal
from urllib.parse import urlsplit

from fastapi import APIRouter, Form, status
from fastapi.responses import HTMLResponse, RedirectResponse

from app.core.config import get_settings
from app.core.exceptions import NotFoundError
from app.integrations.payments.fake import (
    MAX_PIN_TRIES,
    NO_BALANCE_WALLET,
    TEST_OTP,
    TEST_PIN,
    FakePayment,
    get_fake_payment,
    outcome_url,
)

router = APIRouter(prefix="/payments/test-checkout", include_in_schema=False)

WALLET = re.compile(r"^01[3-9]\d{8}$")
Step = Literal["wallet", "otp", "pin"]


def _payment(payment_id: str) -> FakePayment:
    payment = get_fake_payment(payment_id) if get_settings().PAYMENT_PROVIDER == "fake" else None
    if payment is None or payment.approved:
        raise NotFoundError("This test payment is finished or unknown")
    return payment


@router.get("/{payment_id}", response_class=HTMLResponse)
async def checkout_page(payment_id: str) -> HTMLResponse:
    return _page(payment_id, _payment(payment_id), "wallet")


@router.post("/{payment_id}", response_model=None)
async def checkout_step(
    payment_id: str,
    action: Annotated[Literal["next", "cancel"], Form()] = "next",
    step: Annotated[Step, Form()] = "wallet",
    wallet: Annotated[str, Form(max_length=20)] = "",
    otp: Annotated[str, Form(max_length=10)] = "",
    pin: Annotated[str, Form(max_length=10)] = "",
) -> HTMLResponse | RedirectResponse:
    payment = _payment(payment_id)

    def back(result: str) -> RedirectResponse:
        return RedirectResponse(outcome_url(payment, payment_id, result), status_code=status.HTTP_303_SEE_OTHER)

    if action == "cancel":
        return back("cancel")

    # Every step re-checks the earlier ones, so a hand-made POST can't skip ahead.
    wallet = wallet.strip()
    if not WALLET.match(wallet):
        return _page(payment_id, payment, "wallet", wallet=wallet,
                     error="Enter an 11-digit wallet number starting with 01.")
    if step == "wallet":
        return _page(payment_id, payment, "otp", wallet=wallet)
    if otp.strip() != TEST_OTP:
        return _page(payment_id, payment, "otp", wallet=wallet, error="Wrong verification code.")
    if step == "otp":
        return _page(payment_id, payment, "pin", wallet=wallet, otp=otp)

    if pin.strip() != TEST_PIN:
        payment.pin_tries += 1
        if payment.pin_tries >= MAX_PIN_TRIES:
            return back("failure")
        left = MAX_PIN_TRIES - payment.pin_tries
        return _page(payment_id, payment, "pin", wallet=wallet, otp=otp,
                     error=f"Wrong PIN. {left} {'try' if left == 1 else 'tries'} left.")
    if wallet == NO_BALANCE_WALLET:
        return back("failure")  # insufficient balance

    payment.approved, payment.wallet = True, wallet
    return back("success")


def _page(payment_id: str, payment: FakePayment, step: Step, *, wallet: str = "", otp: str = "",
          error: str | None = None) -> HTMLResponse:
    amount = f"Tk {payment.amount_paisa / 100:,.2f}"
    action = f"/api/v1/payments/test-checkout/{escape(payment_id)}"
    hidden = (f'<input type="hidden" name="wallet" value="{escape(wallet)}">' if step != "wallet" else "") + (
        f'<input type="hidden" name="otp" value="{escape(otp)}">' if step == "pin" else ""
    )
    masked = f"{wallet[:3]}****{wallet[-4:]}" if len(wallet) == 11 else ""
    field = {
        "wallet": ("Your wallet number", "wallet", "tel", "01XXXXXXXXX", 11, wallet),
        "otp": (f"Verification code sent to {masked}", "otp", "text", "6-digit code", 6, ""),
        "pin": (f"PIN for {masked}", "pin", "password", "Wallet PIN", 5, ""),
    }[step]
    label, name, kind, placeholder, length, value = field
    err = f'<p class="err" role="alert">{escape(error)}</p>' if error else ""
    button = "Confirm" if step == "pin" else "Proceed"
    n = ("wallet", "otp", "pin").index(step) + 1
    bars = "".join('<i class="on"></i>' if i < n else "<i></i>" for i in range(3))
    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>Test checkout · {amount}</title>
<style>
  body{{margin:0;font:15px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif;background:#f3f4f6;color:#1f2937}}
  .wrap{{max-width:380px;margin:0 auto;padding:16px}}
  .test{{background:#fef3c7;color:#78350f;border-radius:8px;padding:8px 12px;font-size:13px;margin-bottom:12px}}
  .card{{background:#fff;border-radius:12px;box-shadow:0 1px 3px rgba(0,0,0,.12);overflow:hidden}}
  .head{{background:#c2185b;color:#fff;padding:16px 18px}}
  .head small{{opacity:.85;display:block}} .head b{{font-size:26px}}
  .meta{{display:flex;justify-content:space-between;font-size:13px;color:#6b7280;padding:10px 18px;border-bottom:1px solid #eee}}
  form{{padding:18px}} label{{display:block;font-weight:600;margin-bottom:6px}}
  input[type=tel],input[type=text],input[type=password]{{width:100%;box-sizing:border-box;font-size:20px;letter-spacing:2px;
    padding:10px 12px;border:1px solid #d1d5db;border-radius:8px;text-align:center}}
  input:focus{{outline:2px solid #c2185b;border-color:transparent}}
  .err{{color:#b91c1c;margin:8px 0 0;font-size:14px}}
  .row{{display:flex;gap:10px;margin-top:18px}}
  button{{flex:1;font-size:16px;padding:11px;border-radius:8px;border:0;cursor:pointer;font-weight:600}}
  .go{{background:#c2185b;color:#fff}} .no{{background:#e5e7eb;color:#374151}}
  .hint{{font-size:13px;color:#6b7280;margin-top:14px;line-height:1.6}}
  code{{background:#f3f4f6;padding:1px 5px;border-radius:4px}}
  .steps{{display:flex;gap:6px;margin-bottom:14px}}
  .steps i{{flex:1;height:4px;border-radius:2px;background:#e5e7eb}} .steps i.on{{background:#c2185b}}
</style></head>
<body><div class="wrap">
  <div class="test"><b>Test payment</b> &middot; simulates the bKash checkout. No real money moves.</div>
  <div class="card">
    <div class="head"><small>Samity Khata &middot; loan instalment</small><b>{amount}</b></div>
    <div class="meta"><span>Invoice {escape(payment.invoice)}</span><span>Step {n} of 3</span></div>
    <form method="post" action="{action}" autocomplete="off">
      <div class="steps">{bars}</div>
      <input type="hidden" name="step" value="{step}">{hidden}
      <label for="f">{escape(label)}</label>
      <input id="f" name="{name}" type="{kind}" inputmode="numeric" maxlength="{length}" placeholder="{placeholder}"
             value="{escape(value)}" autofocus>
      {err}
      <div class="row">
        <button class="no" type="submit" name="action" value="cancel" formnovalidate>Cancel</button>
        <button class="go" type="submit" name="action" value="next">{button}</button>
      </div>
      <div class="hint">Test values: any wallet like <code>01712345678</code>, code <code>{TEST_OTP}</code>,
        PIN <code>{TEST_PIN}</code>.<br>Wallet <code>{NO_BALANCE_WALLET}</code> fails with insufficient balance;
        {MAX_PIN_TRIES} wrong PINs fail the payment.</div>
    </form>
  </div>
</div></body></html>"""
    settings = get_settings()
    # Inline CSS only, no scripts; the form may post here and redirect on to the app.
    csp = ("default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; frame-ancestors 'none'; "
           f"form-action 'self' {_origin(settings.API_PUBLIC_URL)} {_origin(settings.FRONTEND_URL)}")
    return HTMLResponse(html, headers={"Cache-Control": "no-store", "Content-Security-Policy": csp})


def _origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"
