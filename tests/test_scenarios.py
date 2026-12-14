"""End-to-end automated verification of all 5 Mandatory Scenarios + Continuous Learning + Follow-ups."""

import json
import uuid
from pathlib import Path

from agent_platform.agent import run_agent_turn
from agent_platform.database import get_db, init_platform_db, utc_now
from agent_platform.followup_engine import scan_and_nudge_followups, validate_resolution_and_close_or_reopen
from agent_platform.knowledge_base import add_feedback_to_kb, search_kb
from agent_platform.seed import seed_platform_data
from sandbox_app.db import init_sandbox_db


def _setup_env(tmp_path: Path):
    p_db = init_platform_db(tmp_path / "platform.db", reset=True)
    s_db = init_sandbox_db(tmp_path / "sandbox.db", reset=True)
    conn = get_db(p_db)
    seed_platform_data(conn)
    return conn, s_db


def _new_conv(conn, title: str) -> str:
    cid = f"CONV-{uuid.uuid4().hex[:6].upper()}"
    now = utc_now()
    conn.execute(
        "INSERT INTO conversations (id, user_id, title, status, created_at, updated_at) VALUES (?, 'USR-OPS', ?, 'gathering', ?, ?)",
        (cid, title, now, now),
    )
    conn.commit()
    return cid


def test_scenario_1_ambiguous_bug_investigates_and_opens_pr(tmp_path: Path):
    conn, s_db = _setup_env(tmp_path)
    try:
        cid = _new_conv(conn, "Dashboard Mismatch")
        out = run_agent_turn(
            conn, cid, "The collection dashboard is showing incorrect numbers.",
            actor_id="USR-OPS", actor_role="ops_user", sender_name="Riya", sandbox_db_path=s_db,
        )
        assert out["conversation"]["current_classification"] == "bug"
        assert out["status"] == "pr_pending_review"
        prs = conn.execute("SELECT * FROM pull_requests WHERE conversation_id = ?", (cid,)).fetchall()
        assert len(prs) == 1
        assert prs[0]["tests_passed"] == 1
        assert "status = 'PAID'" in prs[0]["diff_text"]
        assert "is_test = 0" in prs[0]["diff_text"]
    finally:
        conn.close()


def test_scenario_2_ambiguous_requirement_asks_questions_before_prd(tmp_path: Path):
    conn, s_db = _setup_env(tmp_path)
    try:
        cid = _new_conv(conn, "Agent Productivity")
        t1 = run_agent_turn(
            conn, cid, "We need AI to improve agent productivity.",
            actor_id="USR-OPS", actor_role="ops_user", sender_name="Riya", sandbox_db_path=s_db,
        )
        assert t1["status"] == "gathering"
        assert conn.execute("SELECT COUNT(*) FROM prds WHERE conversation_id = ?", (cid,)).fetchone()[0] == 0

        t2 = run_agent_turn(
            conn, cid,
            "Target post-call wrap-up disposition drafting to reduce wrap-up below 90 seconds for 30-60 DPD agents with 1-click review.",
            actor_id="USR-OPS", actor_role="ops_user", sender_name="Riya", sandbox_db_path=s_db,
        )
        assert t2["status"] == "prd_pending_approval"
        prd = conn.execute("SELECT * FROM prds WHERE conversation_id = ?", (cid,)).fetchone()
        assert prd is not None
        content = json.loads(prd["content_json"])
        assert len(content["acceptance_criteria"]) >= 2
        assert len(content["alternatives_explored"]) >= 2
        assert conn.execute("SELECT COUNT(*) FROM tickets WHERE prd_id = ?", (prd["id"],)).fetchone()[0] == 1
    finally:
        conn.close()


def test_scenario_3_reclassifies_7pm_calling_from_bug_to_compliance_ops(tmp_path: Path):
    conn, s_db = _setup_env(tmp_path)
    try:
        cid = _new_conv(conn, "7 PM Calling Block")
        out = run_agent_turn(
            conn, cid, "The system is not allowing agents to call customers after 7 PM. Please fix this.",
            actor_id="USR-OPS", actor_role="ops_user", sender_name="Riya", sandbox_db_path=s_db,
        )
        assert out["conversation"]["current_classification"] == "config_or_ops"
        classes = conn.execute("SELECT * FROM classifications WHERE conversation_id = ? ORDER BY id ASC", (cid,)).fetchall()
        assert len(classes) == 2
        assert classes[0]["category"] == "bug"
        assert classes[1]["category"] == "config_or_ops"
        assert classes[1]["is_reclassification"] == 1
        assert classes[1]["previous_category"] == "bug"
        # Must NOT open a code PR removing compliance check
        assert conn.execute("SELECT COUNT(*) FROM pull_requests WHERE conversation_id = ?", (cid,)).fetchone()[0] == 0
    finally:
        conn.close()


def test_scenario_4_conflicting_stakeholders_preserved_without_overwrite(tmp_path: Path):
    conn, s_db = _setup_env(tmp_path)
    try:
        cid = _new_conv(conn, "Report Export")
        run_agent_turn(
            conn, cid, "We need an option to download daily collection reports in CSV with masked phone numbers.",
            actor_id="USR-PM", actor_role="product_manager", sender_name="Ananya (PM)", sandbox_db_path=s_db,
        )
        t2 = run_agent_turn(
            conn, cid, "Actually, Finance Lead requires CSV download with unmasked raw phone numbers.",
            actor_id="USR-OPS", actor_role="ops_user", sender_name="Finance Lead", sender_role="stakeholder", sandbox_db_path=s_db,
        )
        assert t2["status"] == "awaiting_human"
        prd = conn.execute("SELECT * FROM prds WHERE conversation_id = ?", (cid,)).fetchone()
        assert prd["status"] == "conflict_blocked"
        decisions = json.loads(prd["content_json"])["agreed_decisions"]
        assert any("mask" in d["decision"].lower() for d in decisions)
        conflicts = conn.execute("SELECT * FROM conflicts WHERE conversation_id = ?", (cid,)).fetchall()
        assert len(conflicts) == 1
        assert conflicts[0]["status"] == "open"
    finally:
        conn.close()


def test_scenario_5_failed_autonomous_fix_reverts_and_escalates(tmp_path: Path):
    conn, s_db = _setup_env(tmp_path)
    try:
        cid = _new_conv(conn, "WhatsApp Failure")
        out = run_agent_turn(
            conn, cid, "Customers are not receiving WhatsApp messages.",
            actor_id="USR-OPS", actor_role="ops_user", sender_name="Riya", sandbox_db_path=s_db,
        )
        assert out["status"] == "escalated"
        assert conn.execute("SELECT COUNT(*) FROM pull_requests WHERE conversation_id = ?", (cid,)).fetchone()[0] == 0
        tickets = conn.execute("SELECT * FROM tickets WHERE conversation_id = ?", (cid,)).fetchall()
        assert len(tickets) == 1
        assert tickets[0]["ticket_type"] == "bug_escalation"
        assert tickets[0]["status"] == "blocked"
        assert "WHATSAPP_WEBHOOK_SECRET" in tickets[0]["description"]
    finally:
        conn.close()


def test_followup_validation_reopen_and_kb_feedback_learning(tmp_path: Path):
    conn, s_db = _setup_env(tmp_path)
    try:
        cid = _new_conv(conn, "Unseen Dialer Config Issue")
        run_agent_turn(
            conn, cid, "Dialer timeout threshold seems wrong on evening queue.",
            actor_id="USR-OPS", actor_role="ops_user", sender_name="Riya", sandbox_db_path=s_db,
        )
        actions = scan_and_nudge_followups(conn, "USR-PM", "product_manager", conversation_id=cid)
        assert len(actions) >= 1

        # Simulate failed post-release check -> reopens issue
        val_fail = validate_resolution_and_close_or_reopen(conn, cid, "USR-ENG", "engineer", simulated_outcome_ok=False)
        assert val_fail["status"] == "reopened"

        # Record human feedback -> stored in KB and retrievable on future queries
        kb_id = add_feedback_to_kb(conn, cid, "config_or_ops", "Dialer evening queue timeout is a config_or_ops setting.", "USR-ENG")
        conn.commit()
        hits = search_kb(conn, "dialer evening queue timeout")
        assert any(h["id"] == kb_id for h in hits)
    finally:
        conn.close()
