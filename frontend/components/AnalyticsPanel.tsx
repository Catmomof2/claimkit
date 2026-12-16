"use client";
// Recovery analytics + deadline reminders. Data comes from the API in
// real-data mode, or the labelled sample computation in demo mode.
import type { RecoveryAnalytics, Reminder, RemindersResponse } from "../services/api";

const fmt = (n: number) => `$${n.toFixed(2)}`;
const label = (s: string) => s.replaceAll("_", " ");

export default function AnalyticsPanel({
  analytics, reminders, sample = false, onAcknowledge, onSnooze,
}: {
  analytics: RecoveryAnalytics | null;
  reminders: RemindersResponse | null;
  sample?: boolean;
  onAcknowledge?: (r: Reminder) => void;
  onSnooze?: (r: Reminder) => void;
}) {
  if (!analytics && !reminders) return null;
  const attention = reminders?.reminders.filter((r) => r.needs_attention) ?? [];
  return (
    <section className="mt-4 rounded-lg border bg-white p-4">
      <h2 className="font-semibold">
        Recovery analytics{sample ? " (sample data)" : ""}
      </h2>
      {analytics && (
        <>
          <div className="mt-3 grid grid-cols-2 gap-4 md:grid-cols-4">
            <div><p className="text-sm text-slate-600">Identified</p>
              <p className="text-xl font-bold">{fmt(analytics.totals.identified)}</p></div>
            <div><p className="text-sm text-slate-600">Claimed</p>
              <p className="text-xl font-bold">{fmt(analytics.totals.claimed)}</p></div>
            <div><p className="text-sm text-slate-600">Recovered</p>
              <p className="text-xl font-bold">{fmt(analytics.totals.recovered)}</p></div>
            <div><p className="text-sm text-slate-600">Recovery rate</p>
              <p className="text-xl font-bold">
                {analytics.totals.recovery_rate === null
                  ? "—"
                  : `${(analytics.totals.recovery_rate * 100).toFixed(1)}%`}
              </p></div>
            <div><p className="text-sm text-slate-600">Outstanding</p>
              <p className="text-xl font-bold">{fmt(analytics.totals.outstanding)}</p></div>
            <div><p className="text-sm text-slate-600">Avg days to reimbursement</p>
              <p className="text-xl font-bold">
                {analytics.average_days_to_reimbursement === null
                  ? "—"
                  : analytics.average_days_to_reimbursement}
              </p></div>
            <div><p className="text-sm text-slate-600">Overdue claims</p>
              <p className="text-xl font-bold text-red-700">
                {analytics.overdue.count} · {fmt(analytics.overdue.amount_at_risk)}
              </p></div>
            <div><p className="text-sm text-slate-600">
              At risk (≤{analytics.at_risk_days} days)</p>
              <p className="text-xl font-bold text-amber-700">
                {analytics.at_risk.count} · {fmt(analytics.at_risk.amount_at_risk)}
              </p></div>
          </div>
          <div className="mt-4 grid gap-4 text-sm md:grid-cols-3">
            <div>
              <h3 className="font-medium">Charges by type</h3>
              <ul className="mt-1">
                {Object.entries(analytics.charges_by_type).map(([type, row]) => (
                  <li key={type} className="flex justify-between border-b py-1 last:border-0">
                    <span className="capitalize">{label(type)} × {row.count}</span>
                    <span>{fmt(row.amount)}</span>
                  </li>
                ))}
                {Object.keys(analytics.charges_by_type).length === 0 &&
                  <li className="py-1 text-slate-600">No charges yet.</li>}
              </ul>
            </div>
            <div>
              <h3 className="font-medium">By carrier</h3>
              <ul className="mt-1">
                {Object.entries(analytics.by_carrier).map(([name, row]) => (
                  <li key={name} className="flex justify-between border-b py-1 last:border-0">
                    <span>{name}</span>
                    <span>{fmt(row.recovered)} / {fmt(row.claimed)}</span>
                  </li>
                ))}
                {Object.keys(analytics.by_carrier).length === 0 &&
                  <li className="py-1 text-slate-600">No carriers yet.</li>}
              </ul>
            </div>
            <div>
              <h3 className="font-medium">Claims by status</h3>
              <ul className="mt-1">
                {Object.entries(analytics.claims_by_status).map(([status, row]) => (
                  <li key={status} className="flex justify-between border-b py-1 last:border-0">
                    <span className="capitalize">{label(status)} × {row.count}</span>
                    <span>{fmt(row.claimed)}</span>
                  </li>
                ))}
                {Object.keys(analytics.claims_by_status).length === 0 &&
                  <li className="py-1 text-slate-600">No claims yet.</li>}
              </ul>
            </div>
          </div>
        </>
      )}
      {reminders && (
        <div className="mt-4">
          <h3 className="font-medium">
            Deadline reminders
            <span className="ml-2 text-sm font-normal text-slate-600">
              {reminders.counts.needs_attention} need attention · schedule{" "}
              {reminders.milestones_days.join("/")} days before, due today, overdue
            </span>
          </h3>
          {attention.length === 0 ? (
            <p className="mt-1 text-sm text-slate-600">
              Nothing needs attention right now.
            </p>
          ) : (
            <ul className="mt-1 text-sm">
              {attention.map((r) => (
                <li key={r.claim_id}
                    className="flex flex-wrap items-center justify-between gap-2 border-b py-1 last:border-0">
                  <span>
                    <span className={r.status === "overdue"
                      ? "font-medium text-red-700" : "font-medium text-amber-700"}>
                      {r.status === "overdue"
                        ? `${-r.days_left} day${r.days_left === -1 ? "" : "s"} overdue`
                        : r.days_left === 0 ? "Due today"
                        : `${r.days_left} day${r.days_left === 1 ? "" : "s"} left`}
                    </span>{" "}
                    — {r.counterparty} · {fmt(r.amount_at_risk)} at risk · due{" "}
                    {r.filing_deadline}
                  </span>
                  {(onAcknowledge || onSnooze) && r.active_milestone && (
                    <span className="flex gap-2">
                      {onAcknowledge && (
                        <button className="rounded border px-2 py-0.5"
                                onClick={() => onAcknowledge(r)}>Acknowledge</button>
                      )}
                      {onSnooze && (
                        <button className="rounded border px-2 py-0.5"
                                onClick={() => onSnooze(r)}>Snooze 3 days</button>
                      )}
                    </span>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </section>
  );
}
