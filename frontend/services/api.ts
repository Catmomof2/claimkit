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
