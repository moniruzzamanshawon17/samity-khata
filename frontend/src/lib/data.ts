import { api, fetchAll } from "./api";
import type { Balance, Member, MyMembership, Samity, Transaction, Loan } from "./types";

// Small in-memory cache for lists many screens need (member names, the samity).
// Call invalidate() after a write that changes them; logout calls it too, so
// the next person to sign in on this device never sees the previous one's data.
let membersP: Promise<Member[]> | null = null;
let samitiesP: Promise<Samity[]> | null = null;

export function loadMembers(): Promise<Member[]> {
  if (!membersP) membersP = fetchAll<Member>("/members").catch((e) => ((membersP = null), Promise.reject(e)));
  return membersP;
}

export function loadSamities(): Promise<Samity[]> {
  if (!samitiesP) samitiesP = fetchAll<Samity>("/samities").catch((e) => ((samitiesP = null), Promise.reject(e)));
  return samitiesP;
}

export function invalidate() {
  membersP = null;
  samitiesP = null;
}

export async function memberMap(): Promise<Map<number, Member>> {
  const list = await loadMembers();
  return new Map(list.map((m) => [m.id, m]));
}

export const getBalance = (id: number) => api.get<Balance>(`/members/${id}/balance`);

/** The member app's data: the member's own record, balance, loan and history. */
export interface MyAccount {
  member: Member | null;
  balance: Balance | null;
  /** The open loan, else the most recent one. */
  loan: Loan | null;
  transactions: Transaction[];
}

export async function loadMyAccount(): Promise<MyAccount> {
  const { memberships } = await api.get<{ memberships: MyMembership[] }>("/me/account");
  const first = memberships[0];
  if (!first) return { member: null, balance: null, loan: null, transactions: [] };
  const loans = [...first.loans].sort((a, b) => b.id - a.id);
  const loan = loans.find((l) => l.status !== "closed") ?? loans[0] ?? null;
  const transactions = await fetchAll<Transaction>("/transactions", { member_id: first.member.id });
  return { member: first.member, balance: first.balance, loan, transactions };
}
