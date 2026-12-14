"""FastAPI backend for the Autonomous AI Product & Engineering Agent Platform."""

import json
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from agent_platform.agent import run_agent_turn
from agent_platform.config import PLATFORM_DB_PATH, ROOT_DIR, SANDBOX_DB_PATH
from agent_platform.database import get_db, init_platform_db, log_audit, rows_to_list, utc_now
from agent_platform.followup_engine import scan_and_nudge_followups, validate_resolution_and_close_or_reopen
from agent_platform.knowledge_base import add_feedback_to_kb
from agent_platform.llm_client import resolve_active_provider
from agent_platform.rbac import RBACDeniedError, require_permission
from agent_platform.seed import seed_platform_data
from sandbox_app.app import sandbox_router
from sandbox_app.db import init_sandbox_db

app = FastAPI(
    title="CredResolve Autonomous AI Product & Engineering Agent",
    version="1.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(sandbox_router)


def get_actor(
    x_user_id: str = Header(default="USR-OPS"),
    x_user_role: str = Header(default="ops_user"),
) -> Dict[str, str]:
    """Extract current actor identity and RBAC role from headers (defaulting to ops_user)."""
    return {"user_id": x_user_id, "role": x_user_role}


def get_conn():
    conn = get_db(PLATFORM_DB_PATH)
    try:
        yield conn
    finally:
        conn.close()


@app.on_event("startup")
def on_startup() -> None:
    init_platform_db(PLATFORM_DB_PATH)
    init_sandbox_db(SANDBOX_DB_PATH)
    conn = get_db(PLATFORM_DB_PATH)
    try:
        seed_platform_data(conn)
    finally:
        conn.close()


# ---- Request Schemas ----
class CreateConversationReq(BaseModel):
    title: Optional[str] = None
    initial_message: Optional[str] = None
    sender_name: Optional[str] = None


class SendMessageReq(BaseModel):
    content: str = Field(min_length=1)
    sender_name: Optional[str] = None
    sender_role: str = "user"


class ResolveConflictReq(BaseModel):
    resolution: str = Field(pattern="^(keep_existing|adopt_new|compromise)$")
    resolution_note: str = Field(min_length=3)


class ReviewPRReq(BaseModel):
    decision: str = Field(pattern="^(approve_merge|reject)$")
    comment: Optional[str] = None


class UpdateTicketReq(BaseModel):
    status: str
    note: Optional[str] = None


class ValidateResolutionReq(BaseModel):
    validation_mode: str = "sandbox_check"
    simulated_outcome_ok: Optional[bool] = None


class FeedbackReq(BaseModel):
    conversation_id: str
    message_id: Optional[int] = None
    rating: str = Field(pattern="^(correct|incorrect)$")
    expected_category: Optional[str] = None
    correction_note: str = Field(min_length=3)


# ---- Endpoints ----
@app.get("/api/health")
def health():
    prov, model = resolve_active_provider()
    return {
        "status": "ok",
        "llm_provider": prov,
        "llm_model": model,
        "platform_db": str(PLATFORM_DB_PATH),
        "sandbox_db": str(SANDBOX_DB_PATH),
    }


@app.get("/api/users")
def list_users(conn=Depends(get_conn)):
    return {"users": rows_to_list(conn.execute("SELECT * FROM users ORDER BY id").fetchall())}


@app.get("/api/conversations")
def list_conversations(conn=Depends(get_conn), actor=Depends(get_actor)):
    try:
        require_permission(actor["role"], "view_workspace")
    except RBACDeniedError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    rows = conn.execute(
        """
        SELECT c.*,
               (SELECT COUNT(*) FROM messages m WHERE m.conversation_id = c.id) AS message_count,
               (SELECT COUNT(*) FROM conflicts cf WHERE cf.conversation_id = c.id AND cf.status = 'open') AS open_conflicts,
               (SELECT COUNT(*) FROM pull_requests pr WHERE pr.conversation_id = c.id AND pr.status = 'pending_review') AS pending_prs
        FROM conversations c
        ORDER BY c.updated_at DESC
        """
    ).fetchall()
    return {"conversations": rows_to_list(rows)}


@app.post("/api/conversations")
def create_conversation(req: CreateConversationReq, conn=Depends(get_conn), actor=Depends(get_actor)):
    try:
        require_permission(actor["role"], "create_conversation")
    except RBACDeniedError as exc:
        log_audit(conn, actor["user_id"], actor["role"], "create_conversation", "conversation", "denied")
        conn.commit()
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    cid = f"CONV-{uuid.uuid4().hex[:6].upper()}"
    now = utc_now()
    title = req.title or (req.initial_message[:64] if req.initial_message else "New Issue")
    conn.execute(
        """
        INSERT INTO conversations (id, user_id, title, status, created_at, updated_at)
        VALUES (?, ?, ?, 'gathering', ?, ?)
        """,
        (cid, actor["user_id"], title, now, now),
    )
    log_audit(conn, actor["user_id"], actor["role"], "create_conversation", "conversation", "allowed", cid, cid)
    conn.commit()

    turn_result = None
    if req.initial_message:
        user_row = conn.execute("SELECT name FROM users WHERE id = ?", (actor["user_id"],)).fetchone()
        sender = req.sender_name or (user_row["name"] if user_row else actor["user_id"])
        turn_result = run_agent_turn(
            conn=conn,
            conversation_id=cid,
            user_message=req.initial_message,
            actor_id=actor["user_id"],
            actor_role=actor["role"],
            sender_name=sender,
            sender_role="user",
            sandbox_db_path=SANDBOX_DB_PATH,
        )

    conv = dict(conn.execute("SELECT * FROM conversations WHERE id = ?", (cid,)).fetchone())
    return {"conversation": conv, "turn": turn_result}


@app.get("/api/conversations/{cid}")
def get_conversation_detail(cid: str, conn=Depends(get_conn), actor=Depends(get_actor)):
    try:
        require_permission(actor["role"], "view_workspace")
    except RBACDeniedError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    conv = conn.execute("SELECT * FROM conversations WHERE id = ?", (cid,)).fetchone()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found")

    messages = rows_to_list(conn.execute("SELECT * FROM messages WHERE conversation_id = ? ORDER BY id ASC", (cid,)).fetchall())
    classifications = rows_to_list(conn.execute("SELECT * FROM classifications WHERE conversation_id = ? ORDER BY id ASC", (cid,)).fetchall())
    prds = rows_to_list(conn.execute("SELECT * FROM prds WHERE conversation_id = ?", (cid,)).fetchall())
    for p in prds:
        p["content"] = json.loads(p["content_json"])
        p["versions"] = rows_to_list(conn.execute("SELECT * FROM prd_versions WHERE prd_id = ? ORDER BY version DESC", (p["id"],)).fetchall())
    conflicts = rows_to_list(conn.execute("SELECT * FROM conflicts WHERE conversation_id = ? ORDER BY created_at DESC", (cid,)).fetchall())
    tickets = rows_to_list(conn.execute("SELECT * FROM tickets WHERE conversation_id = ? ORDER BY created_at DESC", (cid,)).fetchall())
    prs = rows_to_list(conn.execute("SELECT * FROM pull_requests WHERE conversation_id = ? ORDER BY created_at DESC", (cid,)).fetchall())
    traces = rows_to_list(conn.execute("SELECT * FROM traces WHERE conversation_id = ? ORDER BY id ASC", (cid,)).fetchall())
    audits = rows_to_list(conn.execute("SELECT * FROM audit_logs WHERE conversation_id = ? ORDER BY id DESC", (cid,)).fetchall())
    fb = rows_to_list(conn.execute("SELECT * FROM feedback WHERE conversation_id = ? ORDER BY id DESC", (cid,)).fetchall())

    total_cost = round(sum(t["cost_usd"] for t in traces), 6)
    total_latency = round(sum(t["latency_ms"] for t in traces), 2)

    return {
        "conversation": dict(conv),
        "messages": messages,
        "classifications": classifications,
        "prds": prds,
        "conflicts": conflicts,
        "tickets": tickets,
        "pull_requests": prs,
        "traces": traces,
        "audit_logs": audits,
        "feedback": fb,
        "telemetry": {"total_cost_usd": total_cost, "total_latency_ms": total_latency},
    }


@app.post("/api/conversations/{cid}/messages")
def send_message(cid: str, req: SendMessageReq, conn=Depends(get_conn), actor=Depends(get_actor)):
    try:
        require_permission(actor["role"], "send_message")
    except RBACDeniedError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    user_row = conn.execute("SELECT name FROM users WHERE id = ?", (actor["user_id"],)).fetchone()
    sender = req.sender_name or (user_row["name"] if user_row else actor["user_id"])
    try:
        turn = run_agent_turn(
            conn=conn,
            conversation_id=cid,
            user_message=req.content,
            actor_id=actor["user_id"],
            actor_role=actor["role"],
            sender_name=sender,
            sender_role=req.sender_role,
            sandbox_db_path=SANDBOX_DB_PATH,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return turn


@app.post("/api/prds/{prd_id}/approve")
def approve_prd(prd_id: str, conn=Depends(get_conn), actor=Depends(get_actor)):
    try:
        require_permission(actor["role"], "approve_prd")
    except RBACDeniedError as exc:
        log_audit(conn, actor["user_id"], actor["role"], "approve_prd", "prd", "denied", resource_id=prd_id)
        conn.commit()
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    prd = conn.execute("SELECT * FROM prds WHERE id = ?", (prd_id,)).fetchone()
    if not prd:
        raise HTTPException(status_code=404, detail="PRD not found")
    if prd["status"] == "conflict_blocked":
        raise HTTPException(status_code=409, detail="Cannot approve PRD while open stakeholder conflicts exist.")

    now = utc_now()
    conn.execute("UPDATE prds SET status = 'approved', approved_by = ?, updated_at = ? WHERE id = ?", (actor["user_id"], now, prd_id))
    conn.execute("UPDATE tickets SET status = 'in_progress', pending_approvals_json = '[]', updated_at = ? WHERE prd_id = ?", (now, prd_id))
    conn.execute("UPDATE conversations SET status = 'resolved', updated_at = ? WHERE id = ?", (now, prd["conversation_id"]))
    log_audit(conn, actor["user_id"], actor["role"], "approve_prd", "prd", "executed", prd["conversation_id"], prd_id)
    conn.commit()
    return {"prd_id": prd_id, "status": "approved", "approved_by": actor["user_id"]}


@app.post("/api/conflicts/{conflict_id}/resolve")
def resolve_conflict(conflict_id: str, req: ResolveConflictReq, conn=Depends(get_conn), actor=Depends(get_actor)):
    try:
        require_permission(actor["role"], "resolve_conflict")
    except RBACDeniedError as exc:
        log_audit(conn, actor["user_id"], actor["role"], "resolve_conflict", "conflict", "denied", resource_id=conflict_id)
        conn.commit()
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    conf = conn.execute("SELECT * FROM conflicts WHERE id = ?", (conflict_id,)).fetchone()
    if not conf:
        raise HTTPException(status_code=404, detail="Conflict not found")

    status_map = {
        "keep_existing": "resolved_keep_existing",
        "adopt_new": "resolved_adopt_new",
        "compromise": "resolved_compromise",
    }
    now = utc_now()
    conn.execute(
        "UPDATE conflicts SET status = ?, resolution_note = ?, resolved_by = ?, resolved_at = ? WHERE id = ?",
        (status_map[req.resolution], req.resolution_note, actor["user_id"], now, conflict_id),
    )

    # Update PRD version cleanly if no more open conflicts remain
    if conf["prd_id"]:
        remaining = conn.execute(
            "SELECT COUNT(*) FROM conflicts WHERE prd_id = ? AND status = 'open'",
            (conf["prd_id"],),
        ).fetchone()[0]
        if remaining == 0:
            prd = conn.execute("SELECT * FROM prds WHERE id = ?", (conf["prd_id"],)).fetchone()
            content = json.loads(prd["content_json"])
            decisions = content.get("agreed_decisions", [])
            if req.resolution == "adopt_new":
                decisions = [d for d in decisions if d.get("field_name") != conf["field_name"]]
                decisions.append({"field_name": conf["field_name"], "decision": conf["conflicting_requirement"], "source": f"{conf['conflicting_source']} (approved by {actor['user_id']})", "tags": req.resolution_note.lower()})
            elif req.resolution == "compromise":
                decisions = [d for d in decisions if d.get("field_name") != conf["field_name"]]
                decisions.append({"field_name": conf["field_name"], "decision": req.resolution_note, "source": f"Compromise resolved by {actor['user_id']}", "tags": "compromise"})
            content["agreed_decisions"] = decisions
            new_ver = prd["version"] + 1
            conn.execute(
                "UPDATE prds SET status = 'in_review', version = ?, content_json = ?, updated_at = ? WHERE id = ?",
                (new_ver, json.dumps(content), now, conf["prd_id"]),
            )
            conn.execute(
                "INSERT INTO prd_versions (prd_id, version, content_json, change_summary, author_role, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                (conf["prd_id"], new_ver, json.dumps(content), f"Conflict {conflict_id} resolved ({req.resolution}): {req.resolution_note}", actor["role"], now),
            )
            conn.execute("UPDATE conversations SET status = 'prd_pending_approval', updated_at = ? WHERE id = ?", (now, conf["conversation_id"]))

    log_audit(conn, actor["user_id"], actor["role"], "resolve_conflict", "conflict", "executed", conf["conversation_id"], conflict_id, {"resolution": req.resolution})
    conn.commit()
    return {"conflict_id": conflict_id, "status": status_map[req.resolution]}


@app.post("/api/prs/{pr_id}/review")
def review_pr(pr_id: str, req: ReviewPRReq, conn=Depends(get_conn), actor=Depends(get_actor)):
    try:
        require_permission(actor["role"], "review_pr")
    except RBACDeniedError as exc:
        log_audit(conn, actor["user_id"], actor["role"], "review_pr", "pull_request", "denied", resource_id=pr_id)
        conn.commit()
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    pr = conn.execute("SELECT * FROM pull_requests WHERE id = ?", (pr_id,)).fetchone()
    if not pr:
        raise HTTPException(status_code=404, detail="Pull request not found")

    new_pr_status = "approved_merged" if req.decision == "approve_merge" else "rejected"
    new_conv_status = "resolved" if req.decision == "approve_merge" else "investigating"
    now = utc_now()
    conn.execute("UPDATE pull_requests SET status = ?, reviewed_by = ? WHERE id = ?", (new_pr_status, actor["user_id"], pr_id))
    conn.execute("UPDATE conversations SET status = ?, updated_at = ? WHERE id = ?", (new_conv_status, now, pr["conversation_id"]))
    conn.execute(
        """
        INSERT INTO messages (conversation_id, sender_role, sender_name, content, metadata_json, created_at)
        VALUES (?, 'assistant', 'Ownership & Follow-up Monitor', ?, ?, ?)
        """,
        (
            pr["conversation_id"],
            f"Pull Request `{pr_id}` was **{new_pr_status}** by `{actor['user_id']}` ({actor['role']}). {req.comment or ''}",
            json.dumps({"pr_id": pr_id, "decision": new_pr_status}),
            now,
        ),
    )
    log_audit(conn, actor["user_id"], actor["role"], "review_pr", "pull_request", "executed", pr["conversation_id"], pr_id, {"decision": new_pr_status})
    conn.commit()
    return {"pr_id": pr_id, "status": new_pr_status, "reviewed_by": actor["user_id"]}


@app.post("/api/tickets/{ticket_id}/status")
def update_ticket(ticket_id: str, req: UpdateTicketReq, conn=Depends(get_conn), actor=Depends(get_actor)):
    try:
        require_permission(actor["role"], "update_ticket_status")
    except RBACDeniedError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    tkt = conn.execute("SELECT * FROM tickets WHERE id = ?", (ticket_id,)).fetchone()
    if not tkt:
        raise HTTPException(status_code=404, detail="Ticket not found")

    notes = json.loads(tkt["follow_up_notes_json"] or "[]")
    if req.note:
        notes.append(f"{utc_now()} ({actor['user_id']}): {req.note}")
    conn.execute(
        "UPDATE tickets SET status = ?, follow_up_notes_json = ?, updated_at = ? WHERE id = ?",
        (req.status, json.dumps(notes), utc_now(), ticket_id),
    )
    log_audit(conn, actor["user_id"], actor["role"], "update_ticket_status", "ticket", "executed", tkt["conversation_id"], ticket_id, {"status": req.status})
    conn.commit()
    return {"ticket_id": ticket_id, "status": req.status}


@app.post("/api/followups/scan")
def trigger_followups(conversation_id: Optional[str] = None, conn=Depends(get_conn), actor=Depends(get_actor)):
    try:
        actions = scan_and_nudge_followups(conn, actor["user_id"], actor["role"], conversation_id=conversation_id)
        return {"actions": actions, "count": len(actions)}
    except RBACDeniedError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc


@app.post("/api/conversations/{cid}/validate")
def validate_conversation(cid: str, req: ValidateResolutionReq, conn=Depends(get_conn), actor=Depends(get_actor)):
    try:
        return validate_resolution_and_close_or_reopen(
            conn, cid, actor["user_id"], actor["role"],
            validation_mode=req.validation_mode,
            simulated_outcome_ok=req.simulated_outcome_ok,
        )
    except RBACDeniedError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/feedback")
def submit_feedback(req: FeedbackReq, conn=Depends(get_conn), actor=Depends(get_actor)):
    try:
        require_permission(actor["role"], "submit_feedback")
    except RBACDeniedError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc

    now = utc_now()
    conn.execute(
        """
        INSERT INTO feedback (conversation_id, message_id, rating, expected_category, correction_note, user_id, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (req.conversation_id, req.message_id, req.rating, req.expected_category, req.correction_note, actor["user_id"], now),
    )
    kb_id = None
    if req.rating == "incorrect":
        kb_id = add_feedback_to_kb(conn, req.conversation_id, req.expected_category, req.correction_note, actor["user_id"])
    log_audit(conn, actor["user_id"], actor["role"], "submit_feedback", "feedback", "executed", req.conversation_id, kb_id, {"rating": req.rating})
    conn.commit()
    return {"recorded": True, "kb_correction_id": kb_id}


@app.get("/api/kb")
def list_kb(conn=Depends(get_conn), actor=Depends(get_actor)):
    require_permission(actor["role"], "view_workspace")
    return {"entries": rows_to_list(conn.execute("SELECT * FROM kb_entries ORDER BY is_active DESC, created_at DESC").fetchall())}


@app.get("/api/audit")
def list_audit(limit: int = 100, conn=Depends(get_conn), actor=Depends(get_actor)):
    require_permission(actor["role"], "view_workspace")
    return {"audit_logs": rows_to_list(conn.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall())}


@app.get("/api/evals")
def list_evals(conn=Depends(get_conn)):
    runs = rows_to_list(conn.execute("SELECT * FROM eval_runs ORDER BY created_at DESC LIMIT 10").fetchall())
    for r in runs:
        r["metrics"] = json.loads(r["metrics_json"])
        r["results"] = json.loads(r["results_json"])
    return {"runs": runs}


@app.post("/api/evals/run")
def run_eval_endpoint(conn=Depends(get_conn), actor=Depends(get_actor)):
    try:
        require_permission(actor["role"], "run_evals")
    except RBACDeniedError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    from evals.runner import run_evaluation_suite
    report = run_evaluation_suite(save_to_db_conn=conn)
    return report


# Serve built React frontend if available
FRONTEND_DIST = ROOT_DIR / "frontend" / "dist"
if FRONTEND_DIST.exists():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path.startswith("api/") or full_path.startswith("sandbox/"):
            raise HTTPException(status_code=404, detail="Not found")
        index_file = FRONTEND_DIST / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file))
        raise HTTPException(status_code=404, detail="Frontend not built")
