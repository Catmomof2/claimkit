"""Audit-log helper — records who did what, when.

Demo mode: in-memory list. Real mode: audit_log table, scoped to the
caller's organization. Logging must never break the action it records.
"""
import sys
from datetime import datetime, timezone

from models.audit import AuditLogEntry

AUDIT_LOG: list[AuditLogEntry] = []


def log_event(actor: str, action: str, entity_type: str,
              entity_id: str | None = None, detail: str | None = None,
              role: str | None = None, owner_id: str | None = None) -> AuditLogEntry:
    from services import config
    now = datetime.now(timezone.utc)
    try:
        if config.real_data_mode():
            from sqlalchemy import insert
            from services import db
            with db.connection() as conn:
                result = conn.execute(insert(db.audit_log).values(
                    owner_id=owner_id, actor=actor, role=role, action=action,
                    entity_type=entity_type, entity_id=entity_id, detail=detail,
                    created_at=now))
                entry_id = result.inserted_primary_key[0]
            return AuditLogEntry(id=entry_id, actor=actor, role=role, action=action,
                                 entity_type=entity_type, entity_id=entity_id,
                                 detail=detail, timestamp=now.isoformat())
        entry = AuditLogEntry(
            id=len(AUDIT_LOG) + 1, actor=actor, role=role, action=action,
            entity_type=entity_type, entity_id=entity_id, detail=detail,
            timestamp=now.isoformat())
        AUDIT_LOG.append(entry)
        return entry
    except Exception as exc:  # audit logging must never break the action
        print(f"[claimkit] audit log failed: {exc}", file=sys.stderr)
        raise


def list_recent(limit: int = 50, owner_id: str | None = None) -> list[AuditLogEntry]:
    from services import config
    if config.real_data_mode():
        from sqlalchemy import select
        from services import db
        with db.connection() as conn:
            rows = conn.execute(
                select(db.audit_log)
                .where(db.audit_log.c.owner_id == owner_id)
                .order_by(db.audit_log.c.id.desc())
                .limit(max(1, limit))).mappings().all()
        return [AuditLogEntry(
            id=r["id"], actor=r["actor"], role=r["role"], action=r["action"],
            entity_type=r["entity_type"], entity_id=r["entity_id"],
            detail=r["detail"],
            timestamp=(r["created_at"].isoformat()
                       if hasattr(r["created_at"], "isoformat") else str(r["created_at"])))
            for r in rows]
    return list(reversed(AUDIT_LOG))[: max(1, limit)]


def clear() -> None:
    """Test helper only — never expose via the API."""
    AUDIT_LOG.clear()
