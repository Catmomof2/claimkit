-- ClaimKit — PostgreSQL schema, real-data mode (canonical).
-- Same content as migrations 0002 + 0003; keep the two in step.
-- Every tenant table carries owner_id (organization id); the API
-- filters every query on it. Demo mode uses none of this.
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    role TEXT NOT NULL DEFAULT 'viewer' CHECK (role IN ('admin', 'staff', 'viewer')),
    org_id TEXT NOT NULL,
    display_name TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS shipments (
    id TEXT PRIMARY KEY, owner_id TEXT NOT NULL,
    reference TEXT NOT NULL, origin TEXT NOT NULL, destination TEXT NOT NULL,
    carrier TEXT NOT NULL, pickup_date DATE NOT NULL, delivery_date DATE NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS charges (
    id TEXT PRIMARY KEY, owner_id TEXT NOT NULL,
    shipment_id TEXT NOT NULL REFERENCES shipments(id),
    type TEXT NOT NULL CHECK (type IN ('detention','loading_delay','unloading_delay',
        'additional_delivery','missed_appointment','unexpected_transport')),
    description TEXT NOT NULL,
    amount NUMERIC(12,2) NOT NULL CHECK (amount >= 0), basis TEXT,
    status TEXT NOT NULL DEFAULT 'identified' CHECK (status IN
        ('identified','evidence_missing','included','rejected')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS claims (
    id TEXT PRIMARY KEY, owner_id TEXT NOT NULL,
    shipment_id TEXT NOT NULL REFERENCES shipments(id),
    counterparty TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN
        ('draft','ready','submitted','paid','partially_paid','denied')),
    filing_deadline DATE NOT NULL,
    total_claimed NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (total_claimed >= 0),
    total_recovered NUMERIC(12,2) NOT NULL DEFAULT 0 CHECK (total_recovered >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS claim_charges (
    claim_id TEXT NOT NULL REFERENCES claims(id),
    charge_id TEXT NOT NULL REFERENCES charges(id),
    PRIMARY KEY (claim_id, charge_id)
);
CREATE TABLE IF NOT EXISTS evidence (
    id TEXT PRIMARY KEY, owner_id TEXT NOT NULL,
    shipment_id TEXT NOT NULL REFERENCES shipments(id),
    charge_id TEXT REFERENCES charges(id),
    kind TEXT NOT NULL CHECK (kind IN ('bol','pod','invoice','email','photo','receipt')),
    filename TEXT NOT NULL, storage_key TEXT, content_type TEXT,
    size_bytes INTEGER, sha256 TEXT,
    extraction_status TEXT NOT NULL DEFAULT 'pending',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS deadlines (
    id TEXT PRIMARY KEY, owner_id TEXT NOT NULL,
    claim_id TEXT NOT NULL REFERENCES claims(id),
    kind TEXT NOT NULL, due_date DATE NOT NULL,
    reminded BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS followup_drafts (
    id TEXT PRIMARY KEY, owner_id TEXT NOT NULL,
    claim_id TEXT NOT NULL REFERENCES claims(id),
    recipient TEXT NOT NULL, subject TEXT NOT NULL, body TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','approved','rejected','sent','failed')),
    approved_by TEXT, approved_at TIMESTAMPTZ,
    rejected_by TEXT, rejected_at TIMESTAMPTZ, rejection_reason TEXT, sent_at TIMESTAMPTZ,
    send_provider TEXT, provider_message_id TEXT, send_error TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS audit_log (
    id SERIAL PRIMARY KEY, owner_id TEXT, actor TEXT NOT NULL, role TEXT,
    action TEXT NOT NULL, entity_type TEXT NOT NULL, entity_id TEXT, detail TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Upgrade path from 0001: add scoping/metadata columns if missing.
ALTER TABLE users ADD COLUMN IF NOT EXISTS org_id TEXT;
UPDATE users SET org_id = id WHERE org_id IS NULL;
ALTER TABLE users ALTER COLUMN org_id SET NOT NULL;
ALTER TABLE shipments ADD COLUMN IF NOT EXISTS owner_id TEXT;
ALTER TABLE charges ADD COLUMN IF NOT EXISTS owner_id TEXT;
ALTER TABLE claims ADD COLUMN IF NOT EXISTS owner_id TEXT;
ALTER TABLE evidence ADD COLUMN IF NOT EXISTS owner_id TEXT;
ALTER TABLE evidence ADD COLUMN IF NOT EXISTS content_type TEXT;
ALTER TABLE evidence ADD COLUMN IF NOT EXISTS size_bytes INTEGER;
ALTER TABLE evidence ADD COLUMN IF NOT EXISTS sha256 TEXT;
ALTER TABLE deadlines ADD COLUMN IF NOT EXISTS owner_id TEXT;
ALTER TABLE followup_drafts ADD COLUMN IF NOT EXISTS owner_id TEXT;
ALTER TABLE audit_log ADD COLUMN IF NOT EXISTS owner_id TEXT;
-- Shipment references are unique per organization, not globally.
ALTER TABLE shipments DROP CONSTRAINT IF EXISTS shipments_reference_key;

CREATE INDEX IF NOT EXISTS idx_shipments_owner ON shipments(owner_id);
CREATE INDEX IF NOT EXISTS idx_charges_owner ON charges(owner_id);
CREATE INDEX IF NOT EXISTS idx_claims_owner ON claims(owner_id);
CREATE INDEX IF NOT EXISTS idx_evidence_owner ON evidence(owner_id);
CREATE INDEX IF NOT EXISTS idx_deadlines_owner ON deadlines(owner_id);
CREATE INDEX IF NOT EXISTS idx_followups_owner ON followup_drafts(owner_id);
CREATE INDEX IF NOT EXISTS idx_audit_owner ON audit_log(owner_id);
CREATE INDEX IF NOT EXISTS idx_audit_log_action ON audit_log(action);
CREATE INDEX IF NOT EXISTS idx_audit_log_entity ON audit_log(entity_type, entity_id);
CREATE INDEX IF NOT EXISTS idx_audit_log_created ON audit_log(created_at DESC);

-- 0003: deadline reminders + recovery analytics (see migrations/0003).
ALTER TABLE claims ADD COLUMN IF NOT EXISTS submitted_date DATE;
ALTER TABLE claims ADD COLUMN IF NOT EXISTS paid_date DATE;
CREATE TABLE IF NOT EXISTS reminder_states (
    id TEXT PRIMARY KEY,
    owner_id TEXT NOT NULL,
    claim_id TEXT NOT NULL REFERENCES claims(id),
    milestone TEXT NOT NULL,
    acknowledged_at TIMESTAMPTZ,
    snoozed_until DATE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (owner_id, claim_id, milestone)
);
CREATE INDEX IF NOT EXISTS idx_reminder_states_owner ON reminder_states(owner_id);
CREATE INDEX IF NOT EXISTS idx_reminder_states_claim ON reminder_states(claim_id);
