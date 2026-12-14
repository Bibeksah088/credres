"""WhatsApp payment reminder dispatch service."""

import hashlib
import os
from typing import Any, Dict

from sandbox_app.config import WHATSAPP_ACTIVE_TEMPLATE, WHATSAPP_RATE_LIMIT_PER_MIN


DEPRECATED_TEMPLATES = {"WA_TMPL_REMINDER_V1"}


def normalize_phone(raw_phone: str) -> str:
    """Normalize phone number before calling WhatsApp Cloud API."""
    digits = "".join(ch for ch in raw_phone if ch.isdigit())
    return digits[-10:]


def compute_idempotency_key(borrower_id: str, template_id: str, amount: float) -> str:
    """Deterministic idempotency digest for rate-limit and audit tracking."""
    payload = f"{borrower_id}:{template_id}:{amount:.2f}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def send_whatsapp_reminder(
    borrower_id: str,
    raw_phone: str,
    amount: float,
    template_id: str = WHATSAPP_ACTIVE_TEMPLATE,
) -> Dict[str, Any]:
    """Dispatch a WhatsApp reminder payload to the Meta Cloud API gateway."""
    normalized = normalize_phone(raw_phone)
    if len(normalized) < 10:
        raise ValueError(f"Invalid phone number: {raw_phone}")

    if template_id in DEPRECATED_TEMPLATES:
        raise RuntimeError(
            f"Meta API error 132001: Template {template_id} is paused/deprecated."
        )

    webhook_secret = os.getenv("WHATSAPP_WEBHOOK_SECRET", "")
    if not webhook_secret:
        raise RuntimeError(
            "Meta API error 190: Missing WHATSAPP_WEBHOOK_SECRET for approved template dispatch."
        )

    return {
        "status": "QUEUED",
        "recipient": normalized,
        "template_id": template_id,
        "idempotency_key": compute_idempotency_key(borrower_id, template_id, amount),
        "rate_limit_rpm": WHATSAPP_RATE_LIMIT_PER_MIN,
    }
