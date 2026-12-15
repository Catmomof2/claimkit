"""Evidence management endpoints."""
from fastapi import APIRouter, Depends

from models.roles import CAN_READ
from services import evidence as evidence_service
from services.auth import require_roles

router = APIRouter(prefix="/evidence", tags=["evidence"])


@router.get("")
def list_evidence(shipment_id: str | None = None, charge_id: str | None = None,
                  principal=Depends(require_roles(*CAN_READ))):
    return evidence_service.list_evidence(shipment_id=shipment_id, charge_id=charge_id, owner_id=principal.org_id)


from fastapi import HTTPException, Response

from services import storage


@router.get("/{evidence_id}/download")
def download_evidence(evidence_id: str, principal=Depends(require_roles(*CAN_READ))):
    """Serve evidence bytes only to the owning organization.

    Real files live in R2 under a private key; there is no public URL.
    Demo-mode sample rows have no stored bytes and return 404.
    """
    record = evidence_service.get_evidence(evidence_id, owner_id=principal.org_id)
    if record is None or not record.storage_key:
        raise HTTPException(status_code=404, detail=f"Unknown evidence: {evidence_id}")
    try:
        data, content_type = storage.download_file(record.storage_key)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc))
    except Exception as exc:  # object missing / storage error
        raise HTTPException(status_code=404, detail=f"Evidence file unavailable: {exc}")
    return Response(content=data, media_type=content_type, headers={
        "Content-Disposition": f'attachment; filename="{record.filename}"'})
