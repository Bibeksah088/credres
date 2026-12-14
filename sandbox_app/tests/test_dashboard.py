"""Tests for the sandbox collection dashboard service."""

from pathlib import Path

from sandbox_app.db import init_sandbox_db
from sandbox_app.services.dashboard import get_collection_summary


def test_dashboard_excludes_reversed_failed_and_test_payments(tmp_path: Path):
    db_path = init_sandbox_db(tmp_path / "test_sandbox.db", reset=True)
    summary = get_collection_summary("2026-12-14", db_path=db_path)

    # Valid PAID non-test payments on 2026-12-14: PAY-9001 (120k) + PAY-9002 (95k) + PAY-9003 (95k) = 310,000
    assert summary["payment_count"] == 3, f"Expected 3 settled payments, got {summary['payment_count']}"
    assert summary["total_collected"] == 310000.0, (
        f"Expected 310000.0 settled collections, got {summary['total_collected']}"
    )
