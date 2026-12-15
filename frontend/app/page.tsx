import Link from "next/link";
import { REAL_DATA_MODE } from "../services/supabase";

export default function Home() {
  return (
    <main className="mx-auto max-w-3xl p-6">
      <h1 className="text-3xl font-bold">ClaimKit</h1>
      <p className="mt-2">Automated business claims recovery for freight brokers — detention, delays, extra delivery costs, missed appointments, and unexpected transport costs, recovered from the documents you already have.</p>
      <p className="mt-4"><Link className="rounded bg-slate-900 px-4 py-2 text-white" href="/dashboard">Open the dashboard</Link></p>
      {REAL_DATA_MODE
        ? <p className="mt-4 text-sm text-slate-600">Sign in to your workspace — your data is private to your organization.</p>
        : <p className="mt-4 text-sm text-slate-600">Demo data — not real shipments. Sample data only; no real credentials or customer data.</p>}
    </main>
  );
}
