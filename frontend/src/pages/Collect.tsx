import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { MemberPicker } from "../components/MemberPicker";
import { forgetOverdue } from "../components/NavParts";
import { Alert, Chip, ErrorState, Loading, PageHead } from "../components/ui";
import { api, errorText, fetchAll, newIdempotencyKey } from "../lib/api";
import { useAuth } from "../lib/auth";
import { getBalance, loadMembers } from "../lib/data";
import { dateLabel, paisaToInput, taka, takaToPaisa, todayIso } from "../lib/format";
import { useI18n } from "../lib/i18n";
import { discard, enqueue, isOffline, onQueueChange, pending, syncQueue, type QueuedEntry } from "../lib/offlineQueue";
import type { Balance, Loan, Member, Transaction, TransactionInput, TransactionPage } from "../lib/types";
import { useAsync } from "../lib/useAsync";

type Kind = TransactionInput["type"];
const KINDS: Kind[] = ["deposit", "repayment", "withdrawal"];
const KIND_LABEL: Record<Kind, string> = { deposit: "Deposit", repayment: "Repayment", withdrawal: "Withdrawal" };

/** Entries waiting on this phone for a connection. */
function useQueue() {
  const [items, setItems] = useState<QueuedEntry[]>([]);
  useEffect(() => {
    const load = () => void pending().then(setItems).catch(() => setItems([]));
    load();
    return onQueueChange(load);
  }, []);
  return items;
}

export function Collect() {
  const { user, is } = useAuth();
  const { t } = useI18n();
  const [params] = useSearchParams();
  const members = useAsync(loadMembers, []);
  const [member, setMember] = useState<Member | null>(null);
  // Only known types from the URL; a collector can never land on "withdrawal".
  const fromUrl = params.get("type") as Kind | null;
  const [type, setType] = useState<Kind>(
    fromUrl && KINDS.includes(fromUrl) && (fromUrl !== "withdrawal" || is("admin")) ? fromUrl : "deposit",
  );
  const [amount, setAmount] = useState("");
  const [date, setDate] = useState(todayIso());
  const [loanId, setLoanId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState<{ text: string; kind: "ok" | "warn" } | null>(null);
  const [busy, setBusy] = useState(false);
  const [refresh, setRefresh] = useState(0);
  const queue = useQueue();
  // When queued entries go out (e.g. the network came back), refresh today's list.
  const queued = useRef(queue.length);
  useEffect(() => {
    if (queue.length < queued.current) setRefresh((r) => r + 1);
    queued.current = queue.length;
  }, [queue.length]);
  // One key per entry: a retry of the same entry reuses it, so the server can't record it twice.
  const attempt = useRef<{ signature: string; key: string } | null>(null);
  const inFlight = useRef(false);

  // Preselect from ?member= (links from profile / loan pages).
  useEffect(() => {
    const id = Number(params.get("member"));
    if (id && members.data && !member) setMember(members.data.find((m) => m.id === id) ?? null);
  }, [members.data, params, member]);

  const snap = useAsync(async (): Promise<{ balance: Balance; loans: Loan[] } | null> => {
    if (!member) return null;
    const [balance, loans] = await Promise.all([getBalance(member.id), fetchAll<Loan>("/loans", { member_id: member.id })]);
    return { balance, loans: loans.filter((l) => l.status !== "closed") };
  }, [member?.id, refresh]);

  // Only this collector's entries today, totalled by the server.
  const today = useAsync(
    () =>
      user
        ? api.get<TransactionPage>("/transactions", { recorded_by: user.id, from: todayIso(), to: todayIso(), size: 100 })
        : Promise.resolve(null),
    [refresh, user?.id],
  );

  const openLoans = snap.data?.loans ?? [];
  const loan = openLoans.find((l) => l.id === loanId) ?? openLoans[0] ?? null;
  const monthly = snap.data?.balance.monthly_deposit_paisa ?? null;

  // Sensible default amount when member / type changes.
  useEffect(() => {
    if (!snap.data) return;
    if (type === "deposit" && monthly) setAmount(paisaToInput(monthly));
    else if (type === "repayment" && loan) setAmount(paisaToInput(loan.due_now_paisa || loan.instalment_paisa));
    else setAmount("");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [snap.data, type, loan?.id]);

  const quick = useMemo(() => {
    if (type === "deposit" && monthly)
      return [1, 2, 3].map((n) => ({
        label: t(n > 1 ? "{amount} ({n} months)" : "{amount} (1 month)", { amount: taka(monthly * n, { decimals: false }), n }),
        paisa: monthly * n,
      }));
    if (type === "repayment" && loan)
      return [
        { label: t("{amount} instalment", { amount: taka(loan.instalment_paisa, { decimals: false }) }), paisa: loan.instalment_paisa },
        ...(loan.due_now_paisa > 0 ? [{ label: t("{amount} due now", { amount: taka(loan.due_now_paisa, { decimals: false }) }), paisa: loan.due_now_paisa }] : []),
        { label: t("Close loan {amount}", { amount: taka(loan.outstanding_paisa) }), paisa: loan.outstanding_paisa },
      ];
    if (type === "withdrawal" && snap.data)
      return [{ label: t("Max {amount}", { amount: taka(snap.data.balance.max_withdrawal_paisa) }), paisa: snap.data.balance.max_withdrawal_paisa }];
    return [];
  }, [type, loan, monthly, snap.data, t]);

  const paisa = takaToPaisa(amount);
  // The same limits the server enforces, checked early so the collector sees them at once.
  const amountError = (() => {
    if (!amount) return null;
    if (!paisa) return t("Enter an amount in taka, e.g. 500 or 1777.50");
    if (type === "withdrawal" && snap.data && paisa > snap.data.balance.max_withdrawal_paisa)
      return t("At most {amount} can be withdrawn now (Clause 3.5)", { amount: taka(snap.data.balance.max_withdrawal_paisa) });
    if (type === "repayment" && loan && paisa > loan.outstanding_paisa)
      return t("More than the {amount} needed to close the loan", { amount: taka(loan.outstanding_paisa) });
    return null;
  })();
  const dateError = date > todayIso() ? t("The date can't be in the future") : !date ? t("Choose a date") : null;
  const canSave = !!member && !!paisa && !amountError && !dateError && !busy && (type !== "repayment" || !!loan);

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!member || !paisa || !canSave || inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setError(null);
    setSaved(null);
    const body: TransactionInput = {
      member_id: member.id,
      type,
      amount_paisa: paisa,
      occurred_on: date,
      loan_id: type === "repayment" ? (loan?.id ?? null) : null,
    };
    const signature = JSON.stringify(body);
    if (attempt.current?.signature !== signature) attempt.current = { signature, key: newIdempotencyKey() };
    const key = attempt.current.key;
    try {
      const tx = await api.post<Transaction>("/transactions", body, { headers: { "Idempotency-Key": key } });
      attempt.current = null; // the next entry gets a new key
      setSaved({ kind: "ok", text: t("Saved #{id} · {type} {amount} for {name} ({no})", { id: String(tx.id), type: t(KIND_LABEL[type]), amount: taka(tx.amount_paisa), name: member.name, no: member.member_no }) });
      if (type === "repayment") forgetOverdue();
      setRefresh((r) => r + 1);
    } catch (err) {
      if (isOffline(err) && type !== "withdrawal") {
        // No connection: keep it on this phone and send it later, with the same key.
        await enqueue({ key, body, memberName: member.name, queuedAt: Date.now() });
        attempt.current = null;
        setSaved({ kind: "warn", text: t("No connection. {amount} for {name} is saved on this phone and will be sent when you're back online.", { amount: taka(paisa), name: member.name }) });
      } else {
        setError(errorText(err));
      }
    } finally {
      inFlight.current = false;
      setBusy(false);
    }
  }

  const mine = (today.data?.items ?? []).filter((tx) => tx.type !== "reversal" && !tx.reversed_by_id);
  const nameOf = (id: number) => members.data?.find((m) => m.id === id)?.name ?? `#${id}`;

  if (members.loading) return <Loading />;
  if (!members.data) return <ErrorState error={members.error} onRetry={members.reload} />;

  return (
    <>
      <PageHead
        title={t("Record a transaction")}
        bn="লেনদেন"
        sub={t("Entries are final. A mistake is fixed by the secretary with a reversal (Clause 3.4).")}
      />

      {saved && (
        <div className="mb">
          <Alert kind={saved.kind}>{saved.text}</Alert>
        </div>
      )}

      {queue.length > 0 && (
        <section className="card pad mb" aria-live="polite">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
            <h2 style={{ margin: 0 }}>{t("Waiting to send ({n})", { n: queue.length })}</h2>
            <button type="button" className="btn sm" onClick={() => void syncQueue().then(() => setRefresh((r) => r + 1))}>
              {t("Send now")}
            </button>
          </div>
          {queue.map((q) => (
            <div className="kv" key={q.key}>
              <span>
                {q.memberName} · {t(KIND_LABEL[q.body.type])} · {taka(q.body.amount_paisa)}
                {q.lastError && <span className="emsg" style={{ display: "block" }}>{q.lastError}</span>}
              </span>
              {q.lastError && (
                <button type="button" className="quick" onClick={() => void discard(q.key)}>{t("Remove")}</button>
              )}
            </div>
          ))}
        </section>
      )}

      <div className="row">
        <form className="card col-3 stack" style={{ padding: 24, gap: 22 }} onSubmit={submit} noValidate>
          {error && <Alert>{error}</Alert>}
          <div>
            <MemberPicker
              label={t("Member")}
              members={members.data}
              value={member}
              onChange={(m) => {
                setMember(m);
                setSaved(null);
                setLoanId(null);
              }}
            />
          </div>
          <div>
            <span className="lbl" id="type-lbl">{t("Type")}</span>
            <div className="typecards" role="group" aria-labelledby="type-lbl">
              <button type="button" className="typecard" aria-pressed={type === "deposit"} onClick={() => setType("deposit")}>
                <b>{t("Deposit")}</b>{t("Monthly savings")}
              </button>
              <button type="button" className="typecard" aria-pressed={type === "repayment"} onClick={() => setType("repayment")}>
                <b>{t("Repayment")}</b>{t("Loan instalment")}
              </button>
              <button
                type="button"
                className="typecard"
                aria-pressed={type === "withdrawal"}
                disabled={!is("admin")}
                title={is("admin") ? undefined : t("Collectors cannot record withdrawals (Clause 6.2)")}
                onClick={() => setType("withdrawal")}
              >
                <b>{t("Withdrawal")}</b>
                {is("admin") ? t("From savings (Cl. 3.5)") : t("Secretary only")}
              </button>
            </div>
          </div>
          {type === "repayment" && member && snap.data && (
            <div>
              <label className="lbl" htmlFor="ln">{t("Loan")}</label>
              {openLoans.length ? (
                <select className="inp" id="ln" value={loan?.id ?? ""} onChange={(e) => setLoanId(Number(e.target.value))}>
                  {openLoans.map((l) => (
                    <option key={l.id} value={l.id}>
                      {t("Loan #{id}", { id: String(l.id) })} · {taka(l.principal_paisa, { decimals: false })} ·{" "}
                      {t("next due {date}", { date: dateLabel(l.next_due_on) })} · {taka(l.instalment_paisa, { decimals: false })}
                    </option>
                  ))}
                </select>
              ) : (
                <Alert kind="warn">{t("{name} has no open loan.", { name: member.name })}</Alert>
              )}
              <div className="hint">{t("Pays unpaid interest first, then principal. Paying more closes the loan sooner.")}</div>
            </div>
          )}
          <div className="fgrid">
            <div>
              <label className="lbl" htmlFor="amt">{t("Amount")}</label>
              <div className="money">
                <span>Tk</span>
                <input
                  id="amt"
                  inputMode="decimal"
                  value={amount}
                  onChange={(e) => setAmount(e.target.value)}
                  placeholder="0"
                  aria-invalid={!!amountError}
                  aria-describedby={amountError ? "amt-err" : undefined}
                />
              </div>
              {amountError && <div className="emsg" id="amt-err">{amountError}</div>}
              <div className="pills" style={{ marginTop: 8 }}>
                {quick.map((q) => (
                  <button key={q.label} type="button" className="quick" onClick={() => setAmount(paisaToInput(q.paisa))}>
                    {q.label}
                  </button>
                ))}
              </div>
            </div>
            <div>
              <label className="lbl" htmlFor="dt">{t("Date")}</label>
              <input
                className="inp"
                id="dt"
                type="date"
                max={todayIso()}
                value={date}
                onChange={(e) => setDate(e.target.value)}
                aria-invalid={!!dateError}
                aria-describedby="dt-hint"
              />
              <div className={dateError ? "emsg" : "hint"} id="dt-hint">{dateError ?? t("Today or earlier, never a future date.")}</div>
            </div>
          </div>
          <div className="form-foot">
            <button className="btn pri lg" type="submit" disabled={!canSave}>
              {busy ? t("Saving…") : paisa ? t("Save {type} · {amount}", { type: t(KIND_LABEL[type]).toLowerCase(), amount: taka(paisa) }) : t("Save")}
            </button>
          </div>
        </form>

        <div className="col-2 stack">
          {member && (
            <section className="card pad">
              <h2 style={{ marginBottom: 6 }}>{t("{name} at a glance", { name: member.name.split(" ")[0] ?? member.name })}</h2>
              {snap.loading && !snap.data ? (
                <Loading />
              ) : snap.data ? (
                <>
                  <div className="kv"><span className="mut">{t("Savings")}</span><b className="tnum">{taka(snap.data.balance.savings_balance_paisa)}</b></div>
                  <div className="kv">
                    <span className="mut">{t("Unpaid deposits")}</span>
                    <Chip kind={snap.data.balance.unpaid_deposits ? "warn" : "ok"}>{snap.data.balance.unpaid_deposits}</Chip>
                  </div>
                  <div className="kv"><span className="mut">{t("Can withdraw")}</span><b className="tnum">{taka(snap.data.balance.max_withdrawal_paisa)}</b></div>
                  {loan ? (
                    <>
                      <div className="kv">
                        <span className="mut">{t("Loan #{id} due now", { id: String(loan.id) })}</span>
                        <b className="tnum" style={{ color: loan.due_now_paisa ? "var(--bad)" : undefined }}>{taka(loan.due_now_paisa)}</b>
                      </div>
                      <div className="kv">
                        <span className="mut">{t("Next instalment")}</span>
                        <b className="tnum">{taka(loan.instalment_paisa, { decimals: false })} · {dateLabel(loan.next_due_on, undefined, false)}</b>
                      </div>
                    </>
                  ) : (
                    <div className="kv"><span className="mut">{t("Loan")}</span><span className="mut">{t("none open")}</span></div>
                  )}
                  <Link to={`/members/${member.id}`} style={{ fontSize: 14, fontWeight: 600 }}>{t("Open profile →")}</Link>
                </>
              ) : (
                <ErrorState error={snap.error} onRetry={snap.reload} />
              )}
            </section>
          )}
          <section className="card pad">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline" }}>
              <h2 style={{ marginBottom: 6 }}>{t("My collections today")}</h2>
              <b className="tnum">{taka(today.data?.totals.in_paisa ?? 0, { decimals: false })}</b>
            </div>
            {today.error ? (
              <ErrorState error={today.error} onRetry={today.reload} />
            ) : mine.length === 0 ? (
              <div className="mut" style={{ fontSize: 14, padding: "8px 0" }}>{t("Nothing recorded by you today yet.")}</div>
            ) : (
              mine.map((tx) => (
                <div className="kv" key={tx.id}>
                  <span>{nameOf(tx.member_id)} · {t(KIND_LABEL[tx.type as Kind] ?? tx.type)}</span>
                  <span className="tnum">{taka(tx.amount_paisa, { decimals: false })}</span>
                </div>
              ))
            )}
          </section>
        </div>
      </div>
    </>
  );
}
