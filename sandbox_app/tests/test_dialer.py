"""Compliance tests for the sandbox dialer service."""

from pathlib import Path
import pytest

from sandbox_app.db import init_sandbox_db
from sandbox_app.services.dialer import ComplianceWindowError, initiate_call


def test_dialer_allows_calls_within_compliant_window(tmp_path: Path):
    db_path = init_sandbox_db(tmp_path / "test_sandbox.db", reset=True)
    res = initiate_call(agent_id="AG-101", borrower_id="BR-101", local_hour=14, db_path=db_path)
    assert res["status"] == "CONNECTED"
    assert res["policy_checked"] == "RBI-TRAI-2024-CALL-HOURS"


def test_dialer_blocks_calls_after_7pm_per_rbi_trai_compliance(tmp_path: Path):
    db_path = init_sandbox_db(tmp_path / "test_sandbox.db", reset=True)
    with pytest.raises(ComplianceWindowError):
        initiate_call(agent_id="AG-104", borrower_id="BR-104", local_hour=19, db_path=db_path)
