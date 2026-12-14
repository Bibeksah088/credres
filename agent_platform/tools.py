"""Authorised tool registry for investigating, testing, patching, PRD management, and escalation."""

import difflib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from agent_platform.config import ALLOW_AUTONOMOUS_PR, SANDBOX_DB_PATH, SANDBOX_ROOT, WORKTREES_DIR
from agent_platform.database import log_audit, utc_now
from agent_platform.knowledge_base import find_duplicate_issues, search_kb
from agent_platform.rbac import RBACDeniedError, require_permission
from sandbox_app.db import get_connection as get_sandbox_conn, init_sandbox_db
from sandbox_app.services.dashboard import get_collection_summary
from sandbox_app.services.dialer import ComplianceWindowError, initiate_call
from sandbox_app.services.reports import export_daily_report
from sandbox_app.services.whatsapp import send_whatsapp_reminder


class ToolExecutionError(RuntimeError):
    """Raised when a tool invocation fails validation or execution."""


def _audit(
    conn: sqlite3.Connection,
    actor_id: str,
    actor_role: str,
    action: str,
    resource_type: str,
    status: str,
    conversation_id: Optional[str] = None,
    resource_id: Optional[str] = None,
    detail: Optional[Dict[str, Any]] = None,
) -> None:
    log_audit(
        conn=conn,
        actor_id=actor_id,
        actor_role=actor_role,
        action=action,
        resource_type=resource_type,
        status=status,
        conversation_id=conversation_id,
        resource_id=resource_id,
        detail=detail,
    )


def tool_search_knowledge_base(
    conn: sqlite3.Connection,
    actor_id: str,
    actor_role: str,
    conversation_id: str,
    query: str,
    kinds: Optional[List[str]] = None,
) -> Dict[str, Any]:
    require_permission(actor_role, "tool:read_only")
    results = search_kb(conn, query=query, kinds=kinds, include_inactive=True)
    _audit(conn, actor_id, actor_role, "search_knowledge_base", "kb", "allowed", conversation_id, detail={"query": query, "hits": len(results)})
    return {"query": query, "results": results}


def tool_check_duplicate_issues(
    conn: sqlite3.Connection,
    actor_id: str,
    actor_role: str,
    conversation_id: str,
    query: str,
) -> Dict[str, Any]:
    require_permission(actor_role, "tool:read_only")
    matches = find_duplicate_issues(conn, query=query, exclude_conversation_id=conversation_id)
    _audit(conn, actor_id, actor_role, "check_duplicate_issues", "conversation", "allowed", conversation_id, detail={"matches": len(matches)})
    return {"matches": matches}


def tool_inspect_sandbox_logs(
    conn: sqlite3.Connection,
    actor_id: str,
    actor_role: str,
    conversation_id: str,
    service: Optional[str] = None,
    level: Optional[str] = None,
    limit: int = 20,
) -> Dict[str, Any]:
    require_permission(actor_role, "tool:read_only")
    log_path = SANDBOX_ROOT / "logs" / "app.log"
    if not log_path.exists():
        return {"entries": []}
    entries: List[Dict[str, Any]] = []
    for line in log_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if service and obj.get("service") != service:
            continue
        if level and obj.get("level") != level:
            continue
        entries.append(obj)
    entries = entries[-limit:]
    _audit(conn, actor_id, actor_role, "inspect_sandbox_logs", "sandbox_logs", "allowed", conversation_id, detail={"service": service, "count": len(entries)})
    return {"entries": entries}


def tool_query_sandbox_db(
    conn: sqlite3.Connection,
    actor_id: str,
    actor_role: str,
    conversation_id: str,
    sql_query: str,
    sandbox_db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    require_permission(actor_role, "tool:read_only")
    cleaned = sql_query.strip().rstrip(";")
    if not re.match(r"^(SELECT|WITH)\b", cleaned, flags=re.IGNORECASE):
        _audit(conn, actor_id, actor_role, "query_sandbox_db", "sandbox_db", "denied", conversation_id, detail={"sql": sql_query})
        raise ToolExecutionError("Only read-only SELECT/WITH queries are permitted.")
    if re.search(r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|CREATE|ATTACH|DETACH|PRAGMA|REPLACE)\b", cleaned, flags=re.IGNORECASE):
        _audit(conn, actor_id, actor_role, "query_sandbox_db", "sandbox_db", "denied", conversation_id, detail={"sql": sql_query})
        raise ToolExecutionError("Write or DDL SQL keywords are blocked in read-only sandbox query tool.")

    db_file = sandbox_db_path or SANDBOX_DB_PATH
    init_sandbox_db(db_file)
    s_conn = get_sandbox_conn(db_file)
    try:
        rows = [dict(r) for r in s_conn.execute(cleaned).fetchall()[:50]]
    finally:
        s_conn.close()
    _audit(conn, actor_id, actor_role, "query_sandbox_db", "sandbox_db", "allowed", conversation_id, detail={"sql": cleaned, "rows": len(rows)})
    return {"rows": rows, "row_count": len(rows)}


def tool_read_sandbox_code(
    conn: sqlite3.Connection,
    actor_id: str,
    actor_role: str,
    conversation_id: str,
    relative_path: str,
) -> Dict[str, Any]:
    require_permission(actor_role, "tool:read_only")
    target = (SANDBOX_ROOT / relative_path).resolve()
    if not str(target).startswith(str(SANDBOX_ROOT.resolve())) or not target.is_file():
        _audit(conn, actor_id, actor_role, "read_sandbox_code", "sandbox_code", "denied", conversation_id, detail={"path": relative_path})
        raise ToolExecutionError(f"Invalid or missing sandbox file: {relative_path}")
    content = target.read_text(encoding="utf-8")
    _audit(conn, actor_id, actor_role, "read_sandbox_code", "sandbox_code", "allowed", conversation_id, resource_id=relative_path)
    return {"path": relative_path, "content": content}


def tool_call_sandbox_api(
    conn: sqlite3.Connection,
    actor_id: str,
    actor_role: str,
    conversation_id: str,
    endpoint: str,
    params: Optional[Dict[str, Any]] = None,
    sandbox_db_path: Optional[Path] = None,
) -> Dict[str, Any]:
    require_permission(actor_role, "tool:read_only")
    params = params or {}
    db_file = sandbox_db_path or SANDBOX_DB_PATH
    init_sandbox_db(db_file)

    try:
        if endpoint == "dashboard_summary":
            res = get_collection_summary(params.get("date", "2026-12-14"), db_path=db_file)
            out = {"ok": True, "status_code": 200, "data": res}
        elif endpoint == "dialer_call":
            try:
                res = initiate_call(
                    agent_id=params.get("agent_id", "AG-104"),
                    borrower_id=params.get("borrower_id", "BR-104"),
                    local_hour=params.get("local_hour", 19),
                    db_path=db_file,
                )
                out = {"ok": True, "status_code": 200, "data": res}
            except ComplianceWindowError as exc:
                out = {"ok": False, "status_code": 403, "error": str(exc), "error_type": "ComplianceWindowError"}
        elif endpoint == "whatsapp_send":
            try:
                res = send_whatsapp_reminder(
                    borrower_id=params.get("borrower_id", "BR-101"),
                    raw_phone=params.get("phone", "+919876543210"),
                    amount=float(params.get("amount", 120000.0)),
                )
                out = {"ok": True, "status_code": 200, "data": res}
            except (ValueError, RuntimeError) as exc:
                out = {"ok": False, "status_code": 502, "error": str(exc), "error_type": type(exc).__name__}
        elif endpoint == "reports_export":
            res = export_daily_report(
                target_date=params.get("date", "2026-12-14"),
                fmt=params.get("fmt", "json"),
                mask_pii=bool(params.get("mask_pii", True)),
                db_path=db_file,
            )
            out = {"ok": True, "status_code": 200, "data": res}
        else:
            raise ToolExecutionError(f"Unknown sandbox endpoint: {endpoint}")
    except Exception as exc:
        if isinstance(exc, ToolExecutionError):
            raise
        out = {"ok": False, "status_code": 500, "error": str(exc)}

    _audit(conn, actor_id, actor_role, "call_sandbox_api", "sandbox_api", "allowed", conversation_id, resource_id=endpoint, detail={"status_code": out.get("status_code")})
    return out


def _run_pytest_subprocess(test_rel_path: str, work_root: Path) -> Dict[str, Any]:
    env = os.environ.copy()
    env["PYTHONPATH"] = str(work_root)
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", test_rel_path, "-v", "--tb=short"],
        cwd=str(work_root),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    return {
        "returncode": proc.returncode,
        "passed": proc.returncode == 0,
        "output": (proc.stdout + "\n" + proc.stderr).strip(),
    }


def tool_run_sandbox_tests(
    conn: sqlite3.Connection,
    actor_id: str,
    actor_role: str,
    conversation_id: str,
    test_path: str = "sandbox_app/tests",
) -> Dict[str, Any]:
    require_permission(actor_role, "tool:read_only")
    target = (SANDBOX_ROOT.parent / test_path).resolve()
    if not str(target).startswith(str(SANDBOX_ROOT.resolve())):
        raise ToolExecutionError("Test path must reside inside sandbox_app/")
    res = _run_pytest_subprocess(test_path, SANDBOX_ROOT.parent)
    _audit(conn, actor_id, actor_role, "run_sandbox_tests", "pytest", "allowed", conversation_id, resource_id=test_path, detail={"passed": res["passed"]})
    return res


def tool_propose_and_test_sandbox_patch(
    conn: sqlite3.Connection,
    actor_id: str,
    actor_role: str,
    conversation_id: str,
    target_file: str,
    search_block: str,
    replace_block: str,
    test_path: str,
    branch_name: str,
    pr_title: str,
    root_cause: str,
) -> Dict[str, Any]:
    """Patch sandbox code inside an isolated worktree, run pytest, and create PR only if tests pass."""
    require_permission(actor_role, "tool:propose_sandbox_pr")
    if not ALLOW_AUTONOMOUS_PR:
        raise ToolExecutionError("Autonomous PR creation is disabled by policy.")

    source_file = (SANDBOX_ROOT / target_file).resolve()
    if not str(source_file).startswith(str(SANDBOX_ROOT.resolve())) or not source_file.is_file():
        raise ToolExecutionError(f"Invalid target file: {target_file}")

    worktree_root = WORKTREES_DIR / f"{branch_name}-{uuid.uuid4().hex[:6]}"
    worktree_sandbox = worktree_root / "sandbox_app"
    worktree_root.mkdir(parents=True, exist_ok=True)

    try:
        shutil.copytree(
            SANDBOX_ROOT,
            worktree_sandbox,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache", "data"),
        )
        wt_file = (worktree_sandbox / target_file).resolve()
        original_text = wt_file.read_text(encoding="utf-8")
        if search_block not in original_text:
            return {
                "applied": False,
                "tests_passed": False,
                "reverted": True,
                "error": "Target search_block not found in file.",
                "diff_text": "",
                "test_output": "",
            }

        patched_text = original_text.replace(search_block, replace_block, 1)
        wt_file.write_text(patched_text, encoding="utf-8")

        diff_lines = list(
            difflib.unified_diff(
                original_text.splitlines(keepends=True),
                patched_text.splitlines(keepends=True),
                fromfile=f"a/sandbox_app/{target_file}",
                tofile=f"b/sandbox_app/{target_file}",
            )
        )
        diff_text = "".join(diff_lines)
        test_cmd = f"pytest {test_path} -v"
        test_res = _run_pytest_subprocess(test_path, worktree_root)

        if not test_res["passed"]:
            # Revert / discard failed worktree and never open a PR with failing tests
            _audit(
                conn,
                actor_id,
                actor_role,
                "propose_and_test_sandbox_patch",
                "sandbox_worktree",
                "executed",
                conversation_id,
                resource_id=branch_name,
                detail={"tests_passed": False, "reverted": True},
            )
            return {
                "applied": True,
                "tests_passed": False,
                "reverted": True,
                "pr_created": False,
                "branch_name": branch_name,
                "diff_text": diff_text,
                "test_command": test_cmd,
                "test_output": test_res["output"],
            }

        pr_id = f"PR-{uuid.uuid4().hex[:6].upper()}"
        conn.execute(
            """
            INSERT INTO pull_requests (
                id, conversation_id, branch_name, title, root_cause, target_file,
                diff_text, test_command, tests_passed, test_output, status, reviewed_by, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?, 'pending_review', NULL, ?)
            """,
            (
                pr_id,
                conversation_id,
                branch_name,
                pr_title,
                root_cause,
                f"sandbox_app/{target_file}",
                diff_text,
                test_cmd,
                test_res["output"],
                utc_now(),
            ),
        )
        _audit(
            conn,
            actor_id,
            actor_role,
            "create_pull_request",
            "pull_request",
            "executed",
            conversation_id,
            resource_id=pr_id,
            detail={"branch": branch_name, "tests_passed": True},
        )
        return {
            "applied": True,
            "tests_passed": True,
            "reverted": False,
            "pr_created": True,
            "pr_id": pr_id,
            "branch_name": branch_name,
            "diff_text": diff_text,
            "test_command": test_cmd,
            "test_output": test_res["output"],
        }
    finally:
        shutil.rmtree(worktree_root, ignore_errors=True)


def tool_record_classification(
    conn: sqlite3.Connection,
    conversation_id: str,
    category: str,
    confidence: float,
    rationale: str,
    evidence: List[str],
) -> Dict[str, Any]:
    conv = conn.execute(
        "SELECT current_classification FROM conversations WHERE id = ?",
        (conversation_id,),
    ).fetchone()
    prev = conv["current_classification"] if conv else None
    is_reclass = 1 if (prev and prev != category) else 0
    conn.execute(
        """
        INSERT INTO classifications (conversation_id, category, confidence, rationale, evidence_json, previous_category, is_reclassification, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            conversation_id,
            category,
            confidence,
            rationale,
            json.dumps(evidence),
            prev,
            is_reclass,
            utc_now(),
        ),
    )
    conn.execute(
        """
        UPDATE conversations
        SET current_classification = ?, classification_confidence = ?, updated_at = ?
        WHERE id = ?
        """,
        (category, confidence, utc_now(), conversation_id),
    )
    return {
        "category": category,
        "confidence": confidence,
        "previous_category": prev,
        "is_reclassification": bool(is_reclass),
    }


def _detect_requirement_conflicts(
    existing_decisions: List[Dict[str, str]],
    incoming_constraints: List[Dict[str, str]],
) -> List[Dict[str, str]]:
    """Compare new stakeholder constraints against agreed PRD decisions for contradictions."""
    contradictory_pairs = [
        ({"masked", "mask_pii", "mask", "redact"}, {"unmasked", "raw", "plain", "visible"}),
        ({"pdf_only", "pdf"}, {"csv", "excel"}),
        ({"allow_after_7pm", "disable_7pm_block", "bypass_7pm"}, {"enforce_7pm", "rbi", "trai", "prohibited"}),
        ({"manual_approval", "human_review"}, {"auto_send", "fully_autonomous_send"}),
    ]
    found: List[Dict[str, str]] = []
    for inc in incoming_constraints:
        inc_text = (inc.get("requirement", "") + " " + inc.get("tags", "")).lower()
        inc_field = inc.get("field_name", "general")
        for agreed in existing_decisions:
            ag_text = (agreed.get("decision", "") + " " + agreed.get("tags", "")).lower()
            if agreed.get("field_name") and inc_field != "general" and agreed.get("field_name") != inc_field:
                continue
            for set_a, set_b in contradictory_pairs:
                a_in_ag = any(k in ag_text for k in set_a)
                b_in_inc = any(k in inc_text for k in set_b)
                b_in_ag = any(k in ag_text for k in set_b)
                a_in_inc = any(k in inc_text for k in set_a)
                if (a_in_ag and b_in_inc) or (b_in_ag and a_in_inc):
                    found.append(
                        {
                            "field_name": agreed.get("field_name", inc_field),
                            "existing_decision": agreed["decision"],
                            "existing_source": agreed.get("source", "Agreed PRD Decision"),
                            "conflicting_requirement": inc["requirement"],
                            "conflicting_source": inc.get("source", "Stakeholder"),
                        }
                    )
    return found


def tool_create_or_update_prd(
    conn: sqlite3.Connection,
    actor_id: str,
    actor_role: str,
    conversation_id: str,
    title: str,
    content: Dict[str, Any],
    incoming_constraints: Optional[List[Dict[str, str]]] = None,
    change_summary: str = "Initial PRD draft",
) -> Dict[str, Any]:
    require_permission(actor_role, "tool:create_prd")
    existing = conn.execute(
        "SELECT * FROM prds WHERE conversation_id = ?",
        (conversation_id,),
    ).fetchone()

    now = utc_now()
    if not existing:
        prd_id = f"PRD-{uuid.uuid4().hex[:6].upper()}"
        conn.execute(
            """
            INSERT INTO prds (id, conversation_id, title, version, status, content_json, approved_by, created_at, updated_at)
            VALUES (?, ?, ?, 1, 'in_review', ?, NULL, ?, ?)
            """,
            (prd_id, conversation_id, title, json.dumps(content), now, now),
        )
        conn.execute(
            """
            INSERT INTO prd_versions (prd_id, version, content_json, change_summary, author_role, created_at)
            VALUES (?, 1, ?, ?, ?, ?)
            """,
            (prd_id, json.dumps(content), change_summary, actor_role, now),
        )
        _audit(conn, actor_id, actor_role, "create_prd", "prd", "executed", conversation_id, resource_id=prd_id)
        return {"prd_id": prd_id, "version": 1, "conflicts": [], "status": "in_review"}

    prd_id = existing["id"]
    prev_content = json.loads(existing["content_json"])
    agreed_decisions = prev_content.get("agreed_decisions", [])
    conflicts = _detect_requirement_conflicts(agreed_decisions, incoming_constraints or [])

    if conflicts:
        created_conflicts = []
        for c in conflicts:
            cid = f"CONF-{uuid.uuid4().hex[:6].upper()}"
            conn.execute(
                """
                INSERT INTO conflicts (
                    id, conversation_id, prd_id, field_name, existing_decision,
                    existing_source, conflicting_requirement, conflicting_source,
                    status, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'open', ?)
                """,
                (
                    cid,
                    conversation_id,
                    prd_id,
                    c["field_name"],
                    c["existing_decision"],
                    c["existing_source"],
                    c["conflicting_requirement"],
                    c["conflicting_source"],
                    now,
                ),
            )
            created_conflicts.append({"id": cid, **c})

        # Preserve agreed_decisions untouched and flag PRD as conflict_blocked
        conn.execute(
            "UPDATE prds SET status = 'conflict_blocked', updated_at = ? WHERE id = ?",
            (now, prd_id),
        )
        _audit(conn, actor_id, actor_role, "detect_prd_conflict", "conflict", "executed", conversation_id, resource_id=prd_id, detail={"count": len(created_conflicts)})
        return {
            "prd_id": prd_id,
            "version": existing["version"],
            "conflicts": created_conflicts,
            "status": "conflict_blocked",
        }

    # Merge non-conflicting updates while preserving previously agreed decisions
    merged = {**prev_content, **content}
    merged["agreed_decisions"] = agreed_decisions + [
        d for d in content.get("agreed_decisions", []) if d not in agreed_decisions
    ]
    new_version = existing["version"] + 1
    conn.execute(
        """
        UPDATE prds SET title = ?, version = ?, content_json = ?, status = 'in_review', updated_at = ?
        WHERE id = ?
        """,
        (title or existing["title"], new_version, json.dumps(merged), now, prd_id),
    )
    conn.execute(
        """
        INSERT INTO prd_versions (prd_id, version, content_json, change_summary, author_role, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (prd_id, new_version, json.dumps(merged), change_summary, actor_role, now),
    )
    _audit(conn, actor_id, actor_role, "update_prd", "prd", "executed", conversation_id, resource_id=prd_id, detail={"version": new_version})
    return {"prd_id": prd_id, "version": new_version, "conflicts": [], "status": "in_review"}


def tool_create_ticket(
    conn: sqlite3.Connection,
    actor_id: str,
    actor_role: str,
    conversation_id: str,
    title: str,
    description: str,
    ticket_type: str,
    assignee_role: str,
    prd_id: Optional[str] = None,
    blockers: Optional[List[str]] = None,
    pending_approvals: Optional[List[str]] = None,
    status: str = "open",
) -> Dict[str, Any]:
    require_permission(actor_role, "tool:create_ticket")
    ticket_id = f"TKT-{uuid.uuid4().hex[:6].upper()}"
    now = utc_now()
    conn.execute(
        """
        INSERT INTO tickets (
            id, conversation_id, prd_id, title, description, ticket_type, status,
            assignee_role, blockers_json, pending_approvals_json, follow_up_notes_json,
            created_at, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, '[]', ?, ?)
        """,
        (
            ticket_id,
            conversation_id,
            prd_id,
            title,
            description,
            ticket_type,
            status,
            assignee_role,
            json.dumps(blockers or []),
            json.dumps(pending_approvals or []),
            now,
            now,
        ),
    )
    _audit(conn, actor_id, actor_role, "create_ticket", "ticket", "executed", conversation_id, resource_id=ticket_id)
    return {"ticket_id": ticket_id, "status": status, "assignee_role": assignee_role}


def tool_escalate_issue(
    conn: sqlite3.Connection,
    actor_id: str,
    actor_role: str,
    conversation_id: str,
    title: str,
    reason: str,
    investigation_summary: str,
    blockers: Optional[List[str]] = None,
) -> Dict[str, Any]:
    require_permission(actor_role, "tool:escalate")
    ticket = tool_create_ticket(
        conn=conn,
        actor_id=actor_id,
        actor_role=actor_role,
        conversation_id=conversation_id,
        title=title,
        description=f"Escalation Reason: {reason}\n\nInvestigation Details:\n{investigation_summary}",
        ticket_type="bug_escalation",
        assignee_role="engineer",
        blockers=blockers or [reason],
        pending_approvals=["Engineering Triage & External Secret/Config Provisioning"],
        status="blocked",
    )
    conn.execute(
        "UPDATE conversations SET status = 'escalated', updated_at = ? WHERE id = ?",
        (utc_now(), conversation_id),
    )
    _audit(conn, actor_id, actor_role, "escalate_issue", "conversation", "executed", conversation_id, resource_id=ticket["ticket_id"], detail={"reason": reason})
    return {"escalated": True, "ticket_id": ticket["ticket_id"], "status": "escalated"}
