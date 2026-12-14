"""Collection report export service."""

import csv
import io
from pathlib import Path
from typing import Any, Dict, List, Optional

from sandbox_app.config import REPORT_DEFAULT_MASK_PII, REPORT_SUPPORTED_FORMATS
from sandbox_app.db import get_connection


def _mask_phone(phone: str) -> str:
    if len(phone) <= 4:
        return "****"
    return f"{'*' * (len(phone) - 4)}{phone[-4:]}"


def export_daily_report(
    target_date: str,
    fmt: str = "json",
    mask_pii: bool = REPORT_DEFAULT_MASK_PII,
    db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Export daily payment records in JSON or CSV with optional PII masking."""
    if fmt not in REPORT_SUPPORTED_FORMATS:
        raise ValueError(f"Unsupported report format '{fmt}'. Supported: {REPORT_SUPPORTED_FORMATS}")

    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            """
            SELECT p.id AS payment_id, b.name AS borrower_name, b.phone AS phone,
                   p.amount, p.status, p.collected_at, p.agent_id
            FROM payments p
            JOIN borrowers b ON b.id = p.borrower_id
            WHERE substr(p.collected_at, 1, 10) = ? AND p.is_test = 0
            ORDER BY p.collected_at ASC
            """,
            (target_date,),
        ).fetchall()

        records: List[Dict[str, Any]] = []
        for r in rows:
            item = dict(r)
            if mask_pii:
                item["phone"] = _mask_phone(item["phone"])
            records.append(item)

        if fmt == "csv":
            buf = io.StringIO()
            fieldnames = ["payment_id", "borrower_name", "phone", "amount", "status", "collected_at", "agent_id"]
            writer = csv.DictWriter(buf, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(records)
            return {"format": "csv", "mask_pii": mask_pii, "content": buf.getvalue(), "row_count": len(records)}

        return {"format": "json", "mask_pii": mask_pii, "records": records, "row_count": len(records)}
    finally:
        conn.close()
