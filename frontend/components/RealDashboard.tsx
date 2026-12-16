"use client";
// Real-data dashboard: Supabase sign-in gate, then live API data scoped
// to the signed-in user's organization. No sample rows ever render here.
import { useCallback, useEffect, useState } from "react";
import AnalyticsPanel from "./AnalyticsPanel";
import FollowupsPanel from "./FollowupsPanel";
import DeadlineList from "./DeadlineList";
import DetentionCalculator from "./DetentionCalculator";
import ShipmentCard from "./ShipmentCard";
import UploadForm from "./UploadForm";
import { fetchJson, type Charge, type Claim, type Followup, type RecoveryAnalytics,
  type Reminder, type RemindersResponse, type Shipment } from "../services/api";
import { supabase } from "../services/supabase";

export default function RealDashboard() {
  const [email, setEmail] = useState<string | null>(null);
  const [ready, setReady] = useState(false);
  const [shipments, setShipments] = useState<Shipment[]>([]);
  const [charges, setCharges] = useState<Charge[]>([]);
  const [claims, setClaims] = useState<Claim[]>([]);
  const [analytics, setAnalytics] = useState<RecoveryAnalytics | null>(null);
  const [reminders, setReminders] = useState<RemindersResponse | null>(null);
  const [followups, setFollowups] = useState<Followup[]>([]);
  const [error, setError] = useState("");
  const [form, setForm] = useState({ reference: "", origin: "", destination: "",
    carrier: "", pickup_date: "", delivery_date: "" });

  const load = useCallback(async () => {
    try {
      const [s, c, cl, an, rem, fu] = await Promise.all([
        fetchJson<Shipment[]>("/shipments"),
        fetchJson<Charge[]>("/charges"),
        fetchJson<Claim[]>("/claims"),
        fetchJson<RecoveryAnalytics>("/analytics/recovery"),
        fetchJson<RemindersResponse>("/deadlines/reminders"),
        fetchJson<Followup[]>("/followups"),
      ]);
      setShipments(s); setCharges(c); setClaims(cl);
      setAnalytics(an); setReminders(rem); setFollowups(fu); setError("");
    } catch (e) {
      setError(e instanceof Error ? e.message : "Could not load your workspace.");
    }
  }, []);

  useEffect(() => {
    supabase().auth.getSession().then(async ({ data }) => {
      setEmail(data.session?.user.email ?? null);
      setReady(true);
      if (data.session) await load();
    });
    const { data: sub } = supabase().auth.onAuthStateChange(async (_e, session) => {
      setEmail(session?.user.email ?? null);
      if (session) await load();
    });
    return () => sub.subscription.unsubscribe();
  }, [load]);

  if (!ready) return <main className="mx-auto max-w-3xl p-6">Loading…</main>;
  if (!email) {
    return (
      <main className="mx-auto max-w-3xl p-6">
        <h1 className="text-3xl font-bold">ClaimKit dashboard</h1>
        <p className="mt-2">Sign in to see your workspace. Your shipments, claims,
          and evidence are private to your organization.</p>
        <p className="mt-4"><a className="rounded bg-slate-900 px-4 py-2 text-white" href="/login">Sign in</a></p>
      </main>
    );
  }

  const recoverableTotal = charges.reduce((s, c) => s + c.amount, 0);
  const claimedTotal = claims.reduce((s, c) => s + c.total_claimed, 0);

  async function reminderAction(r: Reminder, action: "acknowledge" | "snooze") {
    try {
      await fetchJson(`/deadlines/reminders/${r.claim_id}/${action}`, {
        method: "POST",
        body: JSON.stringify({ milestone: r.active_milestone,
                               ...(action === "snooze" ? { snooze_days: 3 } : {}) }),
      });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not update reminder.");
    }
  }

  async function createShipment(e: React.FormEvent) {
    e.preventDefault();
    try {
      await fetchJson("/shipments", { method: "POST", body: JSON.stringify(form) });
      setForm({ reference: "", origin: "", destination: "", carrier: "",
                pickup_date: "", delivery_date: "" });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create shipment.");
    }
  }

  return (
    <main className="mx-auto max-w-5xl p-6">
      <div className="flex items-center justify-between">
        <h1 className="text-3xl font-bold">ClaimKit dashboard</h1>
        <div className="text-sm">
          <span className="mr-3 text-slate-600">{email}</span>
          <button className="rounded border px-3 py-1"
            onClick={async () => { await supabase().auth.signOut(); setEmail(null); }}>
            Sign out
          </button>
        </div>
      </div>
      {error && <p className="mt-3 rounded bg-red-50 p-3 text-sm text-red-800">{error}</p>}
      <div className="mt-4 grid grid-cols-3 gap-4">
        <div className="rounded-lg border bg-white p-4"><p className="text-sm text-slate-600">Shipments</p><p className="text-2xl font-bold">{shipments.length}</p></div>
        <div className="rounded-lg border bg-white p-4"><p className="text-sm text-slate-600">Recoverable total</p><p className="text-2xl font-bold">${recoverableTotal.toFixed(2)}</p></div>
        <div className="rounded-lg border bg-white p-4"><p className="text-sm text-slate-600">Claimed total</p><p className="text-2xl font-bold">${claimedTotal.toFixed(2)}</p></div>
      </div>
      {shipments.length === 0 ? (
        <>
        <AnalyticsPanel analytics={analytics} reminders={reminders} />
        <section className="mt-4 rounded-lg border bg-white p-4">
          <h2 className="font-semibold">Your workspace is empty</h2>
          <p className="mt-1 text-sm text-slate-600">
            Add your first shipment below, then upload its BOL/POD and invoices
            to start recovering charges.
          </p>
        </section>
        </>
      ) : (
        <>
          <AnalyticsPanel analytics={analytics} reminders={reminders}
            onAcknowledge={(r) => reminderAction(r, "acknowledge")}
            onSnooze={(r) => reminderAction(r, "snooze")} />
        <FollowupsPanel followups={followups} actor={email ?? ""} onChange={load} />
          <div className="mt-4 grid gap-4 md:grid-cols-2">
            <DetentionCalculator />
            <DeadlineList claims={claims} />
          </div>
          <div className="mt-4 grid gap-4">
            {shipments.map((s) => (
              <ShipmentCard key={s.id} shipment={s}
                charges={charges.filter((c) => c.shipment_id === s.id)} />
            ))}
          </div>
          <div className="mt-4"><UploadForm shipmentId={shipments[0].id} /></div>
          <section className="mt-4 rounded-lg border bg-white p-4">
            <h2 className="font-semibold">Claim status</h2>
            {claims.length === 0
              ? <p className="mt-2 text-sm text-slate-600">No claims yet.</p>
              : <ul className="mt-2 text-sm">{claims.map((c) => (
                  <li key={c.id}>{c.id} — {c.status} — ${c.total_claimed.toFixed(2)} claimed,
                    ${c.total_recovered.toFixed(2)} recovered — due {c.filing_deadline}</li>))}
                </ul>}
          </section>
        </>
      )}
      <form onSubmit={createShipment} className="mt-4 rounded-lg border bg-white p-4">
        <h2 className="font-semibold">Add a shipment</h2>
        <div className="mt-2 grid gap-2 md:grid-cols-3">
          {(["reference", "origin", "destination", "carrier"] as const).map((k) => (
            <label key={k} className="text-sm capitalize">{k}
              <input required className="w-full rounded border p-1" value={form[k]}
                onChange={(e) => setForm({ ...form, [k]: e.target.value })} />
            </label>
          ))}
          <label className="text-sm">Pickup date
            <input required type="date" className="w-full rounded border p-1"
              value={form.pickup_date}
              onChange={(e) => setForm({ ...form, pickup_date: e.target.value })} />
          </label>
          <label className="text-sm">Delivery date
            <input required type="date" className="w-full rounded border p-1"
              value={form.delivery_date}
              onChange={(e) => setForm({ ...form, delivery_date: e.target.value })} />
          </label>
        </div>
        <button className="mt-3 rounded bg-slate-900 px-3 py-1 text-sm text-white" type="submit">
          Add shipment
        </button>
      </form>
    </main>
  );
}
