import { useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Alert, Chip, Empty, ErrorState, Loading, Modal, PageHead, Pager } from "../components/ui";
import { api, errorText } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { taka } from "../lib/format";
import type { Page, PaymentRow, PaymentStatus, ReconcileSummary } from "../lib/types";
import { useAsync } from "../lib/useAsync";

const SIZE = 50;
const FILTERS: ("" | PaymentStatus)[] = ["", "refund_due", "pending", "completed", "refunded", "failed", "cancelled", "expired"];
/** English keys; shown through t(). */
const LABEL: Record<PaymentStatus, string> = {
  pending: "Waiting",
  completed: "Paid",
  failed: "Failed",
  cancelled: "Cancelled",
  expired: "Expired",
  refund_due: "Refund due",
  refunded: "Refunded",
};
const KIND: Record<PaymentStatus, "ok" | "warn" | "bad" | "neu" | "blu"> = {
  pending: "blu",
  completed: "ok",
  failed: "neu",
  cancelled: "neu",
  expired: "neu",
  refund_due: "bad",
  refunded: "warn",
};

/** Online (bKash) instalment payments, and the ones the secretary must refund. */
export function Payments() {
  const { t, locale } = useI18n();
  const [page, setPage] = useState(1);
  const [params] = useSearchParams();
  const initial = params.get("status");
  const [status, setStatus] = useState<"" | PaymentStatus>(
    FILTERS.includes(initial as PaymentStatus) ? (initial as PaymentStatus) : "",
  );
  const list = useAsync(
    () => api.get<Page<PaymentRow>>("/payments/intents", { status: status || undefined, page, size: SIZE }),
    [status, page],
  );
  const due = useAsync(() => api.get<Page<PaymentRow>>("/payments/intents", { status: "refund_due", size: 1 }), []);
  const [refunding, setRefunding] = useState<PaymentRow | null>(null);
  const [checking, setChecking] = useState(false);
  const [checked, setChecked] = useState<ReconcileSummary | null>(null);
  const [checkError, setCheckError] = useState<string | null>(null);

  async function checkNow() {
    if (checking) return;
    setChecking(true);
    setCheckError(null);
    try {
      setChecked(await api.post<ReconcileSummary>("/payments/reconcile"));
      list.reload();
      due.reload();
    } catch (e) {
      setCheckError(errorText(e));
    } finally {
      setChecking(false);
    }
  }

  const refundCount = due.data?.total ?? 0;

  return (
    <>
      <PageHead title={t("Online payments")} sub={t("Instalments members paid with bKash, and any that need a refund.")}>
        <button type="button" className="btn" disabled={checking} onClick={() => void checkNow()}>
          {checking ? t("Checking…") : t("Check waiting payments now")}
        </button>
      </PageHead>

      {refundCount > 0 && (
        <div className="mb">
          <Alert kind="bad">
            {t("{count} payment(s) were taken from a member but could not be put on the loan. Refund them in the bKash merchant portal, then mark them refunded here.", { count: refundCount })}{" "}
            {status !== "refund_due" && (
              <button type="button" className="quick" onClick={() => { setStatus("refund_due"); setPage(1); }}>{t("Show them")}</button>
            )}
          </Alert>
        </div>
      )}
      {checked && (
        <div className="mb">
          <Alert kind={checked.errors ? "warn" : "ok"}>
            {t("Checked {checked}: {completed} paid, {expired} expired, {refund} need a refund, {waiting} still waiting.", {
              checked: checked.checked, completed: checked.completed, expired: checked.expired,
              refund: checked.refund_due, waiting: checked.still_pending,
            })}
            {checked.errors > 0 && ` ${t("bKash did not answer for {n}; they will be checked again.", { n: checked.errors })}`}
          </Alert>
        </div>
      )}
      {checkError && <div className="mb"><Alert>{checkError}</Alert></div>}

      <label className="flt mb" style={{ flexDirection: "row", alignItems: "center", gap: 8, fontSize: 14 }}>
        {t("Show")}
        <select className="inp" style={{ height: 40, width: "auto" }} value={status}
          onChange={(e) => { setStatus(e.target.value as "" | PaymentStatus); setPage(1); }}>
          {FILTERS.map((f) => <option key={f} value={f}>{f ? t(LABEL[f]) : t("Everything")}</option>)}
        </select>
      </label>

      {list.loading && !list.data ? (
        <Loading />
      ) : !list.data ? (
        <ErrorState error={list.error} onRetry={list.reload} />
      ) : list.data.items.length === 0 ? (
        <Empty title={t("No online payments yet.")} />
      ) : (
        <section className="card">
          <div className="tbl-wrap">
            <table className="t resp">
              <thead>
                <tr><th>{t("When")}</th><th>{t("Member")}</th><th>{t("Loan")}</th><th className="num">{t("Amount")}</th><th>{t("Status")}</th><th>{t("bKash TrxID")}</th><th /></tr>
              </thead>
              <tbody>
                {list.data.items.map((p) => (
                  <tr key={p.id}>
                    <td className="lead" style={{ whiteSpace: "nowrap" }}>
                      {new Date(p.created_at).toLocaleString(locale, { dateStyle: "medium", timeStyle: "short" })}
                    </td>
                    <td data-label={t("Member")}>
                      <Link to={`/members/${p.member_id}`}>{p.member_name ?? `#${p.member_id}`}</Link>
                      {p.member_no && <span className="mut"> · {p.member_no}</span>}
                    </td>
                    <td data-label={t("Loan")}><Link to={`/loans/${p.loan_id}`}>#{p.loan_id}</Link></td>
                    <td data-label={t("Amount")} className="num">{taka(p.amount_paisa, { locale })}</td>
                    <td data-label={t("Status")}>
                      <Chip kind={KIND[p.status]}>{t(LABEL[p.status])}</Chip>
                      {p.note && <div className="mut" style={{ fontSize: 12, whiteSpace: "pre-line", marginTop: 4 }}>{p.note}</div>}
                    </td>
                    <td data-label={t("bKash TrxID")} style={{ fontFamily: "monospace", fontSize: 13 }}>{p.provider_trx_id ?? "—"}</td>
                    <td>
                      {p.status === "refund_due" && (
                        <button type="button" className="quick" onClick={() => setRefunding(p)}>{t("Mark refunded")}</button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Pager page={page} size={SIZE} total={list.data.total} onPage={setPage} />
        </section>
      )}

      {refunding && (
        <RefundDialog
          payment={refunding}
          onClose={() => setRefunding(null)}
          onDone={() => { setRefunding(null); list.reload(); due.reload(); }}
        />
      )}
    </>
  );
}

function RefundDialog({ payment, onClose, onDone }: { payment: PaymentRow; onClose: () => void; onDone: () => void }) {
  const { t, locale } = useI18n();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const short = note.trim().length < 3;

  async function submit(e?: FormEvent) {
    e?.preventDefault();
    if (short || busy) return;
    setBusy(true);
    setError(null);
    try {
      await api.post(`/payments/intents/${payment.id}/refund`, { note: note.trim() });
      onDone();
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  return (
    <Modal
      title={t("Mark refunded")}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>{t("Cancel")}</button>
          <button type="button" className="btn pri" disabled={busy || short} onClick={() => void submit()}>
            {busy ? t("Saving…") : t("Mark refunded")}
          </button>
        </>
      }
    >
      <form className="stack" style={{ gap: 14 }} onSubmit={submit}>
        {error && <Alert>{error}</Alert>}
        <p style={{ margin: 0 }}>
          {t("First refund {amount} to {name} in the bKash merchant portal (TrxID {trx}). Then note the refund here.", {
            amount: taka(payment.amount_paisa, { locale }),
            name: payment.member_name ?? `#${payment.member_id}`,
            trx: payment.provider_trx_id ?? "—",
          })}
        </p>
        <div>
          <label className="lbl" htmlFor="r-note">{t("Refund note")}</label>
          <input className="inp" id="r-note" value={note} maxLength={500} onChange={(e) => setNote(e.target.value)}
            aria-describedby="r-note-hint" data-autofocus />
          <div className="hint" id="r-note-hint">{t("For example the bKash refund TrxID and the date.")}</div>
        </div>
      </form>
    </Modal>
  );
}
