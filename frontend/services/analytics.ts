// Demo-mode mirror of the backend analytics/reminders math, computed
// from the labelled sample data. Real-data mode uses the API instead
// (GET /analytics/recovery, GET /deadlines/reminders).
import type {
  Charge, Claim, RecoveryAnalytics, RemindersResponse, Shipment,
} from "./api";

const MILESTONES = [30, 14, 7, 3, 1, 0];
const UNPAID = ["draft", "ready", "submitted", "partially_paid"];
const money = (n: number) => Math.round(n * 100) / 100;

function daysLeft(deadline: string, asOf: Date): number {
  const due = new Date(`${deadline}T00:00:00Z`).getTime();
  const today = Date.UTC(asOf.getUTCFullYear(), asOf.getUTCMonth(), asOf.getUTCDate());
  return Math.round((due - today) / 86400000);
}

export function sampleReminders(
  claims: Claim[], asOf = new Date(), atRiskDays = 14,
): RemindersResponse {
  const reminders = claims
    .filter((c) => UNPAID.includes(c.status))
    .map((c) => {
      const left = daysLeft(c.filing_deadline, asOf);
      const milestone = left < 0 ? "overdue"
        : MILESTONES.filter((m) => left <= m).sort((a, b) => a - b)[0]?.toString() ?? null;
      return {
        claim_id: c.id, shipment_id: c.shipment_id, counterparty: c.counterparty,
        claim_status: c.status, filing_deadline: c.filing_deadline,
        days_left: left,
        status: (left < 0 ? "overdue" : left <= atRiskDays ? "at_risk" : "ok") as
          "overdue" | "at_risk" | "ok",
        amount_at_risk: money(Math.max(0, c.total_claimed - c.total_recovered)),
        active_milestone: milestone,
        needs_attention: milestone !== null,
      };
    })
    .sort((a, b) => a.days_left - b.days_left);
  return {
    as_of: asOf.toISOString().slice(0, 10), at_risk_days: atRiskDays,
    milestones_days: MILESTONES,
    counts: {
      overdue: reminders.filter((r) => r.status === "overdue").length,
      at_risk: reminders.filter((r) => r.status === "at_risk").length,
      ok: reminders.filter((r) => r.status === "ok").length,
      needs_attention: reminders.filter((r) => r.needs_attention).length,
    },
    reminders,
  };
}

export function sampleAnalytics(
  shipments: Shipment[], charges: Charge[], claims: Claim[],
  asOf = new Date(), atRiskDays = 14,
): RecoveryAnalytics {
  const carrier = new Map(shipments.map((s) => [s.id, s.carrier]));
  const live = charges.filter((c) => c.status !== "rejected");
  const identified = live.reduce((s, c) => s + c.amount, 0);
  const claimed = claims.reduce((s, c) => s + c.total_claimed, 0);
  const recovered = claims.reduce((s, c) => s + c.total_recovered, 0);
  const byType: RecoveryAnalytics["charges_by_type"] = {};
  for (const c of live) {
    byType[c.type] ??= { count: 0, amount: 0 };
    byType[c.type].count += 1;
    byType[c.type].amount = money(byType[c.type].amount + c.amount);
  }
  const byCarrier: RecoveryAnalytics["by_carrier"] = {};
  const carrierRow = (name: string) =>
    (byCarrier[name] ??= { charges: 0, identified: 0, claimed: 0, recovered: 0 });
  for (const c of live) {
    const row = carrierRow(carrier.get(c.shipment_id) ?? "Unknown");
    row.charges += 1; row.identified = money(row.identified + c.amount);
  }
  const byCounterparty: RecoveryAnalytics["by_counterparty"] = {};
  const byStatus: RecoveryAnalytics["claims_by_status"] = {};
  const overdue = { count: 0, amount_at_risk: 0 };
  const atRisk = { count: 0, amount_at_risk: 0 };
  for (const c of claims) {
    const row = carrierRow(carrier.get(c.shipment_id) ?? "Unknown");
    row.claimed = money(row.claimed + c.total_claimed);
    row.recovered = money(row.recovered + c.total_recovered);
    const cp = (byCounterparty[c.counterparty] ??= { claims: 0, claimed: 0, recovered: 0 });
    cp.claims += 1; cp.claimed = money(cp.claimed + c.total_claimed);
    cp.recovered = money(cp.recovered + c.total_recovered);
    const st = (byStatus[c.status] ??= { count: 0, claimed: 0, recovered: 0 });
    st.count += 1; st.claimed = money(st.claimed + c.total_claimed);
    st.recovered = money(st.recovered + c.total_recovered);
    if (UNPAID.includes(c.status)) {
      const left = daysLeft(c.filing_deadline, asOf);
      const bucket = left < 0 ? overdue : left <= atRiskDays ? atRisk : null;
      if (bucket) {
        bucket.count += 1;
        bucket.amount_at_risk = money(
          bucket.amount_at_risk + Math.max(0, c.total_claimed - c.total_recovered));
      }
    }
  }
  const reimbursed = claims.filter((c) => c.submitted_date && c.paid_date)
    .map((c) => daysLeft(c.paid_date as string, new Date(`${c.submitted_date}T00:00:00Z`)));
  return {
    as_of: asOf.toISOString().slice(0, 10), at_risk_days: atRiskDays,
    totals: {
      identified: money(identified), claimed: money(claimed),
      recovered: money(recovered), outstanding: money(Math.max(0, claimed - recovered)),
      recovery_rate: claimed > 0 ? Math.round((recovered / claimed) * 10000) / 10000 : null,
      shipments: shipments.length, charges: charges.length, claims: claims.length,
    },
    average_days_to_reimbursement: reimbursed.length
      ? Math.round((reimbursed.reduce((a, b) => a + b, 0) / reimbursed.length) * 10) / 10
      : null,
    reimbursed_claims_counted: reimbursed.length,
    charges_by_type: byType, by_carrier: byCarrier,
    by_counterparty: byCounterparty, claims_by_status: byStatus,
    overdue, at_risk: atRisk,
  };
}
