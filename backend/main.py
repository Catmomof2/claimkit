"""ClaimKit API — FastAPI entrypoint.

Run:  uvicorn main:app --reload --port 8000
Docs:  http://localhost:8000/docs

Without DATABASE_URL the service runs the labelled sample demo on the
in-memory store. With DATABASE_URL set it runs real-data mode:
PostgreSQL persistence, verified Supabase JWT required on every
endpoint, per-organization scoping, and fail-closed behaviour if auth
is not configured (see docs/architecture.md).

CORS: the dashboard calls this API from the browser, so the allowed
origins come from the CORS_ORIGINS env var (comma-separated). Default is
local development only — set it to the deployed frontend's origin on the
host (for example https://claimkit.vercel.app).
"""
import os

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api import analytics as analytics_router
from api import audit as audit_router
from api import claims as claims_router
from api import deadlines as deadlines_router
from api import documents as documents_router
from api import evidence as evidence_router
from api import followups as followups_router
from api import library as library_router
from api import shipments as shipments_router
from api import uploads as uploads_router


def _cors_origins() -> list[str]:
    raw = os.environ.get("CORS_ORIGINS", "http://localhost:3000")
    return [origin.strip() for origin in raw.split(",") if origin.strip()]


app = FastAPI(
    title="ClaimKit API",
    description="Automated business claims recovery for freight brokers.",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins(),
    allow_credentials=False,
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["*"],
)

app.include_router(shipments_router.router)
app.include_router(shipments_router.charges_router)
app.include_router(claims_router.router)
app.include_router(deadlines_router.router)
app.include_router(followups_router.router)
app.include_router(audit_router.router)
app.include_router(documents_router.router)
app.include_router(uploads_router.router)
app.include_router(evidence_router.router)
app.include_router(library_router.router)
app.include_router(analytics_router.router)


@app.get("/health")
def health() -> dict:
    from services import config
    return {"status": "ok", "service": "claimkit-api", "version": "0.1.0",
            "mode": "real-data" if config.real_data_mode() else "demo",
            "auth_configured": config.auth_configured(),
            "storage_configured": config.r2_configured()}
