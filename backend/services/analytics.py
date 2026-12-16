"""Deadline reminders + recovery analytics.

Pure computation over the caller's org-scoped shipments/charges/claims
(demo mode: labelled sample data). Reminders are in-app/API only —
nothing here sends email; the follow-up approval gate is untouched.

Reminder schedule per unpaid claim: 30/14/7/3/1 days before the filing
deadline, due today, then overdue. Acknowledgement/snooze state is
persisted per organization in real-data mode (reminder_states table,
migration 0003) and kept in memory in demo mode.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

from models.models import ChargeStatus, ClaimStatus
from services import claims_service

MILESTONES = (30, 14, 7, 3, 1, 0)
UNPAID = (ClaimStatus.DRAFT, ClaimStatus.READY, ClaimStatus.SUBMITTED,
          ClaimStatus.PARTIALLY_PAID)
DEFAULT_AT_RISK_DAYS = 14

# Demo-mode acknowledgement/snooze state: {(claim_id, milestone): {...}}
_DEMO_STATE: dict[tuple[str, str], dict] = {}


def clear_demo_state() -> None:
    _DEMO_STATE.clear()


def _money(value: float) -> float:
    return round(value, 2)


def deadline_status(days_left: int, at_risk_days: int = DEFAULT_AT_RISK_DAYS) -> str:
    if days_left < 0:
        return "overdue"
    if days_left <= at_risk_days:
        return "at_risk"
    return "ok"


def active_milestone(days_left: int) -> str | None:
    """The reminder milestone currently in effect, if any."""
    if days_left < 0:
        return "overdue"
    for milestone in sorted(MILESTONES):
        if days_left <= milestone:
            return str(milestone)
    return None


def _states(owner_id: str | None) -> dict[tuple[str, str], dict]:
    if not claims_service._db_mode(owner_id):
        return dict(_DEMO_STATE)
    from sqlalchemy import select
    from services import db
    with db.connection() as conn:
        rows = conn.execute(select(db.reminder_states)
                            .where(db.reminder_states.c.owner_id == owner_id)
                            ).mappings().all()
    return {(r["claim_id"], r["milestone"]): {
        "acknowledged_at": r["acknowledged_at"].isoformat() if r["acknowledged_at"] else None,
        "snoozed_until": r["snoozed_until"].isoformat() if r["snoozed_until"] else None,
    } for r in rows}


def set_reminder_state(owner_id: str | None, claim_id: str, milestone: str,
                       acknowledged: bool = False,
                       snooze_days: int | None = None,
                       as_of: date | None = None) -> dict | None:
    """Acknowledge or snooze one claim reminder; None if claim unknown."""
    if claims_service.get_claim(claim_id, owner_id) is None:
        return None
    as_of = as_of or date.today()
    ack_at = datetime.now(timezone.utc) if acknowledged else None
    snoozed_until = as_of + timedelta(days=snooze_days) if snooze_days else None
    if not claims_service._db_mode(owner_id):
        state = _DEMO_STATE.setdefault((claim_id, milestone), {})
        if ack_at:
            state["acknowledged_at"] = ack_at.isoformat()
        if snoozed_until:
            state["snoozed_until"] = snoozed_until.isoformat()
        return {"claim_id": claim_id, "milestone": milestone, **state}
    from sqlalchemy import select, update
    from services import db
    with db.connection() as conn:
        existing = conn.execute(
            select(db.reminder_states).where(
                db.reminder_states.c.owner_id == owner_id,
                db.reminder_states.c.claim_id == claim_id,
                db.reminder_states.c.milestone == milestone)).mappings().first()
        values = {}
        if ack_at:
            values["acknowledged_at"] = ack_at
        if snoozed_until:
            values["snoozed_until"] = snoozed_until
        if existing is None:
            conn.execute(db.reminder_states.insert().values(
                id=db.new_id("rmd"), owner_id=owner_id, claim_id=claim_id,
                milestone=milestone, **values))
        elif values:
            conn.execute(update(db.reminder_states).where(
                db.reminder_states.c.id == existing["id"]).values(**values))
    return {"claim_id": claim_id, "milestone": milestone,
            **_states(owner_id).get((claim_id, milestone), {})}


def list_reminders(owner_id: str | None = None, as_of: date | None = None,
                   at_risk_days: int = DEFAULT_AT_RISK_DAYS) -> dict:
    as_of = as_of or date.today()
    states = _states(owner_id)
    reminders = []
    for claim in claims_service.list_claims(owner_id):
        if claim.status not in UNPAID:
            continue
        days_left = (claim.filing_deadline - as_of).days
        milestone = active_milestone(days_left)
        state = states.get((claim.id, milestone), {}) if milestone else {}
        snoozed_until = state.get("snoozed_until")
        reminders.append({
            "claim_id": claim.id,
            "shipment_id": claim.shipment_id,
            "counterparty": claim.counterparty,
            "claim_status": claim.status.value,
            "filing_deadline": claim.filing_deadline.isoformat(),
            "days_left": days_left,
            "status": deadline_status(days_left, at_risk_days),
            "amount_at_risk": _money(max(0.0, claim.total_claimed - claim.total_recovered)),
            "active_milestone": milestone,
            "schedule": [
                {"milestone": str(m),
                 "remind_on": (claim.filing_deadline - timedelta(days=m)).isoformat()}
                for m in MILESTONES
            ] + [{"milestone": "overdue",
                  "remind_on": (claim.filing_deadline + timedelta(days=1)).isoformat()}],
            "acknowledged_at": state.get("acknowledged_at"),
            "snoozed_until": snoozed_until,
            "needs_attention": bool(
                milestone and not state.get("acknowledged_at")
                and not (snoozed_until and snoozed_until > as_of.isoformat())),
        })
    reminders.sort(key=lambda r: (r["days_left"], r["claim_id"]))
    return {
        "as_of": as_of.isoformat(),
        "at_risk_days": at_risk_days,
        "milestones_days": list(MILESTONES),
        "counts": {
            "overdue": sum(1 for r in reminders if r["status"] == "overdue"),
            "at_risk": sum(1 for r in reminders if r["status"] == "at_risk"),
            "ok": sum(1 for r in reminders if r["status"] == "ok"),
            "needs_attention": sum(1 for r in reminders if r["needs_attention"]),
        },
        "reminders": reminders,
    }


def recovery_analytics(owner_id: str | None = None, as_of: date | None = None,
                       at_risk_days: int = DEFAULT_AT_RISK_DAYS) -> dict:
    as_of = as_of or date.today()
    shipments = claims_service.list_shipments(owner_id)
    charges = claims_service.list_charges(owner_id)
    claims = claims_service.list_claims(owner_id)
    carrier_by_shipment = {s.id: s.carrier for s in shipments}

    identified = sum(c.amount for c in charges if c.status != ChargeStatus.REJECTED)
    claimed = sum(c.total_claimed for c in claims)
    recovered = sum(c.total_recovered for c in claims)

    reimbursement_days = [
        (c.paid_date - c.submitted_date).days for c in claims
        if c.paid_date and c.submitted_date and c.paid_date >= c.submitted_date
    ]

    by_type: dict[str, dict] = defaultdict(lambda: {"count": 0, "amount": 0.0})
    for charge in charges:
        if charge.status == ChargeStatus.REJECTED:
            continue
        row = by_type[charge.type.value]
        row["count"] += 1
        row["amount"] = _money(row["amount"] + charge.amount)

    by_carrier: dict[str, dict] = defaultdict(
        lambda: {"charges": 0, "identified": 0.0, "claimed": 0.0, "recovered": 0.0})
    for charge in charges:
        if charge.status == ChargeStatus.REJECTED:
            continue
        row = by_carrier[carrier_by_shipment.get(charge.shipment_id, "Unknown")]
        row["charges"] += 1
        row["identified"] = _money(row["identified"] + charge.amount)
    for claim in claims:
        row = by_carrier[carrier_by_shipment.get(claim.shipment_id, "Unknown")]
        row["claimed"] = _money(row["claimed"] + claim.total_claimed)
        row["recovered"] = _money(row["recovered"] + claim.total_recovered)

    by_counterparty: dict[str, dict] = defaultdict(
        lambda: {"claims": 0, "claimed": 0.0, "recovered": 0.0})
    by_status: dict[str, dict] = defaultdict(
        lambda: {"count": 0, "claimed": 0.0, "recovered": 0.0})
    overdue = {"count": 0, "amount_at_risk": 0.0}
    at_risk = {"count": 0, "amount_at_risk": 0.0}
    for claim in claims:
        cp = by_counterparty[claim.counterparty]
        cp["claims"] += 1
        cp["claimed"] = _money(cp["claimed"] + claim.total_claimed)
        cp["recovered"] = _money(cp["recovered"] + claim.total_recovered)
        st = by_status[claim.status.value]
        st["count"] += 1
        st["claimed"] = _money(st["claimed"] + claim.total_claimed)
        st["recovered"] = _money(st["recovered"] + claim.total_recovered)
        if claim.status in UNPAID:
            days_left = (claim.filing_deadline - as_of).days
            bucket = overdue if days_left < 0 else at_risk if days_left <= at_risk_days else None
            if bucket is not None:
                bucket["count"] += 1
                bucket["amount_at_risk"] = _money(
                    bucket["amount_at_risk"]
                    + max(0.0, claim.total_claimed - claim.total_recovered))

    return {
        "as_of": as_of.isoformat(),
        "at_risk_days": at_risk_days,
        "totals": {
            "identified": _money(identified),
            "claimed": _money(claimed),
            "recovered": _money(recovered),
            "outstanding": _money(max(0.0, claimed - recovered)),
            # Null (not 0, not invented) when nothing has been claimed yet.
            "recovery_rate": round(recovered / claimed, 4) if claimed > 0 else None,
            "shipments": len(shipments),
            "charges": len(charges),
            "claims": len(claims),
        },
        # Null until at least one claim carries both submitted and paid
        # dates; we never estimate reimbursement time from other dates.
        "average_days_to_reimbursement": (
            round(sum(reimbursement_days) / len(reimbursement_days), 1)
            if reimbursement_days else None),
        "reimbursed_claims_counted": len(reimbursement_days),
        "charges_by_type": dict(sorted(by_type.items())),
        "by_carrier": dict(sorted(by_carrier.items())),
        "by_counterparty": dict(sorted(by_counterparty.items())),
        "claims_by_status": dict(sorted(by_status.items())),
        "overdue": overdue,
        "at_risk": at_risk,
    }
