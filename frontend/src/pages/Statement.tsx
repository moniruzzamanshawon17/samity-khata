import { useEffect } from "react";
import { Link, useParams } from "react-router-dom";
import { ErrorState, Loading } from "../components/ui";
import { api, download, fetchAll } from "../lib/api";
import { useAuth } from "../lib/auth";
import { dateLabel, phone, taka, todayIso } from "../lib/format";
import { useI18n } from "../lib/i18n";
import type { Balance, Loan, Member, Samity, Transaction } from "../lib/types";
import { useAsync } from "../lib/useAsync";

const TX: Record<string, string> = { deposit: "Deposit", withdrawal: "Withdrawal", repayment: "Loan repayment", reversal: "Reversal" };

/**
 * A printable member statement. "Save as PDF" in the browser's print dialog
 * makes the PDF: the browser shapes Bangla text correctly, which server-side
 * PDF libraries struggle with.
 */
export function Statement() {
  const { id } = useParams();
  const { t } = useI18n();
  const { is } = useAuth();
  const data = useAsync(async () => {
    const member = await api.get<Member>(`/members/${id}`);
    const [balance, txs, loans, samity] = await Promise.all([
      api.get<Balance>(`/members/${id}/balance`),
      fetchAll<Transaction>("/transactions", { member_id: id }),
      is("admin", "staff") ? fetchAll<Loan>("/loans", { member_id: id }) : Promise.resolve([] as Loan[]),
      is("admin", "staff") ? api.get<Samity>(`/samities/${member.samity_id}`).catch(() => null) : Promise.resolve(null),
    ]);
    return { member, balance, txs: [...txs].reverse(), loans, samity };
  }, [id]);

  useEffect(() => {
    document.body.classList.add("print-page");
    return () => document.body.classList.remove("print-page");
  }, []);

  if (data.loading) return <Loading />;
  if (!data.data) return <ErrorState error={data.error} onRetry={data.reload} />;
  const { member: m, balance: b, txs, loans, samity } = data.data;

  let running = 0;
  const byId = new Map(txs.map((tx) => [tx.id, tx]));
  const rows = txs.map((tx) => {
    const effective = tx.reverses_id ? byId.get(tx.reverses_id)?.type : tx.type;
    const sign = tx.type === "reversal" ? -1 : 1;
    if (effective === "deposit") running += sign * tx.amount_paisa;
    if (effective === "withdrawal") running -= sign * tx.amount_paisa;
    return { tx, running };
  });

  return (
    <div className="statement">
      <div className="no-print actions" style={{ marginBottom: 16 }}>
        <Link className="btn" to={is("customer") ? "/me" : `/members/${m.id}`}>← {t("Back")}</Link>
        <button type="button" className="btn pri" onClick={() => window.print()}>{t("Print or save as PDF")}</button>
        <button type="button" className="btn" onClick={() => void download(`/members/${m.id}/statement.xlsx`)}>{t("Download .xlsx")}</button>
      </div>
      <header style={{ borderBottom: "2px solid var(--ink)", paddingBottom: 12, marginBottom: 16 }}>
        <h1 style={{ margin: 0 }}>{samity?.name ?? "Samity Khata"}</h1>
        <div>{t("Member statement")} · {t("as of {date}", { date: dateLabel(todayIso()) })}</div>
      </header>
      <dl className="dl" style={{ marginBottom: 16 }}>
        <dt>{t("Name")}</dt><dd>{m.name}</dd>
        <dt>{t("Member no.")}</dt><dd>{m.member_no}</dd>
        <dt>{t("Phone")}</dt><dd>{phone(m.phone)}</dd>
        <dt>{t("Joined")}</dt><dd>{dateLabel(m.joined_on)}</dd>
        <dt>{t("Savings")}</dt><dd><b>{taka(b.savings_balance_paisa)}</b></dd>
        <dt>{t("Unpaid deposits")}</dt><dd>{b.unpaid_deposits}</dd>
      </dl>
      <h2>{t("Entries")}</h2>
      <table className="t">
        <thead><tr><th>{t("Date")}</th><th>{t("Type")}</th><th className="num">{t("Amount")}</th><th className="num">{t("Savings after")}</th></tr></thead>
        <tbody>
          {rows.map(({ tx, running: r }) => (
            <tr key={tx.id}>
              <td>{dateLabel(tx.occurred_on)}</td>
              <td>{t(TX[tx.type] ?? tx.type)}{tx.loan_id ? ` · ${t("Loan #{id}", { id: String(tx.loan_id) })}` : ""}</td>
              <td className="num">{taka(tx.amount_paisa)}</td>
              <td className="num">{taka(r)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {loans.length > 0 && (
        <>
          <h2 style={{ marginTop: 20 }}>{t("Loans")}</h2>
          <table className="t">
            <thead><tr><th>{t("Loan")}</th><th>{t("Issued")}</th><th className="num">{t("Principal")}</th><th className="num">{t("Repaid")}</th><th className="num">{t("Outstanding")}</th><th>{t("Status")}</th></tr></thead>
            <tbody>
              {loans.map((l) => (
                <tr key={l.id}>
                  <td>#{l.id}</td><td>{dateLabel(l.start_on)}</td><td className="num">{taka(l.principal_paisa)}</td>
                  <td className="num">{taka(l.repaid_paisa)}</td><td className="num">{taka(l.outstanding_paisa)}</td><td>{t(l.status)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
      <p className="mut" style={{ marginTop: 24, fontSize: 12 }}>
        {t("Printed from Samity Khata. Entries are never edited; corrections appear as reversals.")}
      </p>
    </div>
  );
}
