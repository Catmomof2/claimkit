"""Shipments endpoints. Errors are clear 404s, logged to the audit log."""
from fastapi import APIRouter, Depends, HTTPException

from models.roles import CAN_READ
from services import audit_log, claims_service
from services.auth import require_roles

router = APIRouter(prefix="/shipments", tags=["shipments"])


@router.get("")
def list_shipments(principal=Depends(require_roles(*CAN_READ))):
    return claims_service.list_shipments(principal.org_id)


@router.get("/{shipment_id}")
def get_shipment(shipment_id: str, principal=Depends(require_roles(*CAN_READ))):
    shipment = claims_service.get_shipment(shipment_id, principal.org_id)
    if shipment is None:
        audit_log.log_event(principal.actor, "shipment.not_found", "shipment", shipment_id,
                            detail=f"Unknown shipment ID requested: {shipment_id}",
                            role=principal.role.value, owner_id=principal.org_id)
        raise HTTPException(status_code=404, detail=f"Unknown shipment: {shipment_id}")
    charges = claims_service.charges_for_shipment(shipment_id, principal.org_id)
    return {"shipment": shipment, "charges": charges}


from datetime import date as _date

from pydantic import BaseModel as _BaseModel

from models.models import ChargeStatus as _ChargeStatus
from models.models import ChargeType as _ChargeType
from models.roles import CAN_CREATE_CLAIM as _CAN_WRITE


class CreateShipmentRequest(_BaseModel):
    reference: str
    origin: str
    destination: str
    carrier: str
    pickup_date: _date
    delivery_date: _date


class CreateChargeRequest(_BaseModel):
    shipment_id: str
    type: _ChargeType
    description: str
    amount: float
    basis: str | None = None
    status: _ChargeStatus = _ChargeStatus.IDENTIFIED


@router.post("", status_code=201)
def create_shipment(payload: CreateShipmentRequest,
                    principal=Depends(require_roles(*_CAN_WRITE))):
    """Create a shipment in the caller's workspace (real-data mode)."""
    try:
        shipment = claims_service.create_shipment(
            principal.org_id, payload.reference, payload.origin,
            payload.destination, payload.carrier, payload.pickup_date,
            payload.delivery_date)
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    audit_log.log_event(principal.actor, "shipment.created", "shipment", shipment.id,
                        detail=f"Shipment {payload.reference} created",
                        role=principal.role.value, owner_id=principal.org_id)
    return shipment


charges_router = APIRouter(prefix="/charges", tags=["charges"])


@charges_router.get("")
def list_charges(principal=Depends(require_roles(*CAN_READ))):
    return claims_service.list_charges(principal.org_id)


@charges_router.post("", status_code=201)
def create_charge(payload: CreateChargeRequest,
                  principal=Depends(require_roles(*_CAN_WRITE))):
    try:
        charge = claims_service.create_charge(
            principal.org_id, payload.shipment_id, payload.type,
            payload.description, payload.amount, payload.basis, payload.status)
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    audit_log.log_event(principal.actor, "charge.created", "charge", charge.id,
                        detail=f"{payload.type.value} ${payload.amount:.2f} "
                               f"for shipment {payload.shipment_id}",
                        role=principal.role.value, owner_id=principal.org_id)
    return charge
