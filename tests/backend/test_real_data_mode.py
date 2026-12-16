"""Real-data mode: Postgres/SQLite persistence + Supabase JWT auth.

Uses a temp SQLite DATABASE_URL (same SQLAlchemy code paths as
Postgres) and HS256 tokens signed with a test SUPABASE_JWT_SECRET.
No network, no real credentials.
"""
import os
import time

import jwt
import pytest
from fastapi.testclient import TestClient

SECRET = "test-only-jwt-secret-not-a-real-credential-0123456789"


@pytest.fixture()
def real_client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/claimkit-test.db")
    monkeypatch.setenv("SUPABASE_JWT_SECRET", SECRET)
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("CLAIMKIT_BOOTSTRAP_ADMIN_EMAILS", "admin@example.com")
    for var in ("R2_ENDPOINT", "R2_ACCESS_KEY_ID", "R2_SECRET_ACCESS_KEY", "R2_BUCKET"):
        monkeypatch.delenv(var, raising=False)
    from services import db
    db.reset_engine_for_tests()
    from main import app
    yield TestClient(app)
    db.reset_engine_for_tests()


def token(sub, email, org=None, role=None):
    claims = {
        "sub": sub, "email": email, "aud": "authenticated",
        "iss": "https://example.supabase.co/auth/v1",
        "exp": int(time.time()) + 3600,
        "app_metadata": {k: v for k, v in
                         (("org_id", org), ("role", role)) if v},
    }
    return jwt.encode(claims, SECRET, algorithm="HS256")


def auth(t):
    return {"Authorization": f"Bearer {t}"}


ADMIN = lambda: token("user-admin", "admin@example.com", org="org-a")  # noqa: E731
STAFF_B = lambda: token("user-b", "b@example.com", org="org-b", role="staff")  # noqa: E731
VIEWER_A = lambda: token("user-v", "v@example.com", org="org-a", role="viewer")  # noqa: E731


def make_shipment(client, headers, reference="REAL-1"):
    r = client.post("/shipments", headers=headers, json={
        "reference": reference, "origin": "Tacoma, WA",
        "destination": "Portland, OR", "carrier": "Real Carrier",
        "pickup_date": "2026-12-01", "delivery_date": "2026-12-02"})
    assert r.status_code == 201, r.text
    return r.json()


def test_real_mode_requires_token_and_header_grants_nothing(real_client):
    assert real_client.get("/shipments").status_code == 401
    # The demo role header must not grant anything in real mode.
    r = real_client.get("/shipments", headers={"X-ClaimKit-Role": "admin"})
    assert r.status_code == 401
    r = real_client.get("/shipments", headers=auth("not-a-token"))
    assert r.status_code == 401


def test_real_mode_fails_closed_without_auth_config(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/x.db")
    monkeypatch.delenv("SUPABASE_URL", raising=False)
    monkeypatch.delenv("SUPABASE_JWT_SECRET", raising=False)
    from services import db
    db.reset_engine_for_tests()
    from main import app
    client = TestClient(app)
    assert client.get("/shipments").status_code == 503
    assert client.get("/health").json()["mode"] == "real-data"
    db.reset_engine_for_tests()


def test_empty_workspace_has_no_sample_rows(real_client):
    r = real_client.get("/shipments", headers=auth(ADMIN()))
    assert r.status_code == 200 and r.json() == []
    assert real_client.get("/claims", headers=auth(ADMIN())).json() == []


def test_db_crud_packet_deadline_and_followup_gate(real_client):
    h = auth(ADMIN())
    shipment = make_shipment(real_client, h)
    charge = real_client.post("/charges", headers=h, json={
        "shipment_id": shipment["id"], "type": "detention",
        "description": "Waited 5.5h, 2h free", "amount": 262.50,
        "basis": "3.5 billable hrs x $75/hr", "status": "included"})
    assert charge.status_code == 201, charge.text
    claim = real_client.post("/claims", headers=h, json={
        "shipment_id": shipment["id"], "counterparty": "Real Shipper",
        "filing_deadline": "2026-12-20"})
    assert claim.status_code == 201, claim.text
    claim = claim.json()
    assert claim["total_claimed"] == 262.50
    assert claim["charge_ids"] == [charge.json()["id"]]

    packet = real_client.get(f"/claims/{claim['id']}/packet", headers=h)
    assert packet.status_code == 200 and packet.json()["complete"] is True

    moved = real_client.patch(f"/claims/{claim['id']}/deadline", headers=h,
                              json={"filing_deadline": "2026-12-27"})
    assert moved.status_code == 200
    assert moved.json()["filing_deadline"] == "2026-12-27"

    gen = real_client.post("/followups/generate-overdue", headers=h,
                           json={"as_of": "2026-12-21"})
    assert gen.status_code == 201 and gen.json()["generated"] == 1
    draft = gen.json()["drafts"][0]
    # Approval gate holds in DB mode too.
    assert real_client.post(f"/followups/{draft['id']}/send", headers=h).status_code == 403
    ok = real_client.post(f"/followups/{draft['id']}/approve", headers=h,
                          json={"approved_by": "admin@example.com"})
    assert ok.status_code == 200 and ok.json()["status"] == "approved"
    # No email provider configured in this fixture: fail closed.
    sent = real_client.post(f"/followups/{draft['id']}/send", headers=h)
    assert sent.status_code == 503

    audit = real_client.get("/audit-log", headers=h).json()
    actions = {a["action"] for a in audit}
    assert {"shipment.created", "claim.created", "draft.approved"} <= actions


def test_cross_account_isolation(real_client):
    shipment = make_shipment(real_client, auth(ADMIN()))
    other = auth(STAFF_B())
    assert real_client.get("/shipments", headers=other).json() == []
    assert real_client.get(f"/shipments/{shipment['id']}", headers=other).status_code == 404
    assert real_client.get("/claims", headers=other).json() == []
    other_audit = real_client.get("/audit-log", headers=other).json()
    assert all(a["action"] != "shipment.created" for a in other_audit)
    # Cannot attach a claim to another org's shipment.
    r = real_client.post("/claims", headers=other, json={
        "shipment_id": shipment["id"], "counterparty": "X",
        "filing_deadline": "2026-12-20"})
    assert r.status_code == 404


def test_viewer_cannot_write(real_client):
    r = real_client.post("/shipments", headers=auth(VIEWER_A()), json={
        "reference": "V-1", "origin": "A", "destination": "B", "carrier": "C",
        "pickup_date": "2026-12-01", "delivery_date": "2026-12-02"})
    assert r.status_code == 403


def test_upload_refused_without_r2_in_real_mode(real_client):
    shipment = make_shipment(real_client, auth(ADMIN()))
    r = real_client.post(
        "/documents/upload", headers=auth(ADMIN()),
        data={"shipment_id": shipment["id"], "kind": "bol"},
        files={"file": ("bol.txt", b"hello", "text/plain")})
    assert r.status_code == 503
    assert "R2" in r.json()["detail"]


def test_demo_mode_unchanged(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    from main import app
    client = TestClient(app)
    assert client.get("/health").json()["mode"] == "demo"
    shipments = client.get("/shipments").json()
    assert shipments and shipments[0]["reference"].startswith("SAMPLE-")
