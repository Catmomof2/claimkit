"""Deadline reminders + recovery analytics endpoints.

In-app/API only: reminders never send email, and the follow-up
human-approval gate is unchanged. Org-scoped in real-data mode;
labelled sample data in demo mode.
"""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from models.roles import CAN_READ, Role
from services import analytics, audit_log
from services.auth import require_roles

router = APIRouter(tags=["analytics"])
CAN_MANAGE_REMINDERS = (Role.ADMIN, Role.STAFF)


class ReminderStateRequest(BaseModel):
    milestone: str
    snooze_days: int | None = Field(default=None, ge=1, le=90)


@router.get("/deadlines/reminders")
def reminders(as_of: date | None = None,
              at_risk_days: int = Query(default=analytics.DEFAULT_AT_RISK_DAYS, ge=0, le=90),
              principal=Depends(require_roles(*CAN_READ))):
    return analytics.list_reminders(principal.org_id, as_of=as_of,
                                    at_risk_days=at_risk_days)


@router.post("/deadlines/reminders/{claim_id}/acknowledge")
def acknowledge(claim_id: str, payload: ReminderStateRequest,
                principal=Depends(require_roles(*CAN_MANAGE_REMINDERS))):
    state = analytics.set_reminder_state(
        principal.org_id, claim_id, payload.milestone, acknowledged=True)
    if state is None:
        raise HTTPException(status_code=404, detail=f"Unknown claim: {claim_id}")
    audit_log.log_event(principal.actor, "reminder.acknowledged", "claim", claim_id,
                        detail=f"Deadline reminder {payload.milestone} acknowledged",
                        role=principal.role.value, owner_id=principal.org_id)
    return state


@router.post("/deadlines/reminders/{claim_id}/snooze")
def snooze(claim_id: str, payload: ReminderStateRequest,
           principal=Depends(require_roles(*CAN_MANAGE_REMINDERS))):
    state = analytics.set_reminder_state(
        principal.org_id, claim_id, payload.milestone,
        snooze_days=payload.snooze_days or 3)
    if state is None:
        raise HTTPException(status_code=404, detail=f"Unknown claim: {claim_id}")
    audit_log.log_event(principal.actor, "reminder.snoozed", "claim", claim_id,
                        detail=f"Deadline reminder {payload.milestone} snoozed",
                        role=principal.role.value, owner_id=principal.org_id)
    return state


@router.get("/analytics/recovery")
def recovery(as_of: date | None = None,
             at_risk_days: int = Query(default=analytics.DEFAULT_AT_RISK_DAYS, ge=0, le=90),
             principal=Depends(require_roles(*CAN_READ))):
    return analytics.recovery_analytics(principal.org_id, as_of=as_of,
                                        at_risk_days=at_risk_days)
