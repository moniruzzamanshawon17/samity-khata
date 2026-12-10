// Mirrors the backend's Pydantic response schemas. Money is always paisa (1 taka = 100 paisa).

export type Role = "superadmin" | "admin" | "staff" | "customer";

export interface User {
  id: number;
  name: string;
  email: string;
  role: Role;
  samity_id: number | null;
  is_active: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
}

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  size: number;
}

export interface Samity {
  id: number;
  name: string;
  union: string;
  monthly_deposit_paisa: number;
  bylaw_document_id: number | null;
  plan: SamityPlan;
  created_at: string;
  updated_at: string;
}

export type SamityPlan = "khata" | "samity" | "branch";

export type MemberStatus = "active" | "inactive";

export interface Member {
  id: number;
  samity_id: number;
  member_no: string;
  name: string;
  phone: string;
  user_id: number | null;
  joined_on: string;
  status: MemberStatus;
  created_at: string;
  updated_at: string;
  /** Only with ?include=summary. */
  summary?: MemberSummary | null;
}

export interface MemberSummary {
  savings_balance_paisa: number;
  unpaid_deposits: number;
  bylaw_status: string;
  open_loan: { id: number; status: LoanStatus; principal_outstanding_paisa: number; due_now_paisa: number } | null;
}

export interface MemberInput {
  samity_id?: number;
  member_no?: string;
  name?: string;
  phone?: string;
  user_id?: number | null;
  joined_on?: string;
  status?: MemberStatus;
}

export interface Balance {
  member_id: number;
  total_deposits_paisa: number;
  total_withdrawals_paisa: number;
  total_repayments_paisa: number;
  savings_balance_paisa: number;
  monthly_deposit_paisa: number;
  unpaid_deposits: number;
  bylaw_status: string;
  max_withdrawal_paisa: number;
  loan_ceiling_paisa: number;
}

export type TxType = "deposit" | "withdrawal" | "repayment" | "reversal";

export interface Transaction {
  id: number;
  member_id: number;
  type: TxType;
  amount_paisa: number;
  occurred_on: string;
  recorded_by: number;
  loan_id: number | null;
  reverses_id: number | null;
  reversed_by_id: number | null;
  created_at: string;
}

export interface TransactionTotals {
  deposits_paisa: number;
  withdrawals_paisa: number;
  repayments_paisa: number;
  in_paisa: number;
  out_paisa: number;
}

export interface TransactionPage extends Page<Transaction> {
  totals: TransactionTotals;
}

export interface TransactionInput {
  member_id: number;
  type: "deposit" | "withdrawal" | "repayment";
  amount_paisa: number;
  occurred_on: string;
  loan_id: number | null;
}

export type LoanStatus = "active" | "closed" | "overdue";

export interface Loan {
  id: number;
  member_id: number;
  principal_paisa: number;
  annual_rate_bp: number;
  term_months: number;
  instalment_paisa: number;
  start_on: string;
  status: LoanStatus;
  closed_on: string | null;
  created_at: string;
  updated_at: string;
  principal_outstanding_paisa: number;
  interest_charged_paisa: number;
  interest_due_paisa: number;
  repaid_paisa: number;
  outstanding_paisa: number;
  due_now_paisa: number;
  next_due_on: string | null;
}

export interface ScheduleRow {
  month: number;
  due_on: string;
  payment_paisa: number;
  interest_paisa: number;
  principal_paisa: number;
  balance_after_paisa: number;
  /** Set for an issued loan (computed by the server with the 15-day grace). */
  state?: "paid" | "due" | "overdue" | "upcoming" | null;
}

export interface LoanPreview {
  eligible: boolean;
  problems: string[];
  savings_paisa: number;
  ceiling_paisa: number;
  ceiling_rule: string;
  annual_rate_bp: number;
  instalment_paisa: number;
  total_interest_paisa: number;
  first_due_on: string;
  rows: ScheduleRow[];
}

export interface LoanSchedule {
  loan_id: number;
  instalment_paisa: number;
  total_interest_paisa: number;
  rows: ScheduleRow[];
}

export interface BylawDocument {
  id: number;
  title: string;
  filename: string;
  chunk_count: number;
  samity_id: number | null;
  uploaded_by: number | null;
  created_at: string;
  updated_at: string;
}

export interface IngestResult extends BylawDocument {
  replaced: boolean;
  languages: Record<string, number>;
}

export interface BylawHit {
  document_id: number;
  document_title: string;
  position: number;
  chunk_text: string;
  source_language: string;
  similarity: number;
}

export interface BylawSearchResult {
  query: string;
  threshold: number;
  hits: BylawHit[];
}

export interface ChatTurn {
  role: "user" | "assistant";
  content: string;
}

export interface ToolUse {
  name: string;
  args: Record<string, unknown>;
}

export interface ChatResponse {
  reply: string;
  sources: string[];
  tools_used: ToolUse[];
}

export interface DashboardSummary {
  samity: Samity | null;
  members_total: number;
  members_active: number;
  members_inactive_by_bylaw: number;
  savings_paisa: number;
  open_loans: number;
  overdue_loans: number;
  outstanding_principal_paisa: number;
  overdue_due_now_paisa: number;
  this_month: {
    deposits_paisa: number;
    deposits_expected_paisa: number;
    members_paid: number;
    members_expected: number;
    repayments_paisa: number;
    repayments_expected_paisa: number;
    loans_paid: number;
    loans_open: number;
  };
  months: { month: string; collected_paisa: number }[];
  unpaid: { member_id: number; member_no: string; name: string; unpaid_deposits: number }[];
  recent: Transaction[];
}

export interface MyMembership {
  member: Member;
  balance: Balance;
  loans: Loan[];
}

export interface AuditLog {
  id: number;
  actor_id: number | null;
  actor_name: string | null;
  samity_id: number | null;
  entity: string;
  entity_id: number | null;
  action: string;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  request_id: string | null;
  created_at: string;
}

export interface ImportRow {
  row: number;
  member_no: string | null;
  name: string | null;
  errors: string[];
}

export interface ImportResult {
  dry_run: boolean;
  samity_id: number;
  total_rows: number;
  valid_rows: number;
  created: number;
  rows: ImportRow[];
}

export interface PendingReminder {
  member_id: number;
  phone: string;
  kind: "instalment_due" | "instalment_overdue";
  body: string;
}

export interface PaymentStarted {
  intent_id: number;
  amount_paisa: number;
  redirect_url: string;
}

export interface PaymentIntent {
  id: number;
  member_id: number;
  loan_id: number;
  amount_paisa: number;
  provider: string;
  provider_trx_id: string | null;
  status: PaymentStatus;
  transaction_id: number | null;
  created_at: string;
  completed_at: string | null;
  note: string | null;
}

export type PaymentStatus = "pending" | "completed" | "failed" | "cancelled" | "expired" | "refund_due" | "refunded";

export interface PaymentRow extends PaymentIntent {
  member_name: string | null;
  member_no: string | null;
  refunded_at: string | null;
}

export interface ReconcileSummary {
  checked: number;
  completed: number;
  expired: number;
  refund_due: number;
  still_pending: number;
  errors: number;
}
