"""Collection dashboard aggregation service."""

from pathlib import Path
from typing import Any, Dict, Optional

from sandbox_app.db import get_connection


def get_collection_summary(target_date: str, db_path: Optional[Path] = None) -> Dict[str, Any]:
    """Return daily collection summary for the given YYYY-MM-DD date."""
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            """
            SELECT
                COUNT(*) AS payment_count,
                COALESCE(SUM(amount), 0.0) AS total_collected
            FROM payments
            WHERE substr(collected_at, 1, 10) = ?
            """,
            (target_date,),
        ).fetchone()

        breakdown_rows = conn.execute(
            """
            SELECT status, is_test, COUNT(*) AS cnt, COALESCE(SUM(amount), 0.0) AS total
            FROM payments
            WHERE substr(collected_at, 1, 10) = ?
            GROUP BY status, is_test
            """,
            (target_date,),
        ).fetchall()

        return {
            "date": target_date,
            "payment_count": int(row["payment_count"]),
            "total_collected": float(row["total_collected"]),
            "breakdown": [dict(r) for r in breakdown_rows],
        }
    finally:
        conn.close()
