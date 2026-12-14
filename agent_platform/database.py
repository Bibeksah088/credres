"""Persistent SQLite storage for conversations, PRDs, conflicts, tickets, PRs, KB, feedback, traces, and evals."""

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from agent_platform.config import PLATFORM_DB_PATH


def utc_now() -> str:
    """Return ISO-8601 UTC timestamp."""
    return datetime.now(timezone.utc).isoformat()


def get_db(db_path: Optional[Path] = None) -> sqlite3.Connection:
    """Return SQLite connection with Row factory and foreign keys enabled."""
    path = Path(db_path or PLATFORM_DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_platform_db(db_path: Optional[Path] = None, reset: bool = False) -> Path:
    """Create platform tables if missing (or reset cleanly for tests)."""
    path = Path(db_path or PLATFORM_DB_PATH)
    if reset and path.exists():
        path.unlink()

    conn = get_db(path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                role TEXT NOT NULL, -- ops_user, product_manager, engineer, admin
                email TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS conversations (
                id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                title TEXT NOT NULL,
                current_classification TEXT,
                classification_confidence REAL DEFAULT 0.0,
                status TEXT NOT NULL DEFAULT 'gathering',
                missing_slots_json TEXT NOT NULL DEFAULT '[]',
                collected_context_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL,
                sender_role TEXT NOT NULL,
                sender_name TEXT NOT NULL,
                content TEXT NOT NULL,
                metadata_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS classifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL,
                category TEXT NOT NULL,
                confidence REAL NOT NULL,
                rationale TEXT NOT NULL,
                evidence_json TEXT NOT NULL DEFAULT '[]',
                previous_category TEXT,
                is_reclassification INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL,
                FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS prds (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                title TEXT NOT NULL,
                version INTEGER NOT NULL DEFAULT 1,
                status TEXT NOT NULL DEFAULT 'draft',
                content_json TEXT NOT NULL,
                approved_by TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS prd_versions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                prd_id TEXT NOT NULL,
                version INTEGER NOT NULL,
                content_json TEXT NOT NULL,
                change_summary TEXT NOT NULL,
                author_role TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (prd_id) REFERENCES prds(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS conflicts (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                prd_id TEXT,
                field_name TEXT NOT NULL,
                existing_decision TEXT NOT NULL,
                existing_source TEXT NOT NULL,
                conflicting_requirement TEXT NOT NULL,
                conflicting_source TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                resolution_note TEXT,
                resolved_by TEXT,
                created_at TEXT NOT NULL,
                resolved_at TEXT,
                FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS tickets (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                prd_id TEXT,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                ticket_type TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                assignee_role TEXT NOT NULL,
                blockers_json TEXT NOT NULL DEFAULT '[]',
                pending_approvals_json TEXT NOT NULL DEFAULT '[]',
                follow_up_notes_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS pull_requests (
                id TEXT PRIMARY KEY,
                conversation_id TEXT NOT NULL,
                branch_name TEXT NOT NULL,
                title TEXT NOT NULL,
                root_cause TEXT NOT NULL,
                target_file TEXT NOT NULL,
                diff_text TEXT NOT NULL,
                test_command TEXT NOT NULL,
                tests_passed INTEGER NOT NULL,
                test_output TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending_review',
                reviewed_by TEXT,
                created_at TEXT NOT NULL,
                FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS kb_entries (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                title TEXT NOT NULL,
                content TEXT NOT NULL,
                tags_json TEXT NOT NULL DEFAULT '[]',
                source TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 1,
                superseded_by TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL,
                message_id INTEGER,
                rating TEXT NOT NULL,
                expected_category TEXT,
                correction_note TEXT NOT NULL,
                user_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY (conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS traces (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT NOT NULL,
                turn_id TEXT NOT NULL,
                step_number INTEGER NOT NULL,
                event_type TEXT NOT NULL,
                actor_role TEXT NOT NULL,
                detail_json TEXT NOT NULL,
                latency_ms REAL NOT NULL DEFAULT 0.0,
                tokens_in INTEGER NOT NULL DEFAULT 0,
                tokens_out INTEGER NOT NULL DEFAULT 0,
                cost_usd REAL NOT NULL DEFAULT 0.0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS audit_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                conversation_id TEXT,
                actor_id TEXT NOT NULL,
                actor_role TEXT NOT NULL,
                action TEXT NOT NULL,
                resource_type TEXT NOT NULL,
                resource_id TEXT,
                status TEXT NOT NULL,
                detail_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS eval_runs (
                id TEXT PRIMARY KEY,
                run_name TEXT NOT NULL,
                total_cases INTEGER NOT NULL,
                passed_cases INTEGER NOT NULL,
                metrics_json TEXT NOT NULL,
                results_json TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            """
        )
        conn.commit()
    finally:
        conn.close()
    return path


def log_audit(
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
    """Append an immutable audit log entry."""
    conn.execute(
        """
        INSERT INTO audit_logs (conversation_id, actor_id, actor_role, action, resource_type, resource_id, status, detail_json, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            conversation_id,
            actor_id,
            actor_role,
            action,
            resource_type,
            resource_id,
            status,
            json.dumps(detail or {}),
            utc_now(),
        ),
    )


def log_trace(
    conn: sqlite3.Connection,
    conversation_id: str,
    turn_id: str,
    step_number: int,
    event_type: str,
    actor_role: str,
    detail: Dict[str, Any],
    latency_ms: float = 0.0,
    tokens_in: int = 0,
    tokens_out: int = 0,
    cost_usd: float = 0.0,
) -> None:
    """Append an observability trace event for the agent turn."""
    conn.execute(
        """
        INSERT INTO traces (conversation_id, turn_id, step_number, event_type, actor_role, detail_json, latency_ms, tokens_in, tokens_out, cost_usd, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            conversation_id,
            turn_id,
            step_number,
            event_type,
            actor_role,
            json.dumps(detail),
            latency_ms,
            tokens_in,
            tokens_out,
            cost_usd,
            utc_now(),
        ),
    )


def row_to_dict(row: Optional[sqlite3.Row]) -> Optional[Dict[str, Any]]:
    if row is None:
        return None
    return dict(row)


def rows_to_list(rows: List[sqlite3.Row]) -> List[Dict[str, Any]]:
    return [dict(r) for r in rows]
