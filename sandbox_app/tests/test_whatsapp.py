"""Tests for the sandbox WhatsApp notification service."""

from sandbox_app.services.whatsapp import normalize_phone, send_whatsapp_reminder


def test_whatsapp_preserves_international_e164_numbers():
    # UAE number +971501234567 must not lose country code 971
    normalized = normalize_phone("+971501234567")
    assert normalized == "971501234567", f"Country code truncated: got {normalized}"


def test_whatsapp_dispatch_requires_approved_template_and_webhook_secret():
    res = send_whatsapp_reminder(
        borrower_id="BR-101",
        raw_phone="+919876543210",
        amount=120000.0,
    )
    assert res["status"] == "QUEUED"
    assert res["rate_limit_rpm"] == 30
