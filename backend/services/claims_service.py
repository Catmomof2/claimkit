"""Claim service — sample store in demo mode, PostgreSQL in real mode.

Demo mode (no DATABASE_URL): in-memory labelled SAMPLE data, unchanged.
Real mode: every query is scoped to ``owner_id`` (the caller's
organization), so accounts cannot see each other's data.
"""
from datetime import date

from models.models import (
    Charge,
    ChargeStatus,
    ChargeType,
    Claim,
    ClaimStatus,
    Shipment,
    detention_amount,
)

SAMPLE_SHIPMENTS: list[Shipment] = [
    Shipment(
        id="shp_001", reference="SAMPLE-1001", origin="Tacoma, WA",
        destination="Portland, OR", carrier="Sample Carrier LLC",
        pickup_date=date(2026, 11, 3), delivery_date=date(2026, 11, 4),
    ),
    Shipment(
        id="shp_002", reference="SAMPLE-1002", origin="Spokane, WA",
        destination="Boise, ID", carrier="Sample Carrier LLC",
        pickup_date=date(2026, 11, 5), delivery_date=date(2026, 11, 6),
    ),
    Shipment(
        id="shp_003", reference="SAMPLE-1003", origin="Lakewood, WA",
        destination="Seattle, WA", carrier="Sample Carrier LLC",
        pickup_date=date(2026, 11, 7), delivery_date=date(2026, 11, 7),
    ),
]

SAMPLE_CHARGES: list[Charge] = [
    Charge(
        id="chg_001", shipment_id="shp_001", type=ChargeType.DETENTION,
        description="Detention at delivery: waited 5.5h, 2h free",
        amount=detention_amount(5.5, 2.0, 75.0),
        basis="3.5 billable hrs x $75/hr", status=ChargeStatus.INCLUDED,
    ),
    Charge(
        id="chg_002", shipment_id="shp_001", type=ChargeType.ADDITIONAL_DELIVERY,
        description="Re-delivery fee after missed dock appointment",
        amount=185.00, basis="Receipt: re-delivery invoice",
        status=ChargeStatus.INCLUDED,
    ),
    Charge(
        id="chg_003", shipment_id="shp_002", type=ChargeType.LOADING_DELAY,
        description="Loading delay: 4h at shipper, 1h free",
        amount=detention_amount(4.0, 1.0, 65.0),
        basis="3.0 billable hrs x $65/hr", status=ChargeStatus.EVIDENCE_MISSING,
    ),
    Charge(
        id="chg_004", shipment_id="shp_003", type=ChargeType.MISSED_APPOINTMENT,
        description="Missed delivery appointment (no fault of carrier)",
        amount=250.00, basis="Contract accessorial schedule",
        status=ChargeStatus.IDENTIFIED,
    ),
]

SAMPLE_CLAIMS: list[Claim] = [
    Claim(
        id="clm_001", shipment_id="shp_001", counterparty="Sample Shipper Inc.",
        status=ClaimStatus.READY, filing_deadline=date(2026, 12, 4),
        charge_ids=["chg_001", "chg_002"], total_claimed=447.50,
    ),
    Claim(
        id="clm_002", shipment_id="shp_002", counterparty="Sample Shipper Inc.",
        status=ClaimStatus.DRAFT, filing_deadline=date(2026, 11, 20),
        charge_ids=["chg_003"], total_claimed=195.00,
    ),
    Claim(
        id="clm_003", shipment_id="shp_003", counterparty="Sample Receiver Co.",
        status=ClaimStatus.DRAFT, filing_deadline=date(2026, 11, 18),
        charge_ids=["chg_004"], total_claimed=250.00,
    ),
]


def _db_mode(owner_id: str | None) -> bool:
    from services import config
    if config.real_data_mode():
        if not owner_id or owner_id == "demo":
            raise PermissionError("Real-data mode requires an authenticated organization.")
        return True
    return False


def _shipment(row) -> Shipment:
    return Shipment(id=row["id"], reference=row["reference"], origin=row["origin"],
                    destination=row["destination"], carrier=row["carrier"],
                    pickup_date=row["pickup_date"], delivery_date=row["delivery_date"])


def _charge(row) -> Charge:
    return Charge(id=row["id"], shipment_id=row["shipment_id"], type=ChargeType(row["type"]),
                  description=row["description"], amount=float(row["amount"]),
                  basis=row["basis"], status=ChargeStatus(row["status"]))


def _claim(conn, row) -> Claim:
    from sqlalchemy import select
    from services import db
    charge_ids = [r[0] for r in conn.execute(
        select(db.claim_charges.c.charge_id)
        .where(db.claim_charges.c.claim_id == row["id"])).fetchall()]
    return Claim(id=row["id"], shipment_id=row["shipment_id"],
                 counterparty=row["counterparty"], status=ClaimStatus(row["status"]),
                 filing_deadline=row["filing_deadline"], charge_ids=charge_ids,
                 total_claimed=float(row["total_claimed"]),
                 total_recovered=float(row["total_recovered"]),
                 submitted_date=row.get("submitted_date"),
                 paid_date=row.get("paid_date"))


def list_shipments(owner_id: str | None = None) -> list[Shipment]:
    if not _db_mode(owner_id):
        return list(SAMPLE_SHIPMENTS)
    from sqlalchemy import select
    from services import db
    with db.connection() as conn:
        rows = conn.execute(select(db.shipments)
                            .where(db.shipments.c.owner_id == owner_id)
                            .order_by(db.shipments.c.pickup_date)).mappings().all()
        return [_shipment(r) for r in rows]


def get_shipment(shipment_id: str, owner_id: str | None = None) -> Shipment | None:
    return next((s for s in list_shipments(owner_id) if s.id == shipment_id), None)


def create_shipment(owner_id: str, reference: str, origin: str, destination: str,
                    carrier: str, pickup_date: date, delivery_date: date) -> Shipment:
    if not _db_mode(owner_id):
        raise PermissionError("Creating shipments requires real-data mode.")
    from services import db
    shipment = Shipment(id=db.new_id("shp"), reference=reference, origin=origin,
                        destination=destination, carrier=carrier,
                        pickup_date=pickup_date, delivery_date=delivery_date)
    with db.connection() as conn:
        conn.execute(db.shipments.insert().values(owner_id=owner_id, **shipment.model_dump()))
    return shipment


def list_charges(owner_id: str | None = None) -> list[Charge]:
    if not _db_mode(owner_id):
        return list(SAMPLE_CHARGES)
    from sqlalchemy import select
    from services import db
    with db.connection() as conn:
        rows = conn.execute(select(db.charges)
                            .where(db.charges.c.owner_id == owner_id)).mappings().all()
        return [_charge(r) for r in rows]


def charges_for_shipment(shipment_id: str, owner_id: str | None = None) -> list[Charge]:
    return [c for c in list_charges(owner_id) if c.shipment_id == shipment_id]


def create_charge(owner_id: str, shipment_id: str, type: ChargeType, description: str,
                  amount: float, basis: str | None = None,
                  status: ChargeStatus = ChargeStatus.IDENTIFIED) -> Charge:
    if not _db_mode(owner_id):
        raise PermissionError("Creating charges requires real-data mode.")
    if get_shipment(shipment_id, owner_id) is None:
        raise ValueError(f"Unknown shipment: {shipment_id}")
    from services import db
    charge = Charge(id=db.new_id("chg"), shipment_id=shipment_id, type=type,
                    description=description, amount=amount, basis=basis, status=status)
    with db.connection() as conn:
        conn.execute(db.charges.insert().values(
            owner_id=owner_id, id=charge.id, shipment_id=shipment_id,
            type=type.value, description=description, amount=amount,
            basis=basis, status=status.value))
    return charge


def list_claims(owner_id: str | None = None) -> list[Claim]:
    if not _db_mode(owner_id):
        return list(SAMPLE_CLAIMS)
    from sqlalchemy import select
    from services import db
    with db.connection() as conn:
        rows = conn.execute(select(db.claims)
                            .where(db.claims.c.owner_id == owner_id)
                            .order_by(db.claims.c.filing_deadline)).mappings().all()
        return [_claim(conn, r) for r in rows]


def get_claim(claim_id: str, owner_id: str | None = None) -> Claim | None:
    return next((c for c in list_claims(owner_id) if c.id == claim_id), None)


def create_claim(shipment_id: str, counterparty: str, filing_deadline: date,
                 owner_id: str | None = None) -> Claim:
    """Create a draft claim from the shipment's included charges."""
    charges = charges_for_shipment(shipment_id, owner_id)
    included = [c for c in charges if c.status == ChargeStatus.INCLUDED]
    total = round(sum(c.amount for c in included), 2)
    if not _db_mode(owner_id):
        claim = Claim(
            id=f"clm_{len(SAMPLE_CLAIMS) + 1:03d}",
            shipment_id=shipment_id, counterparty=counterparty,
            status=ClaimStatus.DRAFT, filing_deadline=filing_deadline,
            charge_ids=[c.id for c in included], total_claimed=total)
        SAMPLE_CLAIMS.append(claim)
        return claim
    from services import db
    claim = Claim(id=db.new_id("clm"), shipment_id=shipment_id,
                  counterparty=counterparty, status=ClaimStatus.DRAFT,
                  filing_deadline=filing_deadline,
                  charge_ids=[c.id for c in included], total_claimed=total)
    with db.connection() as conn:
        conn.execute(db.claims.insert().values(
            owner_id=owner_id, id=claim.id, shipment_id=shipment_id,
            counterparty=counterparty, status="draft",
            filing_deadline=filing_deadline, total_claimed=total, total_recovered=0))
        for c in included:
            conn.execute(db.claim_charges.insert().values(claim_id=claim.id, charge_id=c.id))
        conn.execute(db.deadlines.insert().values(
            id=db.new_id("ddl"), owner_id=owner_id, claim_id=claim.id,
            kind="filing", due_date=filing_deadline))
    return claim


def change_deadline(claim_id: str, filing_deadline: date,
                    owner_id: str | None = None) -> Claim | None:
    claim = get_claim(claim_id, owner_id)
    if claim is None:
        return None
    if not _db_mode(owner_id):
        claim.filing_deadline = filing_deadline
        return claim
    from sqlalchemy import update
    from services import db
    with db.connection() as conn:
        conn.execute(update(db.claims)
                     .where(db.claims.c.id == claim_id, db.claims.c.owner_id == owner_id)
                     .values(filing_deadline=filing_deadline))
        conn.execute(update(db.deadlines)
                     .where(db.deadlines.c.claim_id == claim_id,
                            db.deadlines.c.owner_id == owner_id,
                            db.deadlines.c.kind == "filing")
                     .values(due_date=filing_deadline))
    return get_claim(claim_id, owner_id)


def upcoming_deadlines(owner_id: str | None = None) -> list[Claim]:
    """Claims sorted by filing deadline, soonest first."""
    return sorted(list_claims(owner_id), key=lambda c: c.filing_deadline)
