import { useState, type FormEvent } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import logoUrl from "../assets/brand/samity-khata-logo.svg";
import { Alert } from "../components/ui";
import { api, errorText } from "../lib/api";
import { useI18n } from "../lib/i18n";
import { AuthHero, LangPills } from "./Login";

function AuthCard({ title, sub, children }: { title: string; sub: string; children: React.ReactNode }) {
  return (
    <div className="auth">
      <AuthHero />
      <div className="auth-form-wrap">
        <div className="auth-form">
          <Link to="/" className="auth-logo">
            <img src={logoUrl} alt="Samity Khata" />
          </Link>
          <div>
            <h2 className="auth-h" style={{ fontSize: 28, marginBottom: 6 }}>{title}</h2>
            <p className="mut auth-sub" style={{ margin: 0 }}>{sub}</p>
          </div>
          {children}
          <LangPills />
        </div>
      </div>
    </div>
  );
}

/** Step 1: ask for a reset link by email. The answer is the same whether or not the email is registered. */
export function ForgotPassword() {
  const { t } = useI18n();
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.post("/auth/password/forgot", { email: email.trim() }, { auth: false });
      setSent(true);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthCard title={t("Reset your password")} sub={t("We'll email you a link to choose a new password.")}>
      {sent ? (
        <Alert kind="ok">{t("If that email is registered, a reset link is on its way. It works once, for 30 minutes.")}</Alert>
      ) : (
        <form className="stack" style={{ gap: 16 }} onSubmit={submit}>
          {error && <Alert>{error}</Alert>}
          <div>
            <label className="lbl" htmlFor="fp-email">{t("Email")}</label>
            <input className="inp" id="fp-email" type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </div>
          <button className="btn pri lg" type="submit" disabled={busy || !email}>
            {busy ? t("Sending…") : t("Send reset link")}
          </button>
        </form>
      )}
      <p className="auth-more">
        <Link to="/login">{t("Back to sign in")}</Link>
      </p>
    </AuthCard>
  );
}

/** Step 2: the link from the email lands here with ?token=. */
export function ResetPassword() {
  const { t } = useI18n();
  const nav = useNavigate();
  const [params] = useSearchParams();
  const token = params.get("token") ?? "";
  const [password, setPassword] = useState("");
  const [again, setAgain] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const tooShort = password.length > 0 && password.length < 8;
  const mismatch = again.length > 0 && again !== password;

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (tooShort || mismatch || !password) return;
    setBusy(true);
    setError(null);
    try {
      await api.post("/auth/password/reset", { token, new_password: password }, { auth: false });
      nav("/login", { replace: true, state: { reset: true } });
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  }

  if (!token)
    return (
      <AuthCard title={t("Reset your password")} sub="">
        <Alert>{t("This reset link is invalid or has expired")}</Alert>
        <Link to="/forgot-password">{t("Ask for a new link")}</Link>
      </AuthCard>
    );

  return (
    <AuthCard title={t("Choose a new password")} sub={t("At least 8 characters. You'll be signed out everywhere else.")}>
      <form className="stack" style={{ gap: 16 }} onSubmit={submit} noValidate>
        {error && (
          <Alert>
            {error} <Link to="/forgot-password">{t("Ask for a new link")}</Link>
          </Alert>
        )}
        <div>
          <label className="lbl" htmlFor="np">{t("New password")}</label>
          <input
            className="inp" id="np" type="password" autoComplete="new-password" value={password}
            aria-invalid={tooShort} aria-describedby="np-err" onChange={(e) => setPassword(e.target.value)}
          />
          {tooShort && <div className="emsg" id="np-err">{t("Use at least 8 characters")}</div>}
        </div>
        <div>
          <label className="lbl" htmlFor="np2">{t("Repeat new password")}</label>
          <input
            className="inp" id="np2" type="password" autoComplete="new-password" value={again}
            aria-invalid={mismatch} aria-describedby="np2-err" onChange={(e) => setAgain(e.target.value)}
          />
          {mismatch && <div className="emsg" id="np2-err">{t("The passwords don't match")}</div>}
        </div>
        <button className="btn pri lg" type="submit" disabled={busy || !password || tooShort || mismatch || again !== password}>
          {busy ? t("Saving…") : t("Set new password")}
        </button>
      </form>
    </AuthCard>
  );
}
