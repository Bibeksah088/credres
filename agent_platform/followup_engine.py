"""Ownership & Follow-up Engine: tracks approvals, blockers, validation, and reopening."""

import json
import sqlite3
import uuid
from typing import Any, Dict, List, Optional

from agent_platform.database import log_audit, log_trace, utc_now
from agent_platform.rbac import require_permission
from agent_platform.tools import tool_call_sandbox_api, tool_run_sandbox_tests


def scan_and_nudge_followups(
    conn: sqlite3.Connection,
    actor_id: str,
    actor_role: str,
    conversation_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Scan open conversations, tickets, PRs, PRDs, and conflicts to generate proactive follow-ups."""
    require_permission(actor_role, "trigger_followup")
    actions: List[Dict[str, Any]] = []

    conv_filter = "WHERE id = ?" if conversation_id else ""
    params = (conversation_id,) if conversation_id else ()
    convs = conn.execute(f"SELECT * FROM conversations {conv_filter}", params).fetchall()

    for conv in convs:
        cid = conv["id"]
        now = utc_now()

        # 1. Pending PRD approvals
        prds = conn.execute(
            "SELECT id, title, version, status FROM prds WHERE conversation_id = ? AND status IN ('in_review', 'conflict_blocked')",
            (cid,),
        ).fetchall()
        for prd in prds:
            if prd["status"] == "conflict_blocked":
                msg = f"[Follow-up] PRD `{prd['id']}` is blocked by an open stakeholder conflict. Waiting on Product Manager/Admin resolution."
                target_role = "product_manager"
            else:
                msg = f"[Follow-up] PRD `{prd['id']}` v{prd['version']} ('{prd['title']}') is awaiting Product Manager approval before engineering starts."
                target_role = "product_manager"
            actions.append({"conversation_id": cid, "type": "pending_approval", "target_role": target_role, "message": msg})

        # 2. Pending PR reviews
        prs = conn.execute(
            "SELECT id, title, branch_name, status FROM pull_requests WHERE conversation_id = ? AND status = 'pending_review'",
            (cid,),
        ).fetchall()
        for pr in prs:
            msg = f"[Follow-up] Autonomous PR `{pr['id']}` on `{pr['branch_name']}` passed tests and awaits Engineer review/merge."
            actions.append({"conversation_id": cid, "type": "pr_review_nudge", "target_role": "engineer", "message": msg})

        # 3. Blocked / missing-info tickets
        tickets = conn.execute(
            "SELECT * FROM tickets WHERE conversation_id = ? AND status IN ('open', 'blocked', 'awaiting_approval')",
            (cid,),
        ).fetchall()
        for tkt in tickets:
            blockers = json.loads(tkt["blockers_json"] or "[]")
            if blockers:
                notes = json.loads(tkt["follow_up_notes_json"] or "[]")
                note = f"{now}: Follow-up sent to {tkt['assignee_role']} regarding blockers: {', '.join(blockers)}"
                notes.append(note)
                conn.execute(
                    "UPDATE tickets SET follow_up_notes_json = ?, updated_at = ? WHERE id = ?",
                    (json.dumps(notes), now, tkt["id"]),
                )
                actions.append({"conversation_id": cid, "type": "blocker_followup", "ticket_id": tkt["id"], "target_role": tkt["assignee_role"], "message": note})

        # 4. Missing slots in gathering/awaiting_human conversations
        missing = json.loads(conv["missing_slots_json"] or "[]")
        if missing and conv["status"] in ("gathering", "awaiting_human"):
            msg = f"[Follow-up] Waiting on requester response for missing context: {', '.join(missing)}."
            actions.append({"conversation_id": cid, "type": "missing_info_request", "target_role": "ops_user", "message": msg})

    for act in actions:
        cid = act["conversation_id"]
        conn.execute(
            """
            INSERT INTO messages (conversation_id, sender_role, sender_name, content, metadata_json, created_at)
            VALUES (?, 'assistant', 'Ownership & Follow-up Monitor', ?, ?, ?)
            """,
            (cid, act["message"], json.dumps({"followup_type": act["type"], "target_role": act["target_role"]}), utc_now()),
        )
        log_trace(conn, cid, f"FUP-{uuid.uuid4().hex[:6]}", 1, "follow_up", actor_role, act)

    log_audit(conn, actor_id, actor_role, "scan_and_nudge_followups", "followup", "executed", conversation_id, detail={"count": len(actions)})
    conn.commit()
    return actions


def validate_resolution_and_close_or_reopen(
    conn: sqlite3.Connection,
    conversation_id: str,
    actor_id: str,
    actor_role: str,
    validation_mode: str = "sandbox_check",
    simulated_outcome_ok: Optional[bool] = None,
) -> Dict[str, Any]:
    """Verify whether the delivered solution actually fixed the issue; reopen if validation fails."""
    require_permission(actor_role, "reopen_issue")
    conv = conn.execute("SELECT * FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
    if not conv:
        raise ValueError(f"Conversation {conversation_id} not found")

    now = utc_now()
    passed = True
    evidence = ""

    if simulated_outcome_ok is not None:
        passed = simulated_outcome_ok
        evidence = "Manual post-release verification check."
    elif validation_mode == "dashboard":
        api_res = tool_call_sandbox_api(conn, actor_id, actor_role, conversation_id, "dashboard_summary", {"date": "2026-12-14"})
        total = api_res.get("data", {}).get("total_collected")
        passed = (total == 310000.0)
        evidence = f"Live dashboard total_collected={total} (expected settled=310000.0)."
    else:
        test_res = tool_run_sandbox_tests(conn, actor_id, actor_role, conversation_id, "sandbox_app/tests/test_dialer.py")
        passed = test_res["passed"]
        evidence = test_res["output"][:300]

    if passed:
        conn.execute("UPDATE conversations SET status = 'resolved', updated_at = ? WHERE id = ?", (now, conversation_id))
        conn.execute("UPDATE tickets SET status = 'validated', updated_at = ? WHERE conversation_id = ?", (now, conversation_id))
        msg = f"[Validation Passed] Verified resolution ({evidence}). Issue marked `resolved` and requester notified."
        new_status = "resolved"
    else:
        conn.execute("UPDATE conversations SET status = 'reopened', updated_at = ? WHERE id = ?", (now, conversation_id))
        conn.execute("UPDATE tickets SET status = 'reopened', updated_at = ? WHERE conversation_id = ?", (now, conversation_id))
        msg = f"[Validation Failed -> Reopened] Post-delivery validation failed ({evidence}). Issue reopened and assigned back for investigation."
        new_status = "reopened"

    conn.execute(
        """
        INSERT INTO messages (conversation_id, sender_role, sender_name, content, metadata_json, created_at)
        VALUES (?, 'assistant', 'Ownership & Follow-up Monitor', ?, ?, ?)
        """,
        (conversation_id, msg, json.dumps({"validation_passed": passed, "new_status": new_status}), now),
    )
    log_audit(conn, actor_id, actor_role, "validate_resolution", "conversation", "executed", conversation_id, detail={"passed": passed, "new_status": new_status})
    conn.commit()
    return {"conversation_id": conversation_id, "validation_passed": passed, "status": new_status, "evidence": evidence}
