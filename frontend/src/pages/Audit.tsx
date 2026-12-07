import { useState } from "react";
import { Empty, ErrorState, Loading, PageHead, Pager } from "../components/ui";
import { api } from "../lib/api";
import { useI18n } from "../lib/i18n";
import type { AuditLog, Page } from "../lib/types";
import { useAsync } from "../lib/useAsync";

const SIZE = 50;
const ENTITIES = ["", "member", "loan", "transaction", "user", "samity", "bylaw", "import", "payment"];

function show(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

/** Who changed what: every edit outside the money ledger, with before and after. */
export function Audit() {
  const { t, locale } = useI18n();
  const [page, setPage] = useState(1);
  const [entity, setEntity] = useState("");
  const logs = useAsync(() => api.get<Page<AuditLog>>("/audit", { entity: entity || undefined, page, size: SIZE }), [entity, page]);

  return (
    <>
      <PageHead title={t("Audit log")} sub={t("Every change to members, loans, logins and settings: who, when, and what it was before.")} />
      <label className="flt mb" style={{ flexDirection: "row", alignItems: "center", gap: 8, fontSize: 14 }}>
        {t("Show")}
        <select className="inp" style={{ height: 40, width: "auto" }} value={entity} onChange={(e) => { setEntity(e.target.value); setPage(1); }}>
          {ENTITIES.map((e) => <option key={e} value={e}>{e ? t(e) : t("Everything")}</option>)}
        </select>
      </label>
      {logs.loading && !logs.data ? (
        <Loading />
      ) : !logs.data ? (
        <ErrorState error={logs.error} onRetry={logs.reload} />
      ) : logs.data.items.length === 0 ? (
        <Empty title={t("No changes recorded yet.")} />
      ) : (
        <section className="card">
          <div className="tbl-wrap">
            <table className="t resp">
              <thead>
                <tr><th>{t("When")}</th><th>{t("Who")}</th><th>{t("What")}</th><th>{t("Change")}</th></tr>
              </thead>
              <tbody>
                {logs.data.items.map((log) => {
                  const keys = [...new Set([...Object.keys(log.before ?? {}), ...Object.keys(log.after ?? {})])].slice(0, 6);
                  return (
                    <tr key={log.id}>
                      <td className="lead" style={{ whiteSpace: "nowrap" }}>
                        {new Date(log.created_at).toLocaleString(locale, { dateStyle: "medium", timeStyle: "short" })}
                      </td>
                      <td data-label={t("Who")}>{log.actor_name ?? t("System")}</td>
                      <td data-label={t("What")}>
                        <b>{t(log.action)}</b> {t(log.entity)}{log.entity_id ? ` #${log.entity_id}` : ""}
                      </td>
                      <td data-label={t("Change")} style={{ fontSize: 13 }}>
                        {keys.map((k) => (
                          <div key={k}>
                            <span className="mut">{k}:</span>{" "}
                            {log.before && k in log.before && <s className="mut">{show(log.before[k])}</s>}
                            {log.before && log.after && k in log.before && k in log.after && " → "}
                            {log.after && k in log.after && <span>{show(log.after[k])}</span>}
                          </div>
                        ))}
                        {log.request_id && <div className="mut" style={{ fontSize: 11 }}>{t("Request")} {log.request_id.slice(0, 12)}</div>}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <Pager page={page} size={SIZE} total={logs.data.total} onPage={setPage} />
        </section>
      )}
    </>
  );
}
