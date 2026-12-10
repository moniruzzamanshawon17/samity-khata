import { Link } from "react-router-dom";
import { Alert, Bar, Chip, ErrorState, Loading, PageHead, TxChip } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { memberMap } from "../lib/data";
import { dateLabel, dateLocale, greeting, taka } from "../lib/format";
import { useI18n } from "../lib/i18n";
import type { DashboardSummary, Loan, Page, PaymentRow } from "../lib/types";
import { useAsync } from "../lib/useAsync";

/*
 * Totals come from GET /dashboard/summary, computed by the database over the
 * whole samity, instead of downloading every member, balance and transaction.
 */
async function loadDashboard(signal: AbortSignal) {
  const [summary, overdue, members] = await Promise.all([
    api.get<DashboardSummary>("/dashboard/summary", undefined, { signal }),
    api.get<Page<Loan>>("/loans", { status: "overdue", size: 5 }, { signal }),
    memberMap(),
  ]);
  return { summary, overdue: overdue.items, members };
}

export function Dashboard() {
  const { user } = useAuth();
  const { t } = useI18n();
  const { data, error, loading, reload } = useAsync(loadDashboard, []);

  if (loading) return <Loading />;
  if (!data) return <ErrorState error={error} onRetry={reload} />;

  const { summary: s, overdue, members } = data;
  const tm = s.this_month;
  const now = new Date();
  const maxMonth = Math.max(1, ...s.months.map((m) => m.collected_paisa));
  const thisMonth = s.months[s.months.length - 1]?.month;
  const nextTenth = new Date(now.getFullYear(), now.getMonth() + (now.getDate() > 10 ? 1 : 0), 10).toLocaleDateString(dateLocale(), {
    day: "numeric",
    month: "long",
  });
  const monthLabel = (ym: string) => {
    const [y, m] = ym.split("-").map(Number) as [number, number];
    return new Date(y, m - 1, 1).toLocaleDateString(dateLocale(), { month: "short" });
  };

  return (
    <>
      <PageHead
        title={`${t(greeting())}, ${user!.name.split(" ")[0]}`}
        sub={`${now.toLocaleDateString(dateLocale(), { weekday: "long", day: "numeric", month: "long", year: "numeric" })} · ${t("next deposit date")} ${nextTenth}`}
      >
        <Link className="btn" to="/assistant">{t("Ask assistant")}</Link>
        <Link className="btn pri" to="/collect">+ {t("Record transaction")}</Link>
      </PageHead>

      {(user!.role === "admin" || user!.role === "superadmin") && <RefundAlert />}

      <div className="kpis">
        <div className="card kpi">
          <div className="kpi-k">{t("Active members")}</div>
          <div className="kpi-v">
            {s.members_total - s.members_inactive_by_bylaw}{" "}
            <span style={{ fontSize: 15, fontWeight: 500, color: "var(--muted)" }}>{t("of {n}", { n: s.members_total })}</span>
          </div>
          <div className="kpi-s" style={s.members_inactive_by_bylaw ? { color: "var(--warn)" } : undefined}>
            {s.members_inactive_by_bylaw
              ? t("{n} inactive (3+ unpaid deposits, Cl. 2.4)", { n: s.members_inactive_by_bylaw })
              : t("Everyone is active")}
          </div>
        </div>
        <div className="card kpi">
          <div className="kpi-k">{t("Total savings")}</div>
          <div className="kpi-v">{taka(s.savings_paisa, { decimals: false })}</div>
          <div className="kpi-s">{t("deposits − withdrawals")}</div>
        </div>
        <div className="card kpi">
          <div className="kpi-k">{t("Loans outstanding")}</div>
          <div className="kpi-v">{taka(s.outstanding_principal_paisa, { decimals: false })}</div>
          <div className="kpi-s">{t("{n} open loans · principal left", { n: s.open_loans })}</div>
        </div>
        <div className="card kpi">
          <div className="kpi-k">{t("Overdue loans")}</div>
          <div className="kpi-v" style={{ color: s.overdue_loans ? "var(--bad)" : undefined }}>{s.overdue_loans}</div>
          <div className="kpi-s" style={s.overdue_loans ? { color: "var(--bad)" } : undefined}>
            {s.overdue_loans
              ? t("{amount} due past the 15-day grace", { amount: taka(s.overdue_due_now_paisa, { decimals: false }) })
              : t("No loan is overdue")}
          </div>
        </div>
      </div>

      <div className="row mb">
        <section className="card pad" style={{ flex: "2 1 480px" }}>
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 16 }}>
            <h2>{now.toLocaleDateString(dateLocale(), { month: "long" })} {t("collection")}</h2>
            <Chip>{t("due 10th")}</Chip>
          </div>
          <div style={{ display: "flex", flexWrap: "wrap", gap: 28, marginBottom: 16 }}>
            <div>
              <div className="mut" style={{ fontSize: 13 }}>{t("Deposits collected")}</div>
              <div style={{ fontSize: 22, fontWeight: 700 }}>
                {taka(tm.deposits_paisa, { decimals: false })}{" "}
                <span className="mut" style={{ fontSize: 14, fontWeight: 500 }}>/ {taka(tm.deposits_expected_paisa, { decimals: false })}</span>
              </div>
            </div>
            <div>
              <div className="mut" style={{ fontSize: 13 }}>{t("Instalments collected")}</div>
              <div style={{ fontSize: 22, fontWeight: 700 }}>
                {taka(tm.repayments_paisa, { decimals: false })}{" "}
                <span className="mut" style={{ fontSize: 14, fontWeight: 500 }}>/ {taka(tm.repayments_expected_paisa, { decimals: false })}</span>
              </div>
            </div>
          </div>
          <div style={{ fontSize: 13, fontWeight: 600, marginBottom: 6 }}>
            {t("Deposits · {paid} of {total} members", { paid: tm.members_paid, total: tm.members_expected })}
          </div>
          <Bar pct={tm.members_expected ? (tm.members_paid / tm.members_expected) * 100 : 0} />
          <div style={{ fontSize: 13, fontWeight: 600, margin: "14px 0 6px" }}>
            {t("Instalments · {paid} of {total} loans", { paid: tm.loans_paid, total: tm.loans_open })}
          </div>
          <Bar pct={tm.loans_open ? (tm.loans_paid / tm.loans_open) * 100 : 0} />
          <div className="cols" style={{ marginTop: 24 }} role="img" aria-label={t("Collected per month")}>
            {s.months.map((m) => (
              <div key={m.month} title={taka(m.collected_paisa, { decimals: false })}>
                <div className={`c${m.month === thisMonth ? " cur" : ""}`} style={{ height: `${(m.collected_paisa / maxMonth) * 100}%` }} />
                <span className="mut" style={{ fontSize: 12, fontWeight: m.month === thisMonth ? 600 : 400 }}>{monthLabel(m.month)}</span>
              </div>
            ))}
          </div>
          <div className="mut" style={{ fontSize: 12, marginTop: 8 }}>
            {t("Collected per month (deposits + instalments, excluding reversed entries)")}
          </div>
        </section>

        <section className="card pad" style={{ flex: "1 1 320px" }}>
          <h2 style={{ marginBottom: 14 }}>{t("Needs attention")}</h2>
          <div className="stack" style={{ gap: 12 }}>
            {overdue.map((l) => {
              const m = members.get(l.member_id);
              return (
                <Link key={l.id} className="attn bad" to={`/loans/${l.id}`}>
                  <Chip kind="bad">{t("Overdue")}</Chip>
                  <span>
                    <b>{m?.name ?? `#${l.member_id}`}</b> {m?.member_no} · {t("{amount} due now", { amount: taka(l.due_now_paisa, { decimals: false }) })}
                  </span>
                </Link>
              );
            })}
            {s.unpaid.slice(0, 4).map((u) => (
              <Link key={`u${u.member_id}`} className="attn warn" to={`/members/${u.member_id}`}>
                <Chip kind="warn">{t("Due")}</Chip>
                <span>
                  <b>{u.name}</b> {u.member_no} · {t("{n} deposits unpaid", { n: u.unpaid_deposits })}
                </span>
              </Link>
            ))}
            {s.members_inactive_by_bylaw > 0 && (
              <Link className="attn warn" to="/members">
                <Chip kind="warn">{t("Inactive")}</Chip>
                <span>{t("{n} members have 3+ unpaid deposits; loans are refused", { n: s.members_inactive_by_bylaw })}</span>
              </Link>
            )}
            {!overdue.length && !s.unpaid.length && !s.members_inactive_by_bylaw && (
              <div className="mut" style={{ fontSize: 14 }}>{t("All clear — nothing overdue or unpaid.")}</div>
            )}
          </div>
        </section>
      </div>

      <section className="card">
        <div className="card-head">
          <h2>{t("Recent transactions")}</h2>
          <Link to="/ledger" style={{ fontSize: 14, fontWeight: 600 }}>{t("Open ledger →")}</Link>
        </div>
        <div className="tbl-wrap">
          <table className="t resp">
            <thead>
              <tr><th>{t("Date")}</th><th>{t("Member")}</th><th>{t("Type")}</th><th className="num">{t("Amount")}</th></tr>
            </thead>
            <tbody>
              {s.recent.map((tx) => {
                const m = members.get(tx.member_id);
                return (
                  <tr key={tx.id}>
                    <td data-label={t("Date")}>{dateLabel(tx.occurred_on)}</td>
                    <td className="lead">
                      <span>
                        <Link className="strong" to={`/members/${tx.member_id}`}>{m?.name ?? `#${tx.member_id}`}</Link>{" "}
                        <span className="mut">{m?.member_no}</span>
                      </span>
                    </td>
                    <td data-label={t("Type")} className="st">
                      <TxChip
                        type={tx.type}
                        extra={tx.loan_id ? t("Loan #{id}", { id: String(tx.loan_id) }) : tx.reverses_id ? t("of #{id}", { id: String(tx.reverses_id) }) : undefined}
                      />
                    </td>
                    <td data-label={t("Amount")} className="num">{(tx.type === "reversal" ? "− " : "") + taka(tx.amount_paisa)}</td>
                  </tr>
                );
              })}
              {s.recent.length === 0 && (
                <tr><td colSpan={4} className="mut" style={{ textAlign: "center", padding: 24 }}>{t("No transactions yet.")}</td></tr>
              )}
            </tbody>
          </table>
        </div>
      </section>
    </>
  );
}

/** Money a member paid online that could not be put on their loan must be refunded. */
function RefundAlert() {
  const { t } = useI18n();
  const due = useAsync(
    (signal) => api.get<Page<PaymentRow>>("/payments/intents", { status: "refund_due", size: 1 }, { signal }),
    [],
  );
  const count = due.data?.total ?? 0;
  if (!count) return null; // also quiet if the check itself failed: the Payments page shows errors
  return (
    <div className="mb">
      <Alert kind="bad">
        {t("{count} online payment(s) need a refund.", { count })}{" "}
        <Link to="/payments?status=refund_due">{t("Open online payments")}</Link>
      </Alert>
    </div>
  );
}
