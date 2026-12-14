"""SQLite database setup and deterministic seed data for the sandbox application."""

import sqlite3
from pathlib import Path
from typing import Optional

from sandbox_app.config import DEFAULT_DB_PATH


def get_connection(db_path: Optional[Path] = None) -> sqlite3.Connection:
    """Return a SQLite connection with row factory enabled."""
    path = Path(db_path or DEFAULT_DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path))
    conn.row_factory = sqlite3.Row
    return conn


def init_sandbox_db(db_path: Optional[Path] = None, reset: bool = False) -> Path:
    """Create tables and seed deterministic sample records if empty or reset=True."""
    path = Path(db_path or DEFAULT_DB_PATH)
    if reset and path.exists():
        path.unlink()

    conn = get_connection(path)
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS borrowers (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            phone TEXT NOT NULL,
            bucket TEXT NOT NULL,
            overdue_amount REAL NOT NULL,
            timezone TEXT NOT NULL DEFAULT 'Asia/Kolkata'
        );

        CREATE TABLE IF NOT EXISTS payments (
            id TEXT PRIMARY KEY,
            borrower_id TEXT NOT NULL,
            amount REAL NOT NULL,
            status TEXT NOT NULL,          -- PAID, PENDING, REVERSED, FAILED
            is_test INTEGER NOT NULL DEFAULT 0,
            collected_at TEXT NOT NULL,
            agent_id TEXT NOT NULL,
            FOREIGN KEY (borrower_id) REFERENCES borrowers(id)
        );

        CREATE TABLE IF NOT EXISTS call_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            agent_id TEXT NOT NULL,
            borrower_id TEXT NOT NULL,
            attempted_at TEXT NOT NULL,
            outcome TEXT NOT NULL,         -- CONNECTED, NO_ANSWER, BLOCKED_COMPLIANCE
            reason TEXT
        );

        CREATE TABLE IF NOT EXISTS whatsapp_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            borrower_id TEXT NOT NULL,
            phone TEXT NOT NULL,
            template_id TEXT NOT NULL,
            status TEXT NOT NULL,          -- SENT, FAILED, RETRY_EXHAUSTED
            error_code TEXT,
            error_detail TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS agent_metrics (
            agent_id TEXT PRIMARY KEY,
            agent_name TEXT NOT NULL,
            calls_per_day INTEGER NOT NULL,
            avg_wrap_up_seconds INTEGER NOT NULL,
            connect_rate REAL NOT NULL,
            promise_to_pay_rate REAL NOT NULL
        );
        """
    )

    existing = cur.execute("SELECT COUNT(*) FROM borrowers").fetchone()[0]
    if existing == 0:
        cur.executemany(
            "INSERT INTO borrowers (id, name, phone, bucket, overdue_amount, timezone) VALUES (?, ?, ?, ?, ?, ?)",
            [
                ("BR-101", "Aarav Sharma", "+919876543210", "30-60 DPD", 120000.0, "Asia/Kolkata"),
                ("BR-102", "Priya Nair", "+919811122233", "60-90 DPD", 95000.0, "Asia/Kolkata"),
                ("BR-103", "Vikram Patel", "+919822233344", "1-30 DPD", 95000.0, "Asia/Kolkata"),
                ("BR-104", "Meera Iyer", "+919833344455", "90+ DPD", 85000.0, "Asia/Kolkata"),
                ("BR-105", "Rohan Verma", "+919844455566", "30-60 DPD", 50000.0, "Asia/Kolkata"),
                ("BR-106", "NRI Test User", "+971501234567", "1-30 DPD", 40000.0, "Asia/Dubai"),
            ],
        )

        # Target date 2026-12-14:
        # Valid PAID non-test = 120000 + 95000 + 95000 = 310000 (3 payments)
        # Buggy SUM(amount) = 310000 + 85000 (REVERSED) + 50000 (FAILED) + 40000 (is_test=1) = 485000 (6 rows)
        cur.executemany(
            "INSERT INTO payments (id, borrower_id, amount, status, is_test, collected_at, agent_id) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                ("PAY-9001", "BR-101", 120000.0, "PAID", 0, "2026-12-14T09:15:00+05:30", "AG-101"),
                ("PAY-9002", "BR-102", 95000.0, "PAID", 0, "2026-12-14T11:30:00+05:30", "AG-102"),
                ("PAY-9003", "BR-103", 95000.0, "PAID", 0, "2026-12-14T12:45:00+05:30", "AG-101"),
                ("PAY-9004", "BR-104", 85000.0, "REVERSED", 0, "2026-12-14T10:05:00+05:30", "AG-103"),
                ("PAY-9005", "BR-105", 50000.0, "FAILED", 0, "2026-12-14T10:50:00+05:30", "AG-104"),
                ("PAY-9006", "BR-106", 40000.0, "PAID", 1, "2026-12-14T08:10:00+05:30", "AG-QA"),
                ("PAY-8999", "BR-101", 60000.0, "PAID", 0, "2026-12-13T16:00:00+05:30", "AG-101"),
            ],
        )

        cur.executemany(
            "INSERT INTO call_logs (agent_id, borrower_id, attempted_at, outcome, reason) VALUES (?, ?, ?, ?, ?)",
            [
                ("AG-101", "BR-101", "2026-12-14T10:00:00+05:30", "CONNECTED", None),
                ("AG-104", "BR-104", "2026-12-13T19:14:00+05:30", "BLOCKED_COMPLIANCE", "Outbound calls prohibited outside 08:00-19:00 IST (RBI-TRAI-2024-CALL-HOURS)"),
                ("AG-104", "BR-105", "2026-12-13T19:22:00+05:30", "BLOCKED_COMPLIANCE", "Outbound calls prohibited outside 08:00-19:00 IST (RBI-TRAI-2024-CALL-HOURS)"),
            ],
        )

        cur.executemany(
            "INSERT INTO whatsapp_events (borrower_id, phone, template_id, status, error_code, error_detail, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [
                ("BR-101", "+919876543210", "WA_TMPL_REMINDER_V1", "FAILED", "132001", "Template WA_TMPL_REMINDER_V1 paused/deprecated by Meta Business API", "2026-12-14T09:00:00+05:30"),
                ("BR-106", "+971501234567", "WA_TMPL_REMINDER_V1", "RETRY_EXHAUSTED", "131026", "Invalid E.164 recipient after naive 10-digit truncation: 501234567", "2026-12-14T09:05:00+05:30"),
            ],
        )

        cur.executemany(
            "INSERT INTO agent_metrics (agent_id, agent_name, calls_per_day, avg_wrap_up_seconds, connect_rate, promise_to_pay_rate) VALUES (?, ?, ?, ?, ?, ?)",
            [
                ("AG-101", "Sneha Rao", 68, 145, 0.34, 0.28),
                ("AG-102", "Karan Mehta", 62, 160, 0.31, 0.24),
                ("AG-103", "Divya Menon", 55, 190, 0.29, 0.21),
                ("AG-104", "Arjun Singh", 51, 210, 0.26, 0.19),
            ],
        )

    conn.commit()
    conn.close()
    return path
