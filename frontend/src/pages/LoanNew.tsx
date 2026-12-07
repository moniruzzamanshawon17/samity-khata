import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Icon } from "../components/Icon";
import { MemberPicker } from "../components/MemberPicker";
import { Alert, ErrorState, Loading } from "../components/ui";
import { forgetOverdue } from "../components/NavParts";
import { api, errorText } from "../lib/api";
import { loadMembers } from "../lib/data";
import { dateLabel, paisaToInput, taka, takaToPaisa, todayIso } from "../lib/format";
import { useI18n } from "../lib/i18n";
import { TERMS } from "../lib/loan";
import type { Loan, LoanPreview, Member } from "../lib/types";
import { useAsync } from "../lib/useAsync";

function Check({ ok, warn, children }: { ok: boolean; warn?: boolean; children: ReactNode }) {
  const color = warn ? "var(--warn)" : ok ? "var(--ok)" : "var(--bad)";
  return (
    <div className="ck">
      <Icon name={ok && !warn ? "check" : "alert"} size={20} stroke={2.4} color={color} />
      <span>{children}</span>
    </div>
  );
}

/** Wait until typing pauses before asking the server for a new preview. */
function useDebounced<T>(value: T, ms = 300): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const id = setTimeout(() => setV(value), ms);
    return () => clearTimeout(id);
  }, [value, ms]);
  return v;
}

/*
 * Every number on this page (eligibility, ceiling, instalment, schedule) comes
 * from POST /loans/preview, which runs the same bylaw code as POST /loans.
 * The screen never does its own loan math, so it can't disagree with the server.
 */
export function LoanNew() {
  const nav = useNavigate();
  const { t } = useI18n();
  const [params] = useSearchParams();
  const members = useAsync(loadMembers, []);
  const [member, setMember] = useState<Member | null>(null);
  const [amount, setAmount] = useState("20000");
  const [term, setTerm] = useState<number>(12);
  const [start, setStart] = useState(todayIso());
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const inFlight = useRef(false); // blocks a second submit before React re-renders

  useEffect(() => {
    const id = Number(params.get("member"));
    if (id && members.data && !member) setMember(members.data.find((m) => m.id === id) ?? null);
  }, [members.data, params, member]);

  const principal = takaToPaisa(amount);
  const amountError = amount.trim() === "" ? t("Enter an amount") : principal === null || principal === 0 ? t("Enter an amount in taka, like 20000 or 20000.50") : null;
  const ask = useDebounced({ memberId: member?.id ?? null, principal, term, start });

  const preview = useAsync(
    async (signal) => {
      if (!ask.memberId || !ask.principal) return null;
      return api.post<LoanPreview>(
        "/loans/preview",
        { member_id: ask.memberId, principal_paisa: ask.principal, term_months: ask.term, start_on: ask.start },
        { signal },
      );
    },
    [ask.memberId, ask.principal, ask.term, ask.start],
  );

  if (members.loading) return <Loading />;
  if (!members.data) return <ErrorState error={members.error} onRetry={members.reload} />;

  const p = preview.data;
  const ceiling = p?.ceiling_paisa ?? 0;
  const upToDate = !!p && principal === ask.principal && term === ask.term && start === ask.start && member?.id === ask.memberId;
  const eligible = upToDate && !!p?.eligible && !amountError;
  const chips = [10000, 20000, 30000].map((v) => v * 100).concat(ceiling > 0 ? [ceiling] : []);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!member || !principal || !eligible || inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setError(null);
    try {
      const loan = await api.post<Loan>("/loans", { member_id: member.id, principal_paisa: principal, term_months: term, start_on: start });
      forgetOverdue();
      nav(`/loans/${loan.id}`);
    } catch (err) {
      setError(errorText(err));
      preview.reload(); // the member's situation may have changed: re-run the checks
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }

  return (
    <>
      <Link className="back" to="/loans">← {t("Loans")}</Link>
      <h1 className="ptitle" style={{ marginBottom: 4 }}>{t("New loan")}</h1>
      <p className="psub" style={{ marginBottom: 20 }}>
        {t("The bylaw checks run before you can issue. The server checks them again when you submit.")}
      </p>

      <div className="row">
        <form className="card col-3 stack" style={{ padding: 24, gap: 22 }} onSubmit={submit} noValidate>
          {error && <Alert>{error}</Alert>}
          <div>
            <MemberPicker label={t("Member")} members={members.data} value={member} onChange={setMember} />
          </div>
          <div>
            <label className="lbl" htmlFor="amt">{t("Amount")}</label>
            <div className="money">
              <span>Tk</span>
              <input
                id="amt"
                inputMode="decimal"
                value={amount}
                aria-invalid={!!amountError}
                aria-describedby={amountError ? "amt-err" : "amt-hint"}
                onChange={(e) => setAmount(e.target.value)}
              />
            </div>
            {amountError && <div className="err" id="amt-err">{amountError}</div>}
            <div className="pills" style={{ marginTop: 8 }}>
              {[...new Set(chips)].map((v) => (
                <button key={v} type="button" className="pill" aria-pressed={principal === v} onClick={() => setAmount(paisaToInput(v))}>
                  {v === ceiling ? t("Max {amount}", { amount: taka(v, { decimals: false }) }) : taka(v, { decimals: false })}
                </button>
              ))}
            </div>
            {p && (
              <div className="hint" id="amt-hint">
                {t("Ceiling for {name}:", { name: member?.name.split(" ")[0] ?? "" })}{" "}
                <b style={{ color: "var(--ink)" }}>{taka(ceiling, { decimals: false })}</b> — {p.ceiling_rule}
                {" · "}
                {t("savings {amount}", { amount: taka(p.savings_paisa, { decimals: false }) })}
              </div>
            )}
          </div>
          <div>
            <span className="lbl" id="term-lbl">{t("Term")}</span>
            <div className="pills" role="group" aria-labelledby="term-lbl">
              {TERMS.map((n) => (
                <button key={n} type="button" className="pill" aria-pressed={term === n} onClick={() => setTerm(n)}>
                  {t("{n} months", { n })}
                </button>
              ))}
            </div>
          </div>
          <div className="fgrid">
            <div>
              <label className="lbl" htmlFor="sd">{t("Start date")}</label>
              <input className="inp" id="sd" type="date" max={todayIso()} value={start} onChange={(e) => setStart(e.target.value)} />
            </div>
            <div>
              <span className="lbl">{t("First instalment")}</span>
              <div style={{ height: 44, display: "flex", alignItems: "center", fontWeight: 600 }}>{p ? dateLabel(p.first_due_on) : "—"}</div>
            </div>
          </div>
          <div className="form-foot">
            <Link className="btn" to="/loans">{t("Cancel")}</Link>
            <button className="btn pri lg" type="submit" disabled={!member || !eligible || busy}>
              {busy ? t("Issuing…") : principal ? t("Issue loan · {amount}", { amount: taka(principal, { decimals: false }) }) : t("Issue loan")}
            </button>
          </div>
        </form>

        <div className="col-2 stack">
          <section className="card pad" aria-live="polite">
            <h2 style={{ marginBottom: 6 }}>{t("Eligibility · Clause 4.1")}</h2>
            {!member ? (
              <p className="mut" style={{ fontSize: 14 }}>{t("Choose a member to run the checks.")}</p>
            ) : preview.loading && !p ? (
              <Loading />
            ) : preview.error ? (
              <ErrorState error={preview.error} onRetry={preview.reload} />
            ) : p ? (
              <>
                {p.problems.length === 0 ? (
                  <Check ok>{t("Meets every bylaw rule the system checks.")}</Check>
                ) : (
                  p.problems.map((problem) => (
                    <Check key={problem} ok={false}>{problem}</Check>
                  ))
                )}
                <Check ok warn>
                  {t("Guarantor (4.1d)")} <span className="mut">— {t("not tracked by the system yet; check on paper")}</span>
                </Check>
              </>
            ) : null}
          </section>
          {p && (
            <section className="card pad">
              <h2 style={{ marginBottom: 12 }}>{t("Repayment preview")}</h2>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: 14, marginBottom: 14 }}>
                <div>
                  <div className="mut" style={{ fontSize: 13 }}>{t("Monthly instalment")}</div>
                  <div style={{ fontSize: 24, fontWeight: 700 }}>{taka(p.instalment_paisa, { decimals: false })}</div>
                </div>
                <div>
                  <div className="mut" style={{ fontSize: 13 }}>{t("Total interest")}</div>
                  <div style={{ fontSize: 24, fontWeight: 700 }}>{taka(p.total_interest_paisa, { decimals: false })}</div>
                </div>
              </div>
              <div className="tbl-wrap">
                <table className="t">
                  <thead>
                    <tr><th>{t("Due")}</th><th className="num">{t("Interest")}</th><th className="num">{t("Principal")}</th><th className="num">{t("Balance")}</th></tr>
                  </thead>
                  <tbody>
                    {p.rows.slice(0, 4).map((r) => (
                      <tr key={r.month}>
                        <td>{dateLabel(r.due_on)}</td>
                        <td className="num">{taka(r.interest_paisa)}</td>
                        <td className="num">{taka(r.principal_paisa)}</td>
                        <td className="num">{taka(r.balance_after_paisa)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <div className="mut" style={{ fontSize: 12, marginTop: 8 }}>
                {t("Calculated by the server with the samity's bylaw: {rate}% a year on the remaining principal.", { rate: p.annual_rate_bp / 100 })}
              </div>
            </section>
          )}
        </div>
      </div>
    </>
  );
}
