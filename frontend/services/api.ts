// Typed API client for the ClaimKit FastAPI backend.
// Demo mode (unconfigured): callers use labelled sample data.
// Real-data mode: every call carries the Supabase access token; the
// backend verifies it and scopes data to the caller's organization.
import { API_URL, REAL_DATA_MODE, accessToken } from "./supabase";

export { API_URL, REAL_DATA_MODE };

export type Shipment = {
  id: string; reference: string; origin: string; destination: string;
  carrier: string; pickup_date: string; delivery_date: string;
};
export type Charge = {
  id: string; shipment_id: string; type: string; description: string;
  amount: number; basis?: string | null; status: string;
};
export type Claim = {
  id: string; shipment_id: string; counterparty: string; status: string;
  filing_deadline: string; total_claimed: number; total_recovered: number;
  charge_ids?: string[];
  submitted_date?: string | null; paid_date?: string | null;
};

export type Followup = {
  id: string; claim_id: string; to: string; subject: string; body: string;
  status: "draft" | "approved" | "rejected" | "sent" | "failed";
  approved_by?: string | null; sent_at?: string | null;
  send_provider?: string | null; provider_message_id?: string | null;
  send_error?: string | null;
};

export async function authHeaders(): Promise<Record<string, string>> {
  const token = await accessToken();
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export async function fetchJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(await authHeaders()), ...init.headers },
  });
  if (!res.ok) throw new Error(`ClaimKit API ${res.status}: ${await res.text()}`);
  return res.json() as Promise<T>;
}

export function detentionAmount(waitedHours: number, freeHours: number, hourlyRate: number): number {
  return Math.round(Math.max(0, waitedHours - freeHours) * hourlyRate * 100) / 100;
}

export type Reminder = {
  claim_id: string; shipment_id: string; counterparty: string;
  claim_status: string; filing_deadline: string; days_left: number;
  status: "overdue" | "at_risk" | "ok"; amount_at_risk: number;
  active_milestone: string | null;
  acknowledged_at?: string | null; snoozed_until?: string | null;
  needs_attention: boolean;
};
export type RemindersResponse = {
  as_of: string; at_risk_days: number; milestones_days: number[];
  counts: { overdue: number; at_risk: number; ok: number; needs_attention: number };
  reminders: Reminder[];
};
export type RecoveryAnalytics = {
  as_of: string; at_risk_days: number;
  totals: {
    identified: number; claimed: number; recovered: number; outstanding: number;
    recovery_rate: number | null; shipments: number; charges: number; claims: number;
  };
  average_days_to_reimbursement: number | null;
  reimbursed_claims_counted: number;
  charges_by_type: Record<string, { count: number; amount: number }>;
  by_carrier: Record<string, { charges: number; identified: number; claimed: number; recovered: number }>;
  by_counterparty: Record<string, { claims: number; claimed: number; recovered: number }>;
  claims_by_status: Record<string, { count: number; claimed: number; recovered: number }>;
  overdue: { count: number; amount_at_risk: number };
  at_risk: { count: number; amount_at_risk: number };
};
