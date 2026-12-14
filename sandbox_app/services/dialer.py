"""Outbound dialer service with regulatory calling-window enforcement."""

from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional
from zoneinfo import ZoneInfo

from sandbox_app.config import (
    CALLING_WINDOW_END_HOUR,
    CALLING_WINDOW_START_HOUR,
    COMPLIANCE_POLICY_ID,
)
from sandbox_app.db import get_connection


class ComplianceWindowError(PermissionError):
    """Raised when an outbound call violates regulatory calling hours."""


def initiate_call(
    agent_id: str,
    borrower_id: str,
    local_hour: Optional[int] = None,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Initiate an outbound collection call if within compliant calling hours."""
    hour = local_hour if local_hour is not None else datetime.now(ZoneInfo("Asia/Kolkata")).hour

    if not (CALLING_WINDOW_START_HOUR <= hour < CALLING_WINDOW_END_HOUR):
        raise ComplianceWindowError(
            f"Outbound calls blocked at {hour:02d}:00 IST. "
            f"Allowed window is {CALLING_WINDOW_START_HOUR:02d}:00-{CALLING_WINDOW_END_HOUR:02d}:00 "
            f"per {COMPLIANCE_POLICY_ID}."
        )

    conn = get_connection(db_path)
    try:
        borrower = conn.execute(
            "SELECT id, name, phone FROM borrowers WHERE id = ?", (borrower_id,)
        ).fetchone()
        if not borrower:
            raise ValueError(f"Borrower {borrower_id} not found")
        return {
            "status": "CONNECTED",
            "agent_id": agent_id,
            "borrower_id": borrower["id"],
            "borrower_name": borrower["name"],
            "policy_checked": COMPLIANCE_POLICY_ID,
        }
    finally:
        conn.close()
