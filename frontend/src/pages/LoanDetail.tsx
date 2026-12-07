import { Link, useParams } from "react-router-dom";
import { Alert, Bar, Chip, ErrorState, Loading, LoanChip } from "../components/ui";
import { api } from "../lib/api";
import { dateLabel, isoOf, phone, taka } from "../lib/format";
import { useI18n } from "../lib/i18n";
import { displayStates, paidCount, type RowState } from "../lib/loan";
import type { Loan, LoanSchedule, Member } from "../lib/types";
import { useAsync } from "../lib/useAsync";

const STATE_CHIP: Record<RowState, { kind: "ok" | "warn" | "bad" | "neu"; label: string } | null> = {
  paid: { kind: "ok", label: "Paid" },
  next: { kind: "warn", label: "Next" },
  due: { kind: "warn", label: "Due" },
  overdue: { kind: "bad", label: "Overdue" },
  upcoming: null,
};

/** The last day before an unpaid instalment becomes overdue (Clause 5.1: 15 days' grace). */
function graceEnd(dueIso: string): string {
  const [y, m, d] = dueIso.split("-").map(Number) as [number, number, number];
  return isoOf(new Date(y, m - 1, d + 15)); // local date: no UTC shift
}

export function LoanDetail() {
  const { id } = useParams();
  const { t } = useI18n();
  const data = useAsync(async () => {
    const [loan, schedule] = await Promise.all([api.get<Loan>(`/loans/${id}`), api.get<LoanSchedule>(`/loans/${id}/schedule`)]);
    const member = await api.get<Member>(`/members/${loan.member_id}`);
    return { loan, schedule, member };
  }, [id]);

  if (data.loading) return <Loading />;
  if (!data.data) return <ErrorState error={data.error} onRetry={data.reload} />;
  const { loan: l, schedule, member: m } = data.data;
  const states = displayStates(schedule.rows);
  const paid = paidCount(l, schedule.rows);
  const figures: [string, string][] = [
    ["Instalment", taka(l.instalment_paisa, { decimals: false })],
    ["Repaid", taka(l.repaid_paisa)],
    ["Principal left", taka(l.principal_outstanding_paisa)],
    ["Interest charged so far", taka(l.interest_charged_paisa)],
    ["Due now", taka(l.due_now_paisa)],
    ["To close today", taka(l.outstanding_paisa)],
  ];

  return (
    <>
      <Link className="back" to="/loans">← {t("Loans")}</Link>
      <div className="phead">
        <div>
          <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
            <h1 className="ptitle">{t("Loan #{id}", { id: String(l.id) })}</h1>
            <LoanChip status={l.status} />
          </div>
          <p className="psub">
            <Link to={`/members/${m.id}`}>{m.name} · {m.member_no}</Link> · {taka(l.principal_paisa, { decimals: false })} ·{" "}
            {t("{n} months", { n: l.term_months })} · {t("{rate}% reducing", { rate: l.annual_rate_bp / 100 })} ·{" "}
            {t("started {date}", { date: dateLabel(l.start_on) })}
          </p>
        </div>
        <div className="actions">
          <button className="btn" type="button" onClick={() => window.print()}>{t("Print schedule")}</button>
          {l.status !== "closed" && (
            <Link className="btn pri" to={`/collect?member=${m.id}&type=repayment`}>{t("Record repayment")}</Link>
          )}
        </div>
      </div>

      {l.status === "overdue" && (
        <div className="mb">
          <Alert>
            <b>{t("Overdue.")}</b>{" "}
            {t("{amount} is due now. The status switches back to active once it is paid.", { amount: taka(l.due_now_paisa) })}{" "}
            {t("Late fine Tk 20, +Tk 20 every 30 days, max Tk 100 (Cl. 5.2) — not posted to the ledger yet.")}
          </Alert>
        </div>
      )}

      <section className="card pad mb">
        <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: 20 }}>
          {figures.map(([k, v]) => (
            <div key={k}>
              <div className="kpi-k" style={{ fontWeight: 400 }}>{t(k)}</div>
              <div
                style={{ fontSize: 20, fontWeight: 700, color: k === "Due now" ? (l.due_now_paisa ? "var(--bad)" : "var(--ok)") : undefined }}
                className="tnum"
              >
                {v}
              </div>
            </div>
          ))}
        </div>
        <div style={{ marginTop: 20 }}><Bar pct={(paid / l.term_months) * 100} /></div>
        <div className="mut" style={{ display: "flex", flexWrap: "wrap", gap: 8, justifyContent: "space-between", fontSize: 13, marginTop: 8 }}>
          <span>{t("{paid} of {total} instalments paid", { paid, total: l.term_months })}</span>
          <span>
            {l.status === "closed"
              ? t("closed {date}", { date: dateLabel(l.closed_on) })
              : l.next_due_on
                ? t("next: {date} · overdue if unpaid after {grace}", { date: dateLabel(l.next_due_on), grace: dateLabel(graceEnd(l.next_due_on)) })
                : ""}
          </span>
        </div>
      </section>

      <div className="row">
        <section className="card col-3" style={{ flexBasis: 560 }}>
          <div className="card-head">
            <h2>{t("Repayment schedule")}</h2>
            <span className="mut" style={{ fontSize: 13 }}>{t("Total interest {amount}", { amount: taka(schedule.total_interest_paisa) })}</span>
          </div>
          <div className="tbl-wrap">
            <table className="t resp">
              <thead>
                <tr>
                  <th>{t("Due")}</th>
                  <th className="num">{t("Payment")}</th>
                  <th className="num">{t("Interest")}</th>
                  <th className="num">{t("Principal")}</th>
                  <th className="num">{t("Balance after")}</th>
                  <th>{t("Status")}</th>
                </tr>
              </thead>
              <tbody>
                {schedule.rows.map((r, i) => {
                  const st = states[i] ?? "upcoming";
                  const chip = STATE_CHIP[st];
                  return (
                    <tr key={r.month} className={st === "paid" ? "paid" : st === "next" || st === "due" ? "next" : st === "overdue" ? "late" : undefined}>
                      <td className="lead">
                        <span>#{r.month} · {dateLabel(r.due_on)}</span>
                      </td>
                      <td data-label={t("Payment")} className="num">{taka(r.payment_paisa)}</td>
                      <td data-label={t("Interest")} className="num">{taka(r.interest_paisa)}</td>
                      <td data-label={t("Principal")} className="num">{taka(r.principal_paisa)}</td>
                      <td data-label={t("Balance after")} className="num">{taka(r.balance_after_paisa)}</td>
                      <td data-label={t("Status")} className="st">
                        {chip ? <Chip kind={chip.kind}>{t(chip.label)}</Chip> : <span className="mut">{t("Upcoming")}</span>}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
        <div className="col-2 stack">
          <section className="card pad">
            <h2 style={{ marginBottom: 10 }}>{t("How repayments apply")}</h2>
            <ol style={{ margin: 0, paddingLeft: 20, fontSize: 14, lineHeight: 1.6, display: "flex", flexDirection: "column", gap: 6 }}>
              <li>{t("Interest is charged on each due date at 1% of the principal left.")}</li>
              <li>{t("A payment clears unpaid interest first, then principal.")}</li>
              <li>{t("Paying early lowers the principal, so later interest is smaller (Cl. 4.8).")}</li>
              <li>{t("Reversing a repayment re-opens what it paid.")}</li>
            </ol>
          </section>
          <section className="card pad">
            <h2 style={{ marginBottom: 10 }}>{t("Member")}</h2>
            <dl className="dl">
              <dt>{t("Name")}</dt><dd><Link to={`/members/${m.id}`}>{m.name}</Link></dd>
              <dt>{t("Member no.")}</dt><dd>{m.member_no}</dd>
              <dt>{t("Phone")}</dt><dd>{phone(m.phone)}</dd>
            </dl>
          </section>
        </div>
      </div>
    </>
  );
}
