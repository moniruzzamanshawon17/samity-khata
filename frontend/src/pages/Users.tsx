import { useState, type FormEvent } from "react";
import { Alert, Chip, Empty, ErrorState, Loading, Modal, PageHead, Pager } from "../components/ui";
import { api, errorText } from "../lib/api";
import { useAuth } from "../lib/auth";
import { dateLabel } from "../lib/format";
import { useI18n } from "../lib/i18n";
import type { Page, Role, User } from "../lib/types";
import { useAsync } from "../lib/useAsync";

const SIZE = 20;
const ROLE: Record<Role, string> = { superadmin: "Platform", admin: "Secretary", staff: "Collector", customer: "Member" };

/** The samity's logins: add collectors, promote to secretary, disable someone who left. */
export function Users() {
  const { t } = useI18n();
  const { user: me } = useAuth();
  const [page, setPage] = useState(1);
  const [q, setQ] = useState("");
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);
  const list = useAsync(() => api.get<Page<User>>("/users", { q: q || undefined, page, size: SIZE }), [q, page]);

  async function update(u: User, change: Partial<Pick<User, "role" | "is_active">>) {
    setBusyId(u.id);
    setError(null);
    try {
      await api.patch(`/users/${u.id}`, change);
      list.reload();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusyId(null);
    }
  }

  return (
    <>
      <PageHead title={t("Users")} sub={t("Who can sign in to your samity, and what they can do.")}>
        <button type="button" className="btn pri" onClick={() => setAdding(true)}>+ {t("Add collector or secretary")}</button>
      </PageHead>
      {error && <div className="mb"><Alert>{error}</Alert></div>}
      <label className="search mb" style={{ maxWidth: 360 }}>
        <span className="sr-only">{t("Search users")}</span>
        <input placeholder={t("Search name or email")} value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }} />
      </label>
      {list.loading && !list.data ? (
        <Loading />
      ) : !list.data ? (
        <ErrorState error={list.error} onRetry={list.reload} />
      ) : list.data.items.length === 0 ? (
        <Empty title={t("No users match.")} />
      ) : (
        <section className="card">
          <div className="tbl-wrap">
            <table className="t resp">
              <thead>
                <tr><th>{t("Name")}</th><th>{t("Role")}</th><th>{t("Status")}</th><th>{t("Since")}</th><th><span className="sr-only">{t("Actions")}</span></th></tr>
              </thead>
              <tbody>
                {list.data.items.map((u) => {
                  const self = u.id === me?.id;
                  const manageable = !self && (u.role === "admin" || u.role === "staff");
                  return (
                    <tr key={u.id}>
                      <td className="lead"><span><b>{u.name}</b><span className="mut" style={{ display: "block", fontSize: 12 }}>{u.email}</span></span></td>
                      <td data-label={t("Role")}>{t(ROLE[u.role])}</td>
                      <td data-label={t("Status")}><Chip kind={u.is_active ? "ok" : "bad"}>{u.is_active ? t("Active") : t("Disabled")}</Chip></td>
                      <td data-label={t("Since")}>{dateLabel(u.created_at.slice(0, 10))}</td>
                      <td>
                        <div className="actions" style={{ justifyContent: "flex-end" }}>
                          {manageable && (
                            <button type="button" className="quick" disabled={busyId === u.id}
                              onClick={() => update(u, { role: u.role === "admin" ? "staff" : "admin" })}>
                              {u.role === "admin" ? t("Make collector") : t("Make secretary")}
                            </button>
                          )}
                          {!self && u.role !== "superadmin" && (
                            <button type="button" className="quick" disabled={busyId === u.id}
                              onClick={() => update(u, { is_active: !u.is_active })}>
                              {u.is_active ? t("Disable") : t("Enable")}
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
          <Pager page={page} size={SIZE} total={list.data.total} onPage={setPage} />
        </section>
      )}
      <p className="mut" style={{ fontSize: 13, marginTop: 12 }}>
        {t("Disabling a login signs that person out everywhere at once. Members create their own login and are linked from their member profile.")}
      </p>
      {adding && <AddUser onClose={() => setAdding(false)} onAdded={() => { setAdding(false); list.reload(); }} />}
    </>
  );
}

function AddUser({ onClose, onAdded }: { onClose: () => void; onAdded: () => void }) {
  const { t } = useI18n();
  const [form, setForm] = useState({ name: "", email: "", password: "", role: "staff" as "staff" | "admin" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const short = form.password.length > 0 && form.password.length < 8;

  async function submit(e?: FormEvent) {
    e?.preventDefault();
    if (short || busy) return;
    setBusy(true);
    setError(null);
    try {
      await api.post("/users", form);
      onAdded();
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  }

  return (
    <Modal
      title={t("Add a login")}
      onClose={onClose}
      footer={
        <>
          <button type="button" className="btn" onClick={onClose}>{t("Cancel")}</button>
          <button type="button" className="btn pri" disabled={busy || !form.name || !form.email || !form.password || short} onClick={() => void submit()}>
            {busy ? t("Saving…") : t("Add")}
          </button>
        </>
      }
    >
      <form className="stack" style={{ gap: 14 }} onSubmit={submit}>
        {error && <Alert>{error}</Alert>}
        <div><label className="lbl" htmlFor="u-name">{t("Full name")}</label>
          <input className="inp" id="u-name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} data-autofocus /></div>
        <div><label className="lbl" htmlFor="u-email">{t("Email")}</label>
          <input className="inp" id="u-email" type="email" value={form.email} onChange={(e) => setForm({ ...form, email: e.target.value })} /></div>
        <div><label className="lbl" htmlFor="u-pw">{t("Temporary password")}</label>
          <input className="inp" id="u-pw" type="password" autoComplete="new-password" value={form.password} aria-invalid={short}
            aria-describedby="u-pw-hint" onChange={(e) => setForm({ ...form, password: e.target.value })} />
          <div className={short ? "emsg" : "hint"} id="u-pw-hint">{t("At least 8 characters. Ask them to change it after signing in.")}</div></div>
        <div><label className="lbl" htmlFor="u-role">{t("Role")}</label>
          <select className="inp" id="u-role" value={form.role} onChange={(e) => setForm({ ...form, role: e.target.value as "staff" | "admin" })}>
            <option value="staff">{t("Collector")}</option>
            <option value="admin">{t("Secretary")}</option>
          </select></div>
        <button type="submit" hidden />
      </form>
    </Modal>
  );
}
