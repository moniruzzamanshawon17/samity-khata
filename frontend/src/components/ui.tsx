import { Component, useId, useRef, type ErrorInfo, type ReactNode } from "react";
import { useFocusTrap } from "./focusTrap";
import { Icon } from "./Icon";
import type { LoanStatus, TxType } from "../lib/types";
import { useI18n } from "../lib/i18n";

export function Alert({ kind = "bad", children }: { kind?: "ok" | "bad" | "warn" | "neu"; children: ReactNode }) {
  return (
    <div className={`alert ${kind}`} role={kind === "bad" ? "alert" : "status"}>
      <Icon name={kind === "ok" ? "check" : "alert"} size={18} />
      <div>{children}</div>
    </div>
  );
}

export function Loading({ label }: { label?: string }) {
  const { t } = useI18n();
  return (
    <div className="loading" role="status">
      <span className="spinner" />
      {label ?? t("Loading…")}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="empty">
      <b>{title}</b>
      {children}
    </div>
  );
}

export function Chip({ kind = "neu", children }: { kind?: "ok" | "warn" | "bad" | "neu" | "blu"; children: ReactNode }) {
  return <span className={`chip ${kind}`}>{children}</span>;
}

const TX_KIND: Record<TxType, "ok" | "warn" | "bad" | "neu"> = {
  deposit: "ok",
  withdrawal: "warn",
  repayment: "neu",
  reversal: "bad",
};
const TX_LABEL: Record<TxType, string> = { deposit: "Deposit", withdrawal: "Withdrawal", repayment: "Repayment", reversal: "Reversal" };

export function TxChip({ type, extra }: { type: TxType; extra?: string }) {
  const { t } = useI18n();
  return (
    <Chip kind={TX_KIND[type]}>
      {t(TX_LABEL[type])}
      {extra ? ` · ${extra}` : ""}
    </Chip>
  );
}

export function LoanChip({ status }: { status: LoanStatus }) {
  const { t } = useI18n();
  const kind = status === "overdue" ? "bad" : status === "closed" ? "ok" : "neu";
  return <Chip kind={kind}>{t(status.charAt(0).toUpperCase() + status.slice(1))}</Chip>;
}

export function Bar({ pct, small }: { pct: number; small?: boolean }) {
  const v = Math.max(0, Math.min(100, pct));
  return (
    <div className={`bar${small ? " sm" : ""}`} role="progressbar" aria-valuenow={Math.round(v)} aria-valuemin={0} aria-valuemax={100}>
      <div style={{ width: `${v}%` }} />
    </div>
  );
}

export function Modal({
  title,
  children,
  onClose,
  footer,
}: {
  title: string;
  children: ReactNode;
  onClose: () => void;
  footer: ReactNode;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const titleId = useId();
  useFocusTrap(ref, onClose);
  return (
    <div className="overlay">
      {/* Clicking the dim backdrop closes the dialog; keyboard users have Escape. */}
      <div className="overlay-hit" onClick={onClose} aria-hidden="true" />
      <div className="modal" role="dialog" aria-modal="true" aria-labelledby={titleId} ref={ref}>
        <h2 id={titleId}>{title}</h2>
        {children}
        <div className="actions" style={{ justifyContent: "flex-end", marginTop: 8 }}>
          {footer}
        </div>
      </div>
    </div>
  );
}

/** A failed load, with a way to try again. */
export function ErrorState({ error, onRetry }: { error: string | null; onRetry?: () => void }) {
  const { t } = useI18n();
  return (
    <Alert>
      <span>{error ?? t("Could not load this page.")}</span>
      {onRetry ? (
        <button type="button" className="btn sm" style={{ marginLeft: 12 }} onClick={onRetry}>
          {t("Try again")}
        </button>
      ) : null}
    </Alert>
  );
}

/** Catches a crash while drawing a page, so one broken screen isn't a blank white app. */
export class ErrorBoundary extends Component<{ children: ReactNode; resetKey?: unknown }, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("Screen crashed", error, info.componentStack);
  }

  componentDidUpdate(prev: { resetKey?: unknown }) {
    // Navigating to another page clears the error.
    if (this.state.failed && prev.resetKey !== this.props.resetKey) this.setState({ failed: false });
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return <CrashNotice />;
  }
}

function CrashNotice() {
  const { t } = useI18n();
  return (
    <div className="empty" role="alert" style={{ margin: "48px auto", maxWidth: 420 }}>
      <b>{t("Something went wrong on this screen.")}</b>
      <p className="mut">{t("Your data is safe. Reload the page to continue.")}</p>
      <button type="button" className="btn pri" onClick={() => window.location.reload()}>
        {t("Reload")}
      </button>
    </div>
  );
}

export function Pager({
  page,
  size,
  total,
  onPage,
}: {
  page: number;
  size: number;
  total: number;
  onPage: (p: number) => void;
}) {
  const { t, locale } = useI18n();
  const pages = Math.max(1, Math.ceil(total / size));
  const from = total === 0 ? 0 : (page - 1) * size + 1;
  const to = Math.min(total, page * size);
  return (
    <div className="pager">
      <span className="mut">{t("Showing {from}–{to} of {total}", { from, to, total })}</span>
      <div className="pg">
        <button className="pgb" type="button" disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label={t("Previous page")}>
          ‹
        </button>
        <span className="mut" style={{ padding: "0 8px" }}>
          {page.toLocaleString(locale)} / {pages.toLocaleString(locale)}
        </span>
        <button className="pgb" type="button" disabled={page >= pages} onClick={() => onPage(page + 1)} aria-label={t("Next page")}>
          ›
        </button>
      </div>
    </div>
  );
}

export function PageHead({ title, bn, sub, children }: { title: string; bn?: string; sub?: ReactNode; children?: ReactNode }) {
  return (
    <div className="phead">
      <div>
        <h1 className="ptitle">
          {title}
          {bn ? <small className="bn">{bn}</small> : null}
        </h1>
        {sub ? <p className="psub">{sub}</p> : null}
      </div>
      {children ? <div className="actions">{children}</div> : null}
    </div>
  );
}
