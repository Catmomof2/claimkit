"""PostgreSQL persistence (SQLAlchemy Core).

Used only when DATABASE_URL is set. Every tenant-owned table carries
``owner_id`` (the organization id resolved from the authenticated user);
every query in the service layer filters on it, so one account can never
read another account's shipments, claims, or evidence.

SQLite URLs are accepted so tests can exercise the same code paths
without a Postgres server; production uses postgresql+psycopg://.
"""
from __future__ import annotations

import os
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean, Column, Date, DateTime, Integer, MetaData, Numeric, String,
    Table, Text, create_engine,
)
from sqlalchemy.engine import Engine

from services import config

metadata = MetaData()

users = Table(
    "users", metadata,
    Column("id", String, primary_key=True),          # Supabase user id
    Column("email", String, nullable=False, unique=True),
    Column("role", String, nullable=False, default="viewer"),
    Column("org_id", String, nullable=False),
    Column("display_name", String),
    Column("created_at", DateTime(timezone=True), nullable=False,
           default=lambda: datetime.now(timezone.utc)),
)

shipments = Table(
    "shipments", metadata,
    Column("id", String, primary_key=True),
    Column("owner_id", String, nullable=False, index=True),
    Column("reference", String, nullable=False),
    Column("origin", String, nullable=False),
    Column("destination", String, nullable=False),
    Column("carrier", String, nullable=False),
    Column("pickup_date", Date, nullable=False),
    Column("delivery_date", Date, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False,
           default=lambda: datetime.now(timezone.utc)),
)

charges = Table(
    "charges", metadata,
    Column("id", String, primary_key=True),
    Column("owner_id", String, nullable=False, index=True),
    Column("shipment_id", String, nullable=False, index=True),
    Column("type", String, nullable=False),
    Column("description", String, nullable=False),
    Column("amount", Numeric(12, 2), nullable=False),
    Column("basis", String),
    Column("status", String, nullable=False, default="identified"),
    Column("created_at", DateTime(timezone=True), nullable=False,
           default=lambda: datetime.now(timezone.utc)),
)

claims = Table(
    "claims", metadata,
    Column("id", String, primary_key=True),
    Column("owner_id", String, nullable=False, index=True),
    Column("shipment_id", String, nullable=False, index=True),
    Column("counterparty", String, nullable=False),
    Column("status", String, nullable=False, default="draft"),
    Column("filing_deadline", Date, nullable=False),
    Column("total_claimed", Numeric(12, 2), nullable=False, default=0),
    Column("total_recovered", Numeric(12, 2), nullable=False, default=0),
    Column("submitted_date", Date),
    Column("paid_date", Date),
    Column("created_at", DateTime(timezone=True), nullable=False,
           default=lambda: datetime.now(timezone.utc)),
)

claim_charges = Table(
    "claim_charges", metadata,
    Column("claim_id", String, primary_key=True),
    Column("charge_id", String, primary_key=True),
)

evidence = Table(
    "evidence", metadata,
    Column("id", String, primary_key=True),
    Column("owner_id", String, nullable=False, index=True),
    Column("shipment_id", String, nullable=False, index=True),
    Column("charge_id", String),
    Column("kind", String, nullable=False),
    Column("filename", String, nullable=False),
    Column("storage_key", String),
    Column("content_type", String),
    Column("size_bytes", Integer),
    Column("sha256", String),
    Column("extraction_status", String, nullable=False, default="pending"),
    Column("created_at", DateTime(timezone=True), nullable=False,
           default=lambda: datetime.now(timezone.utc)),
)

deadlines = Table(
    "deadlines", metadata,
    Column("id", String, primary_key=True),
    Column("owner_id", String, nullable=False, index=True),
    Column("claim_id", String, nullable=False, index=True),
    Column("kind", String, nullable=False),
    Column("due_date", Date, nullable=False),
    Column("reminded", Boolean, nullable=False, default=False),
    Column("created_at", DateTime(timezone=True), nullable=False,
           default=lambda: datetime.now(timezone.utc)),
)

followup_drafts = Table(
    "followup_drafts", metadata,
    Column("id", String, primary_key=True),
    Column("owner_id", String, nullable=False, index=True),
    Column("claim_id", String, nullable=False, index=True),
    Column("recipient", String, nullable=False),
    Column("subject", String, nullable=False),
    Column("body", Text, nullable=False),
    Column("status", String, nullable=False, default="draft"),
    Column("approved_by", String),
    Column("approved_at", DateTime(timezone=True)),
    Column("rejected_by", String),
    Column("rejected_at", DateTime(timezone=True)),
    Column("rejection_reason", Text),
    Column("sent_at", DateTime(timezone=True)),
    Column("send_provider", String),
    Column("provider_message_id", String),
    Column("send_error", Text),
    Column("created_at", DateTime(timezone=True), nullable=False,
           default=lambda: datetime.now(timezone.utc)),
)

audit_log = Table(
    "audit_log", metadata,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("owner_id", String, index=True),
    Column("actor", String, nullable=False),
    Column("role", String),
    Column("action", String, nullable=False),
    Column("entity_type", String, nullable=False),
    Column("entity_id", String),
    Column("detail", Text),
    Column("created_at", DateTime(timezone=True), nullable=False,
           default=lambda: datetime.now(timezone.utc)),
)

_lock = threading.Lock()
_engine: Engine | None = None
_engine_url: str | None = None


def _normalize(url: str) -> str:
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def get_engine() -> Engine:
    global _engine, _engine_url
    url = config.database_url()
    if not url:
        raise RuntimeError("DATABASE_URL is not set; real-data mode is off.")
    url = _normalize(url)
    with _lock:
        if _engine is None or _engine_url != url:
            connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
            _engine = create_engine(url, pool_pre_ping=True, connect_args=connect_args)
            _engine_url = url
            # Idempotent: creates tables that do not exist yet. For
            # production, apply database/migrations/*.sql instead and
            # keep this as a safety net for fresh installs.
            metadata.create_all(_engine)
        return _engine


@contextmanager
def connection():
    engine = get_engine()
    with engine.begin() as conn:
        yield conn


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex[:16]}"


def reset_engine_for_tests() -> None:
    global _engine, _engine_url
    with _lock:
        if _engine is not None:
            _engine.dispose()
        _engine = None
        _engine_url = None

reminder_states = Table(
    "reminder_states", metadata,
    Column("id", String, primary_key=True),
    Column("owner_id", String, nullable=False, index=True),
    Column("claim_id", String, nullable=False, index=True),
    Column("milestone", String, nullable=False),
    Column("acknowledged_at", DateTime(timezone=True)),
    Column("snoozed_until", Date),
    Column("created_at", DateTime(timezone=True), nullable=False,
           default=lambda: datetime.now(timezone.utc)),
)
