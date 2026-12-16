"""Email sending: approval gate, fail-closed config, mocked providers.

No real email is ever sent: Resend/SMTP are monkeypatched.
"""
import os
import time

import jwt
import pytest
from fastapi.testclient import TestClient

SECRET = "test-secret-for-email-tests-only-0123456789"
EMAIL_VARS = ("RESEND_API_KEY", "CLAIMKIT_EMAIL_FROM", "SMTP_HOST",
              "SMTP_PORT", "SMTP_USERNAME", "SMTP_PASSWORD", "SMTP_USE_TLS")


@pytest.fixture()
def real_client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/email.db")
    monkeypatch.setenv("SUPABASE_JWT_SECRET", SECRET)
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("CLAIMKIT_BOOTSTRAP_ADMIN_EMAILS", "admin@example.com")
    for var in EMAIL_VARS + ("R2_ENDPOINT", "R2_ACCESS_KEY_ID",
                             "R2_SECRET_ACCESS_KEY", "R2_BUCKET"):
        monkeypatch.delenv(var, raising=False)
    from services import db
    db.reset_engine_for_tests()
    from main import app
    yield TestClient(app)
    db.reset_engine_for_tests()


def token(sub, email, org=None, role=None):
    claims = {"sub": sub, "email": email, "aud": "authenticated",
              "iss": "https://example.supabase.co/auth/v1",
              "exp": int(time.time()) + 3600,
              "app_metadata": {k: v for k, v in
                               (("org_id", org), ("role", role)) if v}}
    return {"Authorization": f"Bearer {jwt.encode(claims, SECRET, algorithm='HS256')}"}


ADMIN = lambda: token("user-admin", "admin@example.com", org="org-a")  # noqa: E731
STAFF_B = lambda: token("user-b", "b@example.com", org="org-b", role="staff")  # noqa: E731
VIEWER_A = lambda: token("user-v", "v@example.com", org="org-a", role="viewer")  # noqa: E731


def approved_draft(client, headers, recipient="billing@realcarrier.com"):
    s = client.post("/shipments", headers=headers, json={
        "reference": f"EM-{recipient}", "origin": "Tacoma, WA",
        "destination": "Portland, OR", "carrier": "Real Carrier",
        "pickup_date": "2026-12-01", "delivery_date": "2026-12-02"})
    assert s.status_code == 201, s.text
    c = client.post("/claims", headers=headers, json={
        "shipment_id": s.json()["id"], "counterparty": "Real Shipper",
        "filing_deadline": "2026-12-20"})
    assert c.status_code == 201, c.text
    from automation import followups
    draft = followups.draft_followup(
        c.json()["id"], recipient, "Follow-up", "Body", owner_id="org-a")
    r = client.post(f"/followups/{draft.id}/approve", headers=headers,
                    json={"approved_by": "admin@example.com"})
    assert r.status_code == 200, r.text
    return draft.id


def test_unconfigured_real_mode_fails_closed_503(real_client):
    draft_id = approved_draft(real_client, ADMIN())
    r = real_client.post(f"/followups/{draft_id}/send", headers=ADMIN())
    assert r.status_code == 503
    drafts = real_client.get("/followups", headers=ADMIN()).json()
    assert drafts[0]["status"] == "approved"  # never silently sent


def test_gate_viewer_and_other_org(real_client, monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "test-key")
    monkeypatch.setenv("CLAIMKIT_EMAIL_FROM", "claims@claimkit.app")
    draft_id = approved_draft(real_client, ADMIN())
    assert real_client.post(f"/followups/{draft_id}/send",
                            headers=VIEWER_A()).status_code == 403
    assert real_client.post(f"/followups/{draft_id}/send",
                            headers=STAFF_B()).status_code == 404


def test_resend_success_idempotent_and_records_id(real_client, monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "test-key")
    monkeypatch.setenv("CLAIMKIT_EMAIL_FROM", "claims@claimkit.app")
    calls = []
    from services import email as email_service
    monkeypatch.setattr(email_service, "_send_resend",
                        lambda to, s, b: calls.append(to) or "resend-123")
    draft_id = approved_draft(real_client, ADMIN())
    r = real_client.post(f"/followups/{draft_id}/send", headers=ADMIN())
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "sent"
    assert r.json()["send_provider"] == "resend"
    assert r.json()["provider_message_id"] == "resend-123"
    again = real_client.post(f"/followups/{draft_id}/send", headers=ADMIN())
    assert again.status_code == 200 and len(calls) == 1  # no re-send


def test_provider_failure_marks_failed_and_retry_works(real_client, monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.invalid")
    monkeypatch.setenv("CLAIMKIT_EMAIL_FROM", "claims@claimkit.app")
    from services import email as email_service
    attempts = {"n": 0}
    def flaky(to, s, b):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise email_service.EmailSendError("SMTP send failed.")
        return "<msg-1@claimkit>"
    monkeypatch.setattr(email_service, "_send_smtp", flaky)
    draft_id = approved_draft(real_client, ADMIN())
    r = real_client.post(f"/followups/{draft_id}/send", headers=ADMIN())
    assert r.status_code == 502
    assert real_client.get("/followups", headers=ADMIN()).json()[0]["status"] == "failed"
    r = real_client.post(f"/followups/{draft_id}/send", headers=ADMIN())
    assert r.status_code == 200 and r.json()["send_provider"] == "smtp"
    assert r.json()["send_error"] is None


def test_invalid_and_placeholder_recipients_refused(real_client, monkeypatch):
    monkeypatch.setenv("RESEND_API_KEY", "test-key")
    monkeypatch.setenv("CLAIMKIT_EMAIL_FROM", "claims@claimkit.app")
    draft_id = approved_draft(real_client, ADMIN(), recipient="not-an-email")
    assert real_client.post(f"/followups/{draft_id}/send",
                            headers=ADMIN()).status_code == 422
    draft_id = approved_draft(real_client, ADMIN(),
                              recipient="billing@shipper.example.com")
    assert real_client.post(f"/followups/{draft_id}/send",
                            headers=ADMIN()).status_code == 422


def test_demo_mode_never_sends(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("RESEND_API_KEY", "test-key")
    monkeypatch.setenv("CLAIMKIT_EMAIL_FROM", "claims@claimkit.app")
    from automation import followups
    from services import email as email_service
    monkeypatch.setattr(email_service, "send_email",
                        lambda *a: (_ for _ in ()).throw(AssertionError("sent!")))
    followups.clear()
    draft = followups.draft_followup("claim-x", "billing@realcarrier.com",
                                     "S", "B")
    with pytest.raises(followups.ApprovalRequiredError):
        followups.send_followup(draft.id)
    followups.approve_followup(draft.id, "mandy")
    sent = followups.send_followup(draft.id)
    assert sent.status == "sent" and sent.send_provider == "demo-simulated"
    followups.clear()
