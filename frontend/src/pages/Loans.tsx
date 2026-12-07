import { Link, useSearchParams } from "react-router-dom";
import { Bar, ErrorState, Loading, LoanChip, PageHead, Pager } from "../components/ui";
import { api } from "../lib/api";
import { useAuth } from "../lib/auth";
import { memberMap } from "../lib/data";
import { dateLabel, taka } from "../lib/format";
import { useI18n } from "../lib/i18n";
import { paidCount } from "../lib/loan";
import type { DashboardSummary, Loan, LoanStatus, Page } from "../lib/types";
import { useAsync } from "../lib/useAsync";

type Filter = "all" | LoanStatus;
const TABS: { key: Filter; label: string }[] = [
  { key: "all", label: "All" },
  { key: "active", label: "Active" },
  { key: "overdue", label: "Overdue" },
  { key: "closed", label: "Closed" },
];
const SIZE = 20;

export function Loans() {
  const { is } = useAuth();
  const { t } = useI18n();
  const [params, setParams] = useSearchParams();
  const filter = (TABS.some((tb) => tb.key === params.get("status")) ? params.get("status") : "all") as Filter;
  const page = Math.max(1, Number(params.get("page") ?? 1) || 1);

  // Totals are computed by the server over every loan; the table is one page at a time.
  const summary = useAsync(() => api.get<DashboardSummary>("/dashboard/summary"), []);
  const list = useAsync(
    async (signal) => {
      const [res, members] = await Promise.all([
        api.get<Page<Loan>>("/loans", { status: filter === "all" ? undefined : filter, page, size: SIZE }, { signal }),
        memberMap(),
      ]);
      return { res, members };
    },
    [filter, page],
  );

  const s = summary.data;
  const kpis: [string, string, boolean?][] = s
    ? [
        ["Open loans", String(s.open_loans)],
        ["Principal outstanding", taka(s.outstanding_principal_paisa, { decimals: false })],
        ["Overdue loans", String(s.overdue_loans), s.overdue_loans > 0],
        ["Overdue amount", taka(s.overdue_due_now_paisa, { decimals: false }), s.overdue_due_now_paisa > 0],
      ]
    : [];

  return (
    <>
      <PageHead
        title={t("Loans")}
        bn="ঋণ"
        sub={t("12% a year on the reducing balance (1% a month) · instalments due on the 10th · overdue 15 days after the due date")}
      >
        {is("admin") && <Link className="btn pri" to="/loans/new">+ {t("New loan")}</Link>}
      </PageHead>

      {s && (
        <div className="kpis">
          {kpis.map(([k, v, bad]) => (
            <div className="card kpi" key={k}>
              <div className="kpi-k">{t(k)}</div>
              <div className="kpi-v" style={bad ? { color: "var(--bad)" } : undefined}>{v}</div>
            </div>
          ))}
        </div>
      )}

      <section className="card">
        <div className="tabs" role="tablist" aria-label={t("Loan status")}>
          {TABS.map((tb) => (
            <button
              key={tb.key}
              className="tab"
              type="button"
              role="tab"
              aria-selected={filter === tb.key}
              onClick={() => setParams(tb.key === "all" ? {} : { status: tb.key }, { replace: true })}
            >
              {t(tb.label)}
              {filter === tb.key && list.data && <span className="cnt">{list.data.res.total}</span>}
            </button>
          ))}
        </div>
        {list.loading && !list.data ? (
          <Loading />
        ) : !list.data ? (
          <div className="pad"><ErrorState error={list.error} onRetry={list.reload} /></div>
        ) : (
          <>
            <div className="tbl-wrap" style={{ opacity: list.loading ? 0.6 : 1 }}>
              <table className="t resp">
                <thead>
                  <tr>
                    <th>{t("Loan")}</th><th>{t("Member")}</th><th className="num">{t("Principal")}</th><th>{t("Term")}</th>
                    <th className="num">{t("Instalment")}</th><th>{t("Progress")}</th><th className="num">{t("Outstanding")}</th>
                    <th>{t("Next due")}</th><th>{t("Status")}</th>
                  </tr>
                </thead>
                <tbody>
                  {list.data.res.items.map((l) => {
                    const m = list.data!.members.get(l.member_id);
                    const paid = paidCount(l);
                    return (
                      <tr key={l.id} className={l.status === "overdue" ? "late" : undefined}>
                        <td data-label={t("Loan")}><Link className="strong" to={`/loans/${l.id}`}>#{l.id}</Link></td>
                        <td className="lead"><span><Link className="strong" to={`/loans/${l.id}`}>{m?.name ?? `#${l.member_id}`}</Link> <span className="mut">{m?.member_no}</span></span></td>
                        <td data-label={t("Principal")} className="num">{taka(l.principal_paisa, { decimals: false })}</td>
                        <td data-label={t("Term")}>{t("{n} months", { n: l.term_months })}</td>
                        <td data-label={t("Instalment")} className="num">{taka(l.instalment_paisa, { decimals: false })}</td>
                        <td data-label={t("Progress")}>
                          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                            <Bar small pct={(paid / l.term_months) * 100} />
                            <span className="mut" style={{ fontSize: 12 }}>{paid}/{l.term_months}</span>
                          </div>
                        </td>
                        <td data-label={t("Outstanding")} className="num">{taka(l.outstanding_paisa, { decimals: false })}</td>
                        <td data-label={t("Next due")}>
                          {l.status === "closed" ? <span className="mut">{t("closed {date}", { date: dateLabel(l.closed_on) })}</span> : dateLabel(l.next_due_on)}
                        </td>
                        <td data-label={t("Status")} className="st"><LoanChip status={l.status} /></td>
                      </tr>
                    );
                  })}
                  {list.data.res.items.length === 0 && (
                    <tr><td colSpan={9} className="mut" style={{ textAlign: "center", padding: 24 }}>{t("No loans here yet.")}</td></tr>
                  )}
                </tbody>
              </table>
            </div>
            <Pager
              page={page}
              size={SIZE}
              total={list.data.res.total}
              onPage={(p) => setParams({ ...(filter === "all" ? {} : { status: filter }), page: String(p) }, { replace: true })}
            />
          </>
        )}
      </section>
    </>
  );
}
