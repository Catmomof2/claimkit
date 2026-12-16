"""Follow-up automation — drafts only, human approval required.

HUMAN-APPROVAL GATE (non-negotiable, see docs/product-requirements.md §6):

- ``draft_followup()`` / ``generate_draft_for_claim()`` /
  ``generate_followup_drafts_for_overdue()`` create drafts. They NEVER
  send anything. Every draft is stored with ``status="draft"``.
- ``approve_followup()`` records who approved it and when — that is
  the explicit approval record. ``reject_followup()`` records a
  rejection the same way.
- ``send_followup()`` raises ``ApprovalRequiredError`` unless the draft
  is approved. There is no code path in this repo that sends an email
  without an explicit approval record.
- Sending uses Resend or SMTP from environment config only, records
  provider + message id, is idempotent, and fails closed (503) in
  real-data mode when no provider is configured. Demo mode simulates.

Storage: demo mode keeps drafts in memory; real-data mode persists them
in ``followup_drafts`` scoped to the caller's organization.

Approval queue: drafts with ``status="draft"`` are the queue, listed
by GET /followups?status=draft. Approval / rejection are separate
endpoints (see api/followups.py) and are blocked for the ``viewer``
role (see services/auth.py).
"""
from dataclasses import dataclass, field
from datetime import date, datetime, timezone

from models.models import ChargeStatus, ClaimStatus
from services import audit_log, claims_service


class ApprovalRequiredError(Exception):
    """Raised when sending is attempted without human approval."""


@dataclass
class FollowUpDraft:
    id: str
    claim_id: str
    to: str
    subject: str
    body: str
    status: str = "draft"  # draft | approved | rejected | sent | failed
    approved_by: str | None = None
    approved_at: str | None = None
    rejected_by: str | None = None
    rejected_at: str | None = None
    rejection_reason: str | None = None
    sent_at: str | None = None
    send_provider: str | None = None
    provider_message_id: str | None = None
    send_error: str | None = None


_DRAFTS: dict[str, FollowUpDraft] = {}

def _db_mode(owner_id: str | None) -> bool:
    from services import config
    if config.real_data_mode():
        if not owner_id or owner_id == "demo":
            raise PermissionError("Real-data mode requires an authenticated organization.")
        return True
    return False


def _row_draft(row) -> FollowUpDraft:
    def iso(v):
        return v.isoformat() if hasattr(v, "isoformat") else v
    return FollowUpDraft(
        id=row["id"], claim_id=row["claim_id"], to=row["recipient"],
        subject=row["subject"], body=row["body"], status=row["status"],
        approved_by=row["approved_by"], approved_at=iso(row["approved_at"]),
        rejected_by=row["rejected_by"], rejected_at=iso(row["rejected_at"]),
        rejection_reason=row["rejection_reason"], sent_at=iso(row["sent_at"]),
        send_provider=row.get("send_provider"),
        provider_message_id=row.get("provider_message_id"),
        send_error=row.get("send_error"))


def _persist(draft: FollowUpDraft, owner_id: str) -> None:
    from sqlalchemy import update
    from services import db
    def parse(v):
        return datetime.fromisoformat(v) if v else None
    with db.connection() as conn:
        conn.execute(update(db.followup_drafts)
                     .where(db.followup_drafts.c.id == draft.id,
                            db.followup_drafts.c.owner_id == owner_id)
                     .values(status=draft.status, approved_by=draft.approved_by,
                             approved_at=parse(draft.approved_at),
                             rejected_by=draft.rejected_by,
                             rejected_at=parse(draft.rejected_at),
                             rejection_reason=draft.rejection_reason,
                             sent_at=parse(draft.sent_at), send_provider=draft.send_provider,
                             provider_message_id=draft.provider_message_id,
                             send_error=draft.send_error))


def _evidence_summary(claim_id: str, owner_id: str | None = None) -> str:
    claim = claims_service.get_claim(claim_id, owner_id)
    if claim is None:
        return "Evidence: claim not found."
    charges = [c for c in claims_service.list_charges(owner_id) if c.id in claim.charge_ids]
    lines = []
    for c in charges:
        evidence = "evidence on file" if c.status != ChargeStatus.EVIDENCE_MISSING else "EVIDENCE MISSING"
        lines.append(f"- {c.type.value}: ${c.amount:.2f} — {c.description} ({evidence})")
    return "\n".join(lines) if lines else "Evidence: no charges on this claim."


def draft_followup(claim_id: str, to: str, subject: str, body: str, actor: str = "system",
                   owner_id: str | None = None) -> FollowUpDraft:
    """Create a follow-up draft. Does NOT send anything."""
    if _db_mode(owner_id):
        from services import db
        draft = FollowUpDraft(id=db.new_id("fu"), claim_id=claim_id, to=to,
                              subject=subject, body=body)
        with db.connection() as conn:
            conn.execute(db.followup_drafts.insert().values(
                id=draft.id, owner_id=owner_id, claim_id=claim_id, recipient=to,
                subject=subject, body=body, status="draft"))
    else:
        draft = FollowUpDraft(
            id=f"fu_{len(_DRAFTS) + 1:03d}", claim_id=claim_id, to=to,
            subject=subject, body=body)
        _DRAFTS[draft.id] = draft
    audit_log.log_event(actor, "draft.generated", "followup", draft.id,
                        detail=f"Draft for claim {claim_id} to {to}", owner_id=owner_id)
    return draft


def generate_draft_for_claim(claim_id: str, to: str | None = None, actor: str = "system",
                             owner_id: str | None = None) -> FollowUpDraft:
    """Generate a draft follow-up for one claim, with amount, deadline,
    and evidence summary in the body. Saved as DRAFT only."""
    claim = claims_service.get_claim(claim_id, owner_id)
    if claim is None:
        raise ValueError(f"Unknown claim: {claim_id}")
    to = to or f"billing@{claim.counterparty.lower().replace(' ', '').replace('.', '')}.example.com"
    subject = (
        f"Follow-up: Claim {claim.id} — ${claim.total_claimed:.2f} "
        f"— filing deadline {claim.filing_deadline.isoformat()}"
    )
    body = (
        f"Hello,\n\n"
        f"We are following up on claim {claim.id} for shipment {claim.shipment_id} "
        f"({claim.counterparty}).\n\n"
        f"Amount claimed: ${claim.total_claimed:.2f}\n"
        f"Amount recovered so far: ${claim.total_recovered:.2f}\n"
        f"Filing deadline: {claim.filing_deadline.isoformat()}\n"
        f"Claim status: {claim.status.value}\n\n"
        f"Charges and evidence:\n{_evidence_summary(claim_id, owner_id)}\n\n"
        f"Please confirm receipt and advise on reimbursement timing.\n\n"
        f"[DRAFT — requires human approval before sending. "
        f"Generated by ClaimKit; no email has been sent.]\n"
    )
    return draft_followup(claim_id, to, subject, body, actor=actor, owner_id=owner_id)


def generate_followup_drafts_for_overdue(
    as_of: date | None = None, actor: str = "system", owner_id: str | None = None
) -> list[FollowUpDraft]:
    """Generate one draft per overdue / unpaid claim.

    A claim qualifies when it is unpaid (draft / ready / submitted /
    partially_paid) and its filing deadline is past or within 7 days.
    Paid and denied claims are skipped. A claim that already has a
    draft (any status) is skipped, so re-running never duplicates.
    """
    as_of = as_of or date.today()
    unpaid = (ClaimStatus.DRAFT, ClaimStatus.READY, ClaimStatus.SUBMITTED, ClaimStatus.PARTIALLY_PAID)
    drafts: list[FollowUpDraft] = []
    for claim in claims_service.list_claims(owner_id):
        if claim.status not in unpaid:
            continue
        if (claim.filing_deadline - as_of).days > 7:
            continue
        if any(d.claim_id == claim.id for d in list_drafts(owner_id=owner_id)):
            continue
        drafts.append(generate_draft_for_claim(claim.id, actor=actor, owner_id=owner_id))
    return drafts


def approve_followup(draft_id: str, approved_by: str, owner_id: str | None = None) -> FollowUpDraft:
    """Human approval step. Records approver + timestamp."""
    draft = get_draft(draft_id, owner_id)
    if draft is None:
        raise KeyError(draft_id)
    if draft.status == "sent":
        raise ValueError("Follow-up already sent; cannot re-approve.")
    if draft.status == "rejected":
        raise ValueError("Follow-up was rejected; create a new draft instead.")
    draft.status = "approved"
    draft.approved_by = approved_by
    draft.approved_at = datetime.now(timezone.utc).isoformat()
    if _db_mode(owner_id):
        _persist(draft, owner_id)
    audit_log.log_event(approved_by, "draft.approved", "followup", draft.id,
                        detail=f"Approved draft for claim {draft.claim_id}",
                        owner_id=owner_id)
    return draft


def reject_followup(draft_id: str, rejected_by: str, reason: str | None = None, owner_id: str | None = None) -> FollowUpDraft:
    """Human rejection step. Records rejecter, timestamp, and reason."""
    draft = get_draft(draft_id, owner_id)
    if draft is None:
        raise KeyError(draft_id)
    if draft.status == "sent":
        raise ValueError("Follow-up already sent; cannot reject.")
    draft.status = "rejected"
    draft.rejected_by = rejected_by
    draft.rejected_at = datetime.now(timezone.utc).isoformat()
    draft.rejection_reason = reason
    if _db_mode(owner_id):
        _persist(draft, owner_id)
    audit_log.log_event(rejected_by, "draft.rejected", "followup", draft.id,
                        detail=f"Rejected draft for claim {draft.claim_id}: {reason or ''}",
                        owner_id=owner_id)
    return draft


def send_followup(draft_id: str, actor: str = "system", owner_id: str | None = None) -> FollowUpDraft:
    """Send an approved follow-up — approval gate enforced here.

    Raises ApprovalRequiredError for any draft that is not approved,
    and logs the blocked attempt to the audit log.
    Real-data mode sends via the configured provider (Resend, else
    SMTP; see services/email.py) and fails closed when unconfigured.
    Demo mode never sends: it records a labelled simulation.
    """
    draft = get_draft(draft_id, owner_id)
    if draft is None:
        raise KeyError(draft_id)
    if draft.status == "sent":
        return draft  # idempotent: never re-send
    if draft.status not in ("approved", "failed") or not draft.approved_by:
        audit_log.log_event(actor, "draft.send_blocked", "followup", draft.id,
                            detail=f"Send blocked: status is '{draft.status}', not 'approved'",
                            owner_id=owner_id)
        raise ApprovalRequiredError(
            f"Follow-up {draft_id} is '{draft.status}', not 'approved'. "
            "A human must approve it before it can be sent."
        )
    from services import config, email as email_service
    if not config.real_data_mode():
        # Demo/sample mode NEVER sends real email: labelled simulation.
        draft.status = "sent"
        draft.sent_at = datetime.now(timezone.utc).isoformat()
        draft.send_provider = "demo-simulated"
        draft.provider_message_id = None
        draft.send_error = None
        audit_log.log_event(actor, "draft.sent", "followup", draft.id,
                            detail=f"Sent (demo simulation, no email sent) to {draft.to}",
                            owner_id=owner_id)
        return draft
    try:
        provider, message_id = email_service.send_email(
            draft.to, draft.subject, draft.body)
    except email_service.EmailNotConfigured:
        audit_log.log_event(actor, "draft.send_blocked", "followup", draft.id,
                            detail="Send blocked: email provider not configured",
                            owner_id=owner_id)
        raise
    except email_service.InvalidRecipient:
        audit_log.log_event(actor, "draft.send_blocked", "followup", draft.id,
                            detail=f"Send blocked: invalid recipient {draft.to}",
                            owner_id=owner_id)
        raise
    except email_service.EmailSendError as exc:
        draft.status = "failed"
        draft.send_error = str(exc)
        if _db_mode(owner_id):
            _persist(draft, owner_id)
        audit_log.log_event(actor, "draft.send_failed", "followup", draft.id,
                            detail=f"Send failed: {exc}", owner_id=owner_id)
        raise
    draft.status = "sent"
    draft.sent_at = datetime.now(timezone.utc).isoformat()
    draft.send_provider = provider
    draft.provider_message_id = message_id
    draft.send_error = None
    if _db_mode(owner_id):
        _persist(draft, owner_id)
    audit_log.log_event(actor, "draft.sent", "followup", draft.id,
                        detail=f"Sent via {provider} to {draft.to} (id {message_id})",
                        owner_id=owner_id)
    return draft

def get_draft(draft_id: str, owner_id: str | None = None) -> FollowUpDraft | None:
    if _db_mode(owner_id):
        from sqlalchemy import select
        from services import db
        with db.connection() as conn:
            row = conn.execute(
                select(db.followup_drafts)
                .where(db.followup_drafts.c.id == draft_id,
                       db.followup_drafts.c.owner_id == owner_id)).mappings().first()
        return _row_draft(row) if row else None
    return _DRAFTS.get(draft_id)


def list_drafts(status: str | None = None, owner_id: str | None = None) -> list[FollowUpDraft]:
    """The approval queue: all drafts, or only those with a given status."""
    if _db_mode(owner_id):
        from sqlalchemy import select
        from services import db
        stmt = select(db.followup_drafts).where(db.followup_drafts.c.owner_id == owner_id)
        if status is not None:
            stmt = stmt.where(db.followup_drafts.c.status == status)
        with db.connection() as conn:
            return [_row_draft(r) for r in conn.execute(stmt).mappings().all()]
    drafts = list(_DRAFTS.values())
    return [d for d in drafts if status is None or d.status == status]


def clear() -> None:
    """Test helper only — never expose via the API."""
    _DRAFTS.clear()
