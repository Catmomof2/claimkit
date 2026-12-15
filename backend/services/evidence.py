"""Evidence management — evidence records linked to shipments/claims.

Demo mode: in-memory SAMPLE rows. Real mode: ``evidence`` table scoped
to the caller's organization; file bytes live in R2 (services/storage.py)
and are only served back through the auth-checked download endpoint.
"""
from models.models import Evidence
from services import audit_log

SAMPLE_EVIDENCE: list[Evidence] = [
    Evidence(id="ev_001", shipment_id="shp_001", charge_id="chg_001",
             kind="pod", filename="SAMPLE-1001-pod.pdf", storage_key="shipments/shp_001/ev_001-SAMPLE-1001-pod.pdf",
             extraction_status="done"),
    Evidence(id="ev_002", shipment_id="shp_001", charge_id="chg_002",
             kind="invoice", filename="SAMPLE-1001-redelivery-invoice.pdf",
             storage_key="shipments/shp_001/ev_002-SAMPLE-1001-redelivery-invoice.pdf",
             extraction_status="done"),
    Evidence(id="ev_003", shipment_id="shp_002", charge_id="chg_003",
             kind="email", filename="SAMPLE-1002-shipper-email.txt",
             extraction_status="pending"),
]


def _row_evidence(row) -> Evidence:
    return Evidence(id=row["id"], shipment_id=row["shipment_id"],
                    charge_id=row["charge_id"], kind=row["kind"],
                    filename=row["filename"], storage_key=row["storage_key"],
                    extraction_status=row["extraction_status"])


def list_evidence(shipment_id: str | None = None, charge_id: str | None = None,
                  owner_id: str | None = None) -> list[Evidence]:
    from services import config
    if config.real_data_mode():
        if not owner_id or owner_id == "demo":
            raise PermissionError("Real-data mode requires an authenticated organization.")
        from sqlalchemy import select
        from services import db
        stmt = select(db.evidence).where(db.evidence.c.owner_id == owner_id)
        if shipment_id:
            stmt = stmt.where(db.evidence.c.shipment_id == shipment_id)
        if charge_id:
            stmt = stmt.where(db.evidence.c.charge_id == charge_id)
        with db.connection() as conn:
            return [_row_evidence(r) for r in conn.execute(stmt).mappings().all()]
    rows = list(SAMPLE_EVIDENCE)
    if shipment_id:
        rows = [e for e in rows if e.shipment_id == shipment_id]
    if charge_id:
        rows = [e for e in rows if e.charge_id == charge_id]
    return rows


def get_evidence(evidence_id: str, owner_id: str | None = None) -> Evidence | None:
    return next((e for e in list_evidence(owner_id=owner_id) if e.id == evidence_id), None)


def add_evidence(shipment_id: str, kind: str, filename: str, charge_id: str | None = None,
                 storage_key: str | None = None, actor: str = "system",
                 owner_id: str | None = None, evidence_id: str | None = None,
                 content_type: str | None = None, size_bytes: int | None = None,
                 sha256: str | None = None) -> Evidence:
    from services import config
    if config.real_data_mode():
        if not owner_id or owner_id == "demo":
            raise PermissionError("Real-data mode requires an authenticated organization.")
        from services import db
        evidence = Evidence(id=evidence_id or db.new_id("ev"), shipment_id=shipment_id,
                            charge_id=charge_id, kind=kind, filename=filename,
                            storage_key=storage_key, extraction_status="pending")
        with db.connection() as conn:
            conn.execute(db.evidence.insert().values(
                owner_id=owner_id, id=evidence.id, shipment_id=shipment_id,
                charge_id=charge_id, kind=kind, filename=filename,
                storage_key=storage_key, content_type=content_type,
                size_bytes=size_bytes, sha256=sha256, extraction_status="pending"))
    else:
        evidence = Evidence(
            id=evidence_id or f"ev_{len(SAMPLE_EVIDENCE) + 1:03d}",
            shipment_id=shipment_id, charge_id=charge_id, kind=kind,
            filename=filename, storage_key=storage_key, extraction_status="pending")
        SAMPLE_EVIDENCE.append(evidence)
    audit_log.log_event(actor, "evidence.added", "evidence", evidence.id,
                        detail=f"{kind} {filename} for shipment {shipment_id}",
                        owner_id=owner_id)
    return evidence
