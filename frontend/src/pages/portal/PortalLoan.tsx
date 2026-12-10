import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Alert, ErrorState, Loading } from "../../components/ui";
import { useMyAccount } from "../../components/PortalShell";
import { api, errorText } from "../../lib/api";
import { useI18n } from "../../lib/i18n";
import { dateLabel, num, taka } from "../../lib/format";
import { displayStates, paidCount } from "../../lib/loan";
import type { LoanSchedule, PaymentStarted } from "../../lib/types";
import { useAsync } from "../../lib/useAsync";
import { NotLinked, PortalHeader } from "./PortalHome";

export function PortalLoan() {
  const { t, locale } = useI18n();
  const acct = useMyAccount();
  const loan = acct.data?.loan ?? null;
  const sched = useAsync(async () => (loan ? api.get<LoanSchedule>(`/loans/${loan.id}/schedule`) : null), [loan?.id]);
  const [params, setParams] = useSearchParams();
  const result = params.get("payment"); // set when bKash sends the member back here
  const [paying, setPaying] = useState(false);
  const [payError, setPayError] = useState<string | null>(null);

  async function payOnline() {
    if (!loan) return;
    setPaying(true);
    setPayError(null);
    try {
      const started = await api.post<PaymentStarted>("/payments/intents", { loan_id: loan.id });
      // Approve with the bKash wallet PIN; bKash then sends the browser back to this page.
      window.location.assign(started.redirect_url);
    } catch (e) {
      setPayError(errorText(e));
      setPaying(false);
    }
  }

  const sub = loan ? `#${loan.id} · ${num(loan.term_months, locale)} ${locale.startsWith("bn") ? "মাস · ১২% (ক্রমহ্রাসমান)" : "months · 12% reducing"}` : undefined;

  return (
    <>
      <PortalHeader title={t("My loan")} sub={sub} flat />
      <div className="p-body">
        {result && (
          <div className="mb">
            <Alert kind={result === "success" ? "ok" : "warn"}>
              {result === "success"
                ? t("Payment received. Thank you! It is now on your loan.")
                : result === "cancelled"
                  ? t("Payment cancelled. Nothing was taken from your account.")
                  : result === "refund_due"
                    ? t("bKash took the money but we could not put it on your loan. Your samity secretary will refund it; you do not need to do anything.")
                    : t("The payment did not go through. If money was taken, contact your samity secretary.")}{" "}
              <button type="button" className="quick" onClick={() => setParams({}, { replace: true })}>{t("OK")}</button>
            </Alert>
          </div>
        )}
        {acct.loading ? (
          <Loading />
        ) : acct.error ? (
          <ErrorState error={acct.error} onRetry={acct.reload} />
        ) : !acct.data?.member ? (
          <NotLinked />
        ) : !loan ? (
          <div className="p-card" style={{ textAlign: "center", padding: 24 }}>
            <b style={{ display: "block", marginBottom: 6 }}>{t("No loan yet")}</b>
            <span className="mut" style={{ fontSize: 14 }}>
              {t("Loan ceiling")}: {taka(acct.data.balance?.loan_ceiling_paisa ?? 0, { locale, decimals: false })}
            </span>
          </div>
        ) : (
          <div className="p-cols">
            <div className="p-col">
            <div className="p-loanhero">
              <div className="sub">{t("Principal left")}</div>
              <div style={{ fontSize: 30, fontWeight: 700, marginTop: 2 }}>{taka(loan.principal_outstanding_paisa, { locale })}</div>
              <div style={{ height: 8, borderRadius: 999, background: "rgba(255,255,255,.22)", overflow: "hidden", marginTop: 12 }}>
                <div style={{ width: `${(paidCount(loan, sched.data?.rows) / loan.term_months) * 100}%`, height: "100%", background: "#fff" }} />
              </div>
              <div className="sub" style={{ display: "flex", justifyContent: "space-between", marginTop: 6, fontSize: 12 }}>
                <span>{num(paidCount(loan, sched.data?.rows), locale)}/{num(loan.term_months, locale)} {t("instalments paid")}</span>
                <span>{t(loan.status.charAt(0).toUpperCase() + loan.status.slice(1))}</span>
              </div>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0,1fr))", gap: 10, marginTop: 14, paddingTop: 12, borderTop: "1px solid rgba(255,255,255,.2)" }}>
                <div><div className="sub" style={{ fontSize: 12 }}>{t("Due now")}</div><div style={{ fontWeight: 700 }}>{taka(loan.due_now_paisa, { locale })}</div></div>
                <div><div className="sub" style={{ fontSize: 12 }}>{t("Total repaid")}</div><div style={{ fontWeight: 700 }}>{taka(loan.repaid_paisa, { locale, decimals: false })}</div></div>
              </div>
            </div>
            {loan.status !== "closed" && (
              <div className="p-card">
                <button type="button" className="btn pri lg" style={{ width: "100%" }} disabled={paying} onClick={payOnline}>
                  {paying
                    ? t("Opening bKash…")
                    : t("Pay {amount} with bKash", { amount: taka(loan.due_now_paisa || loan.instalment_paisa, { locale, decimals: false }) })}
                </button>
                {payError && <div className="emsg" role="alert">{payError}</div>}
                <div className="mut" style={{ fontSize: 12, marginTop: 6 }}>
                  {t("You approve it in bKash with your PIN. It shows here as soon as bKash confirms.")}
                </div>
              </div>
            )}
            <div className="p-card bn" style={{ background: "#fef8ef", border: 0, fontSize: 13, lineHeight: 1.55, color: "#5c3600" }}>
              {locale.startsWith("bn")
                ? "কিস্তি ১০ তারিখের ১৫ দিন পরেও না দিলে ঋণ “বকেয়া” হবে এবং ২০ টাকা জরিমানা (ধারা ৫.১–৫.২)। আগে দিলে সুদ কমে যায় (ধারা ৪.৮)।"
                : "An instalment unpaid 15 days after the 10th makes the loan overdue, with a Tk 20 fine (Clauses 5.1–5.2). Paying early lowers the interest (Clause 4.8)."}
            </div>
            </div>
            <div className="p-card" style={{ padding: "6px 16px" }}>
              <div style={{ display: "flex", justifyContent: "space-between", padding: "10px 0 4px" }}>
                <b>{t("Repayment schedule")}</b>
                {sched.data && <span className="mut" style={{ fontSize: 12 }}>{t("Total interest")} {taka(sched.data.total_interest_paisa, { locale })}</span>}
              </div>
              {sched.loading ? (
                <Loading />
              ) : sched.data ? (
                displayStates(sched.data.rows).map((st, i) => {
                  const r = sched.data!.rows[i]!;
                  const hl = st === "next" || st === "due";
                  return (
                    <div
                      key={r.month}
                      style={{
                        display: "grid", gridTemplateColumns: "28px 1fr auto", gap: 10, alignItems: "center", padding: "11px 0",
                        borderBottom: "1px solid var(--line-2)", fontSize: 14,
                        ...(hl ? { background: "var(--primary-soft)", margin: "0 -16px", padding: "11px 16px", fontWeight: 600 } : {}),
                        ...(st === "overdue" ? { color: "var(--bad)" } : {}),
                      }}
                    >
                      <span className="mut" style={{ fontSize: 12, fontWeight: 600 }}>{num(r.month, locale)}</span>
                      <span>
                        {dateLabel(r.due_on, locale)}{" "}
                        {st === "paid" && <span className="chip ok" style={{ height: 20, fontSize: 11 }}>{t("Paid")}</span>}
                        {hl && <span className="chip warn" style={{ height: 20, fontSize: 11 }}>{t("Next")}</span>}
                        {st === "overdue" && <span className="chip bad" style={{ height: 20, fontSize: 11 }}>{t("Overdue")}</span>}
                      </span>
                      <span style={{ fontWeight: 600 }}>{taka(r.payment_paisa, { locale, decimals: false })}</span>
                    </div>
                  );
                })
              ) : (
                sched.error && <ErrorState error={sched.error} onRetry={sched.reload} />
              )}
            </div>
          </div>
        )}
      </div>
    </>
  );
}
