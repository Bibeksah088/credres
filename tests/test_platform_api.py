"""Integration tests for FastAPI endpoints, RBAC enforcement, and tool safety guards."""

from pathlib import Path
import pytest
from fastapi.testclient import TestClient

import agent_platform.config as cfg
import agent_platform.main as main_mod
from agent_platform.database import get_db, init_platform_db
from agent_platform.seed import seed_platform_data
from agent_platform.tools import ToolExecutionError, tool_query_sandbox_db, tool_read_sandbox_code
from sandbox_app.db import init_sandbox_db


@pytest.fixture()
def client(tmp_path: Path, monkeypatch):
    p_db = init_platform_db(tmp_path / "api_platform.db", reset=True)
    s_db = init_sandbox_db(tmp_path / "api_sandbox.db", reset=True)
    monkeypatch.setattr(cfg, "PLATFORM_DB_PATH", p_db)
    monkeypatch.setattr(cfg, "SANDBOX_DB_PATH", s_db)
    monkeypatch.setattr(main_mod, "PLATFORM_DB_PATH", p_db)
    monkeypatch.setattr(main_mod, "SANDBOX_DB_PATH", s_db)

    conn = get_db(p_db)
    seed_platform_data(conn)
    conn.close()

    with TestClient(main_mod.app) as c:
        yield c


def test_rbac_blocks_ops_user_from_merging_pr_and_allows_engineer(client: TestClient):
    res = client.post(
        "/api/conversations",
        headers={"X-User-Id": "USR-OPS", "X-User-Role": "ops_user"},
        json={"title": "Dashboard Bug", "initial_message": "The collection dashboard is showing incorrect numbers."},
    )
    assert res.status_code == 200
    cid = res.json()["conversation"]["id"]

    detail = client.get(f"/api/conversations/{cid}").json()
    pr_id = detail["pull_requests"][0]["id"]

    # ops_user MUST be denied 403
    deny = client.post(
        f"/api/prs/{pr_id}/review",
        headers={"X-User-Id": "USR-OPS", "X-User-Role": "ops_user"},
        json={"decision": "approve_merge"},
    )
    assert deny.status_code == 403

    # engineer MUST be allowed 200
    ok = client.post(
        f"/api/prs/{pr_id}/review",
        headers={"X-User-Id": "USR-ENG", "X-User-Role": "engineer"},
        json={"decision": "approve_merge", "comment": "LGTM"},
    )
    assert ok.status_code == 200
    assert ok.json()["status"] == "approved_merged"


def test_rbac_blocks_ops_user_from_approving_prd_and_resolving_conflicts(client: TestClient):
    res = client.post(
        "/api/conversations",
        headers={"X-User-Id": "USR-OPS", "X-User-Role": "ops_user"},
        json={"title": "Report Export", "initial_message": "We need an option to download daily collection reports in CSV with masked phone numbers."},
    )
    cid = res.json()["conversation"]["id"]

    # Contradictory stakeholder
    client.post(
        f"/api/conversations/{cid}/messages",
        headers={"X-User-Id": "USR-OPS", "X-User-Role": "ops_user"},
        json={"content": "Actually, Finance Lead requires unmasked raw phone numbers in CSV.", "sender_role": "stakeholder", "sender_name": "Finance Lead"},
    )
    detail = client.get(f"/api/conversations/{cid}").json()
    prd_id = detail["prds"][0]["id"]
    conf_id = detail["conflicts"][0]["id"]

    # PM cannot approve conflict-blocked PRD
    blocked = client.post(
        f"/api/prds/{prd_id}/approve",
        headers={"X-User-Id": "USR-PM", "X-User-Role": "product_manager"},
    )
    assert blocked.status_code == 409

    # ops_user cannot resolve conflict
    deny_conf = client.post(
        f"/api/conflicts/{conf_id}/resolve",
        headers={"X-User-Id": "USR-OPS", "X-User-Role": "ops_user"},
        json={"resolution": "compromise", "resolution_note": "RBAC gated"},
    )
    assert deny_conf.status_code == 403

    # PM resolves conflict -> then approves PRD
    res_conf = client.post(
        f"/api/conflicts/{conf_id}/resolve",
        headers={"X-User-Id": "USR-PM", "X-User-Role": "product_manager"},
        json={"resolution": "compromise", "resolution_note": "Masked default for Ops; RBAC-gated unmasked feed for Finance"},
    )
    assert res_conf.status_code == 200

    approve = client.post(
        f"/api/prds/{prd_id}/approve",
        headers={"X-User-Id": "USR-PM", "X-User-Role": "product_manager"},
    )
    assert approve.status_code == 200
    assert approve.json()["status"] == "approved"


def test_tool_security_blocks_sql_write_and_path_traversal(tmp_path: Path):
    p_db = init_platform_db(tmp_path / "sec_platform.db", reset=True)
    s_db = init_sandbox_db(tmp_path / "sec_sandbox.db", reset=True)
    conn = get_db(p_db)
    try:
        with pytest.raises(ToolExecutionError):
            tool_query_sandbox_db(conn, "USR-OPS", "ops_user", "CONV-X", "DELETE FROM payments", sandbox_db_path=s_db)
        with pytest.raises(ToolExecutionError):
            tool_read_sandbox_code(conn, "USR-OPS", "ops_user", "CONV-X", "../../.env")
    finally:
        conn.close()
