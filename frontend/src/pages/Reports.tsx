import { useState } from "react";
import { Alert, Chip, ErrorState, Loading, PageHead } from "../components/ui";
import { api, download, errorText } from "../lib/api";
import { invalidate } from "../lib/data";
import { phone, todayIso } from "../lib/format";
import { useI18n } from "../lib/i18n";
import type { ImportResult, PendingReminder } from "../lib/types";
import { useAsync } from "../lib/useAsync";

/** The secretary's monthly paperwork: the khata in Excel, importing a register, SMS reminders. */
export function Reports() {
  const { t } = useI18n();
  return (
    <>
      <PageHead title={t("Reports")} sub={t("Monthly khata, importing an existing register, and SMS reminders.")} />
      <div className="stack" style={{ gap: 20 }}>
        <KhataDownload />
        <MemberImport />
        <Reminders />
      </div>
    </>
  );
}

function KhataDownload() {
  const { t } = useI18n();
  const [month, setMonth] = useState(todayIso().slice(0, 7));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function get() {
    setBusy(true);
    setError(null);
    try {
      await download("/reports/khata.xlsx", { month }, `khata-${month}.xlsx`);
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card pad">
      <h2>{t("Monthly khata (Excel)")}</h2>
      <p className="mut" style={{ fontSize: 14 }}>
        {t("Every member's deposits, savings, unpaid months and loan, plus every entry of the month. Opens in Excel or Google Sheets.")}
      </p>
      {error && <Alert>{error}</Alert>}
      <div className="actions" style={{ alignItems: "flex-end" }}>
        <div>
          <label className="lbl" htmlFor="kh-month">{t("Month")}</label>
          <input className="inp" id="kh-month" type="month" max={todayIso().slice(0, 7)} value={month} onChange={(e) => setMonth(e.target.value)} />
        </div>
        <button type="button" className="btn pri" disabled={busy || !month} onClick={get}>
          {busy ? t("Preparing…") : t("Download .xlsx")}
        </button>
      </div>
    </section>
  );
}

function MemberImport() {
  const { t } = useI18n();
  const [file, setFile] = useState<File | null>(null);
  const [result, setResult] = useState<ImportResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function send(dryRun: boolean) {
    if (!file) return;
    setBusy(true);
    setError(null);
    const form = new FormData();
    form.append("file", file);
    form.append("dry_run", String(dryRun));
    try {
      const r = await api.upload<ImportResult>("/imports/members", form);
      setResult(r);
      if (!dryRun) invalidate();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  const problems = result?.rows.filter((r) => r.errors.length > 0) ?? [];

  return (
    <section className="card pad">
      <h2>{t("Import members from Excel")}</h2>
      <ol className="mut" style={{ fontSize: 14, paddingLeft: 20, lineHeight: 1.6 }}>
        <li>
          <button type="button" className="linkbtn" style={{ padding: 0 }}
            onClick={() => void download("/imports/members/template.xlsx", undefined, "members-template.xlsx").catch((e) => setError(errorText(e)))}>
            {t("Download the template")}
          </button>{" "}
          {t("and copy your register into it (one member per row).")}
        </li>
        <li>{t("Check it: every problem is listed with its row number. Nothing is saved.")}</li>
        <li>{t("Import: all rows are saved together, or none if any row has a problem.")}</li>
      </ol>
      {error && <Alert>{error}</Alert>}
      <div className="actions" style={{ alignItems: "flex-end" }}>
        <div>
          <label className="lbl" htmlFor="imp-file">{t("Excel file (.xlsx)")}</label>
          <input id="imp-file" type="file" accept=".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            onChange={(e) => { setFile(e.target.files?.[0] ?? null); setResult(null); }} />
        </div>
        <button type="button" className="btn" disabled={!file || busy} onClick={() => void send(true)}>{t("Check file")}</button>
        <button type="button" className="btn pri" disabled={!file || busy || !result?.dry_run || problems.length > 0 || result.valid_rows === 0}
          onClick={() => void send(false)}>
          {result?.dry_run && problems.length === 0 ? t("Import {n} members", { n: result.valid_rows }) : t("Import")}
        </button>
      </div>
      {busy && <Loading />}
      {result && !result.dry_run && (
        <Alert kind="ok">{t("Imported {n} members.", { n: result.created })}</Alert>
      )}
      {result?.dry_run && (
        <div aria-live="polite" style={{ marginTop: 12 }}>
          <p>
            <Chip kind={problems.length ? "bad" : "ok"}>{t("{ok} of {total} rows ready", { ok: result.valid_rows, total: result.total_rows })}</Chip>
          </p>
          {problems.length > 0 && (
            <div className="tbl-wrap">
              <table className="t">
                <thead><tr><th>{t("Row")}</th><th>{t("Member no.")}</th><th>{t("Name")}</th><th>{t("Problems")}</th></tr></thead>
                <tbody>
                  {problems.map((r) => (
                    <tr key={r.row}>
                      <td>{r.row}</td><td>{r.member_no ?? "—"}</td><td>{r.name ?? "—"}</td>
                      <td><ul style={{ margin: 0, paddingLeft: 18 }}>{r.errors.map((e) => <li key={e}>{e}</li>)}</ul></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </section>
  );
}

function Reminders() {
  const { t } = useI18n();
  const list = useAsync(() => api.get<PendingReminder[]>("/reminders"), []);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function sendAll() {
    setBusy(true);
    setError(null);
    try {
      const r = await api.post<{ sent: number; failed: number }>("/reminders/send");
      setDone(t("Sent {sent}, failed {failed}. Failed ones are retried by the daily job.", { sent: r.sent, failed: r.failed }));
      list.reload();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card pad">
      <h2>{t("SMS reminders")}</h2>
      <p className="mut" style={{ fontSize: 14 }}>
        {t("Instalments due in the next 3 days, and overdue ones. A daily job sends them automatically; each reminder is sent only once.")}
      </p>
      {done && <Alert kind="ok">{done}</Alert>}
      {error && <Alert>{error}</Alert>}
      {list.loading ? (
        <Loading />
      ) : !list.data ? (
        <ErrorState error={list.error} onRetry={list.reload} />
      ) : list.data.length === 0 ? (
        <p className="mut">{t("No reminders to send right now.")}</p>
      ) : (
        <>
          {list.data.map((r) => (
            <div className="kv" key={`${r.member_id}-${r.kind}`} style={{ alignItems: "flex-start" }}>
              <span>
                <Chip kind={r.kind === "instalment_overdue" ? "bad" : "warn"}>{r.kind === "instalment_overdue" ? t("Overdue") : t("Due soon")}</Chip>{" "}
                <span className="bn" style={{ fontSize: 14 }}>{r.body}</span>
              </span>
              <span className="mut tnum">{phone(r.phone)}</span>
            </div>
          ))}
          <button type="button" className="btn pri" style={{ marginTop: 12 }} disabled={busy} onClick={sendAll}>
            {busy ? t("Sending…") : t("Send {n} now", { n: list.data.length })}
          </button>
        </>
      )}
    </section>
  );
}
