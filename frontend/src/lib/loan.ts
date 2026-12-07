import type { Loan, ScheduleRow } from "./types";

/*
 * Loan display helpers. The bylaw money math (interest, EMI, eligibility,
 * ceiling, overdue after the 15-day grace) lives only on the server:
 * POST /loans/preview for a new loan, and each schedule row's `state` for an
 * issued one. Nothing here decides a rule; it only decides how to show it.
 */

/** Clause 4.8: the terms a loan can have (also enforced by the API). */
export const TERMS = [6, 12, 18, 24] as const;

export type RowState = "paid" | "next" | "due" | "overdue" | "upcoming";

/**
 * The server's state per row, with the first unpaid, not-overdue row marked
 * "next" so the screen can highlight what to pay.
 */
export function displayStates(rows: ScheduleRow[]): RowState[] {
  let nextMarked = false;
  return rows.map((r) => {
    const state = r.state ?? "upcoming";
    if (state === "paid" || state === "overdue") return state;
    if (!nextMarked) {
      nextMarked = true;
      return "next";
    }
    return state;
  });
}

/** Instalments covered so far, for a progress bar (display only). */
export function paidCount(loan: Loan, rows?: ScheduleRow[]): number {
  if (loan.status === "closed") return loan.term_months;
  if (rows?.some((r) => r.state)) return rows.filter((r) => r.state === "paid").length;
  if (loan.instalment_paisa <= 0) return 0;
  return Math.min(loan.term_months, Math.floor(loan.repaid_paisa / loan.instalment_paisa));
}
