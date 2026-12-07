import { describe, expect, it } from "vitest";
import { displayStates, paidCount } from "../loan";
import type { Loan, ScheduleRow } from "../types";

const row = (month: number, state: ScheduleRow["state"]): ScheduleRow => ({
  month, due_on: `2026-0${month}-10`, payment_paisa: 100, interest_paisa: 1, principal_paisa: 99, balance_after_paisa: 0, state,
});

describe("displayStates", () => {
  it("uses the server's states and marks the first unpaid one as next", () => {
    const rows = [row(1, "paid"), row(2, "overdue"), row(3, "due"), row(4, "upcoming"), row(5, "upcoming")];
    expect(displayStates(rows)).toEqual(["paid", "overdue", "next", "upcoming", "upcoming"]);
  });

  it("treats a row without a state (old API) as upcoming", () => {
    expect(displayStates([row(1, undefined), row(2, undefined)])).toEqual(["next", "upcoming"]);
  });
});

describe("paidCount", () => {
  const loan = { status: "active", term_months: 6, instalment_paisa: 100, repaid_paisa: 250 } as Loan;
  it("counts paid rows when the server sent states", () => {
    expect(paidCount(loan, [row(1, "paid"), row(2, "paid"), row(3, "due")])).toBe(2);
  });
  it("estimates from the amount repaid otherwise", () => {
    expect(paidCount(loan)).toBe(2);
    expect(paidCount({ ...loan, status: "closed" })).toBe(6);
  });
});
