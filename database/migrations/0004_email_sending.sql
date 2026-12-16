-- ClaimKit migration 0004: email sending metadata for follow-ups.
-- Idempotent. Apply after 0003. Sending stays behind the human-approval
-- gate; these columns only record what the provider did.
ALTER TABLE followup_drafts ADD COLUMN IF NOT EXISTS send_provider TEXT;
ALTER TABLE followup_drafts ADD COLUMN IF NOT EXISTS provider_message_id TEXT;
ALTER TABLE followup_drafts ADD COLUMN IF NOT EXISTS send_error TEXT;
-- Allow the 'failed' status (approved, provider error, retryable).
ALTER TABLE followup_drafts DROP CONSTRAINT IF EXISTS followup_drafts_status_check;
ALTER TABLE followup_drafts ADD CONSTRAINT followup_drafts_status_check
    CHECK (status IN ('draft','approved','rejected','sent','failed'));
