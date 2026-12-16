-- 0003_reminders_analytics.sql — deadline reminders + recovery analytics.
-- Idempotent: safe to run over 0002 (or a fresh database after 0002).
-- Apply with: psql "$DATABASE_URL" -f database/migrations/0003_reminders_analytics.sql
-- (or paste into the Supabase SQL editor).

-- Reimbursement timing for analytics. Nullable on purpose: average days
-- to reimbursement is only computed for claims carrying both dates.
ALTER TABLE claims ADD COLUMN IF NOT EXISTS submitted_date DATE;
ALTER TABLE claims ADD COLUMN IF NOT EXISTS paid_date DATE;

-- In-app deadline reminder acknowledgement/snooze state, per organization.
-- Reminders never send email; this only records what a user dismissed.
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
