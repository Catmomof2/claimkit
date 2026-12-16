"""Deadline reminders + recovery analytics.

Demo mode computes from labelled sample data; real mode is org-scoped
with persisted acknowledgement/snooze. No email is ever sent.
"""
import os
import time
from datetime import date

import jwt
import pytest
from fastapi.testclient import TestClient

SECRET = "test-secret-for-analytics"


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    from services import analytics
    analytics.clear_demo_state()
    yield
    analytics.clear_demo_state()


def demo_client():
    from main import app
    return TestClient(app)


def test_reminder_windows_and_statuses():
    from services import analytics
    # Sample deadlines: clm_003 2026-11-18, clm_002 2026-11-20, clm_001 2026-12-04.
    out = analytics.list_reminders("demo", as_of=date(2026, 11, 17))
    by_id = {r["claim_id"]: r for r in out["reminders"]}
    assert by_id["clm_003"]["days_left"] == 1
    assert by_id["clm_003"]["status"] == "at_risk"
    assert by_id["clm_003"]["active_milestone"] == "1"
    assert by_id["clm_002"]["active_milestone"] == "3"
    assert by_id["clm_001"]["status"] == "ok"  # 17 days, outside 14-day window
    assert by_id["clm_001"]["active_milestone"] == "30"
    schedule = {s["milestone"]: s["remind_on"] for s in by_id["clm_001"]["schedule"]}
    assert schedule["30"] == "2026-11-04" and schedule["0"] == "2026-12-04"
    assert schedule["overdue"] == "2026-12-05"

    overdue = analytics.list_reminders("demo", as_of=date(2026, 12, 10))
    assert overdue["counts"]["overdue"] == 3
    assert all(r["active_milestone"] == "overdue" for r in overdue["reminders"])

    # Configurable at-risk window.
    wide = analytics.list_reminders("demo", as_of=date(2026, 11, 17), at_risk_days=30)
    assert wide["counts"]["at_risk"] == 3


def test_demo_acknowledge_and_snooze():
    client = demo_client()
    before = client.get("/deadlines/reminders",
                        params={"as_of": "2026-11-17"}).json()
    assert before["counts"]["needs_attention"] == 3
    r = client.post("/deadlines/reminders/clm_003/acknowledge",
                    headers={"X-ClaimKit-Role": "staff"},
                    json={"milestone": "1"})
    assert r.status_code == 200 and r.json()["acknowledged_at"]
    r = client.post("/deadlines/reminders/clm_002/snooze",
                    headers={"X-ClaimKit-Role": "staff"},
                    json={"milestone": "3", "snooze_days": 5})
    assert r.status_code == 200 and r.json()["snoozed_until"]
    after = client.get("/deadlines/reminders",
                       params={"as_of": "2026-11-17"}).json()
    # Snooze recorded relative to today, so only the ack is asserted here.
    acked = next(x for x in after["reminders"] if x["claim_id"] == "clm_003")
    assert acked["needs_attention"] is False
    # Viewer cannot acknowledge; unknown claim 404s.
    assert client.post("/deadlines/reminders/clm_001/acknowledge",
                       json={"milestone": "30"}).status_code == 403
    assert client.post("/deadlines/reminders/nope/acknowledge",
                       headers={"X-ClaimKit-Role": "staff"},
                       json={"milestone": "1"}).status_code == 404


def test_demo_analytics_math():
    out = demo_client().get("/analytics/recovery",
                            params={"as_of": "2026-11-17"}).json()
    totals = out["totals"]
    assert totals["identified"] == 892.50
    assert totals["claimed"] == 892.50
    assert totals["recovered"] == 0
    assert totals["recovery_rate"] == 0
    # No paid claims with dates: null, never invented.
    assert out["average_days_to_reimbursement"] is None
    assert out["charges_by_type"]["detention"] == {"count": 1, "amount": 262.50}
    assert out["by_carrier"]["Sample Carrier LLC"]["claimed"] == 892.50
    assert out["by_counterparty"]["Sample Shipper Inc."]["claims"] == 2
    assert out["claims_by_status"]["draft"]["count"] == 2
    assert out["overdue"] == {"count": 0, "amount_at_risk": 0.0}
    assert out["at_risk"]["count"] == 2
    assert out["at_risk"]["amount_at_risk"] == 445.00


def test_analytics_average_days_and_rate_pure():
    from models.models import (Charge, ChargeType, Claim, ClaimStatus, Shipment)
    from services import analytics, claims_service
    # Temporarily swap sample stores for a paid-claim scenario.
    orig = (claims_service.SAMPLE_SHIPMENTS, claims_service.SAMPLE_CHARGES,
            claims_service.SAMPLE_CLAIMS)
    try:
        claims_service.SAMPLE_SHIPMENTS = [Shipment(
            id="s1", reference="R1", origin="A", destination="B", carrier="C1",
            pickup_date=date(2026, 1, 1), delivery_date=date(2026, 1, 2))]
        claims_service.SAMPLE_CHARGES = [Charge(
            id="c1", shipment_id="s1", type=ChargeType.DETENTION,
            description="wait", amount=100)]
        claims_service.SAMPLE_CLAIMS = [
            Claim(id="k1", shipment_id="s1", counterparty="P",
                  status=ClaimStatus.PAID, filing_deadline=date(2026, 2, 1),
                  total_claimed=100, total_recovered=80,
                  submitted_date=date(2026, 1, 10), paid_date=date(2026, 1, 30)),
            Claim(id="k2", shipment_id="s1", counterparty="P",
                  status=ClaimStatus.PAID, filing_deadline=date(2026, 2, 1),
                  total_claimed=100, total_recovered=100,
                  submitted_date=date(2026, 1, 10), paid_date=date(2026, 2, 9)),
        ]
        out = analytics.recovery_analytics("demo", as_of=date(2026, 3, 1))
        assert out["totals"]["recovery_rate"] == 0.9
        assert out["average_days_to_reimbursement"] == 25.0  # (20 + 30) / 2
        assert out["reimbursed_claims_counted"] == 2
        # Paid claims produce no reminders.
        assert analytics.list_reminders("demo", as_of=date(2026, 3, 1))["reminders"] == []
    finally:
        (claims_service.SAMPLE_SHIPMENTS, claims_service.SAMPLE_CHARGES,
         claims_service.SAMPLE_CLAIMS) = orig


@pytest.fixture()
def real_client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/analytics.db")
    monkeypatch.setenv("SUPABASE_JWT_SECRET", SECRET)
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("CLAIMKIT_BOOTSTRAP_ADMIN_EMAILS", "admin@example.com")
    from services import db
    db.reset_engine_for_tests()
    from main import app
    yield TestClient(app)
    db.reset_engine_for_tests()


def _token(sub, email, org, role=None):
    claims = {"sub": sub, "email": email, "aud": "authenticated",
              "iss": "https://example.supabase.co/auth/v1",
              "exp": int(time.time()) + 3600,
              "app_metadata": {k: v for k, v in
                               (("org_id", org), ("role", role)) if v}}
    return {"Authorization": f"Bearer {jwt.encode(claims, SECRET, algorithm='HS256')}"}


def test_real_mode_empty_org_and_isolation(real_client):
    admin = _token("u-admin", "admin@example.com", "org-a")
    other = _token("u-b", "b@example.com", "org-b", role="staff")
    # Auth still required; demo header grants nothing.
    assert real_client.get("/analytics/recovery").status_code == 401
    assert real_client.get("/deadlines/reminders",
                           headers={"X-ClaimKit-Role": "admin"}).status_code == 401
    empty = real_client.get("/analytics/recovery", headers=admin).json()
    assert empty["totals"]["claimed"] == 0
    assert empty["totals"]["recovery_rate"] is None
    assert empty["average_days_to_reimbursement"] is None
    assert real_client.get("/deadlines/reminders", headers=admin).json()["reminders"] == []

    shipment = real_client.post("/shipments", headers=admin, json={
        "reference": "REAL-1", "origin": "Tacoma, WA",
        "destination": "Portland, OR", "carrier": "Real Carrier",
        "pickup_date": "2026-12-01", "delivery_date": "2026-12-02"}).json()
    real_client.post("/charges", headers=admin, json={
        "shipment_id": shipment["id"], "type": "detention",
        "description": "wait", "amount": 200, "status": "included"})
    claim = real_client.post("/claims", headers=admin, json={
        "shipment_id": shipment["id"], "counterparty": "Real Shipper",
        "filing_deadline": "2026-12-20"}).json()

    mine = real_client.get("/analytics/recovery", headers=admin,
                           params={"as_of": "2026-12-16"}).json()
    assert mine["totals"]["identified"] == 200
    assert mine["at_risk"] == {"count": 1, "amount_at_risk": 200.0}
    # Other org sees none of it.
    theirs = real_client.get("/analytics/recovery", headers=other).json()
    assert theirs["totals"]["claims"] == 0
    assert real_client.get("/deadlines/reminders", headers=other).json()["reminders"] == []
    # Other org cannot acknowledge org-a's reminder.
    assert real_client.post(
        f"/deadlines/reminders/{claim['id']}/acknowledge", headers=other,
        json={"milestone": "3"}).status_code == 404
    # Owner can, and it persists.
    ok = real_client.post(f"/deadlines/reminders/{claim['id']}/acknowledge",
                          headers=admin, json={"milestone": "3"})
    assert ok.status_code == 200
    rems = real_client.get("/deadlines/reminders", headers=admin,
                           params={"as_of": "2026-12-17"}).json()["reminders"]
    assert rems[0]["active_milestone"] == "3"
    assert rems[0]["needs_attention"] is False
