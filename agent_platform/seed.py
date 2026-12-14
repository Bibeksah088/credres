"""Deterministic seed data for users and the organisational Knowledge Base."""

import json
import sqlite3

from agent_platform.database import utc_now


DEFAULT_USERS = [
    ("USR-OPS", "Riya Kapoor (Collections Ops)", "ops_user", "riya.ops@credresolve.local"),
    ("USR-PM", "Ananya Mehta (Product Manager)", "product_manager", "ananya.pm@credresolve.local"),
    ("USR-ENG", "Siddharth Verma (Staff Engineer)", "engineer", "siddharth.eng@credresolve.local"),
    ("USR-ADMIN", "Vikramaditya Rao (Platform Admin)", "admin", "admin@credresolve.local"),
]

DEFAULT_KB_ENTRIES = [
    {
        "id": "RULE-COMP-001",
        "kind": "business_rule",
        "title": "RBI / TRAI Outbound Calling Hours Compliance (08:00-19:00)",
        "content": (
            "Per RBI Fair Practices Code and TRAI guidelines (Policy RBI-TRAI-2024-CALL-HOURS), "
            "outbound debt collection calls are strictly prohibited before 08:00 AM and after 07:00 PM (19:00) "
            "in the borrower's local timezone. Dialer blocks after 7 PM are intentional compliance controls, not bugs. "
            "Allowed operational alternatives: scheduling callbacks for 08:00 AM next day or handling customer-initiated inbound callbacks."
        ),
        "tags": ["dialer", "7pm", "19:00", "calling", "compliance", "rbi", "trai", "after", "hours", "blocked"],
        "source": "Compliance & Legal Policy v2024.3",
        "is_active": 1,
        "superseded_by": None,
    },
    {
        "id": "DOC-OLD-001",
        "kind": "business_rule",
        "title": "[OUTDATED 2022] Legacy Dialer Hours SOP (08:00-20:00)",
        "content": "Legacy 2022 operations manual allowed calls until 8 PM (20:00). SUPERSEDED by RULE-COMP-001 (7 PM cutoff).",
        "tags": ["dialer", "8pm", "7pm", "calling", "legacy", "outdated"],
        "source": "Ops Manual v2022.1 (Deprecated)",
        "is_active": 0,
        "superseded_by": "RULE-COMP-001",
    },
    {
        "id": "RULE-SEC-001",
        "kind": "business_rule",
        "title": "PII Masking Policy for Downloadable Reports",
        "content": (
            "Borrower phone numbers and national IDs must be masked (e.g., ******3210) in all standard downloadable reports. "
            "Unmasked PII exports require explicit Compliance Officer approval and Finance/Compliance RBAC authorization."
        ),
        "tags": ["report", "reports", "download", "export", "csv", "pdf", "pii", "mask", "unmasked", "phone", "compliance"],
        "source": "InfoSec & Data Privacy Standard SEC-PII-001",
        "is_active": 1,
        "superseded_by": None,
    },
    {
        "id": "RULE-OPS-001",
        "kind": "business_rule",
        "title": "WhatsApp Template Governance & Secret Rotation",
        "content": (
            "Outbound WhatsApp payment reminders must use a Meta Business Manager approved template ID and a live "
            "WHATSAPP_WEBHOOK_SECRET injected via secrets manager. Engineering PRs cannot hardcode Meta secrets or bypass template approval."
        ),
        "tags": ["whatsapp", "messages", "meta", "template", "webhook", "secret", "notification"],
        "source": "Messaging Platform Runbook",
        "is_active": 1,
        "superseded_by": None,
    },
    {
        "id": "DOC-DASH-001",
        "kind": "product_doc",
        "title": "Collection Dashboard Service Specification",
        "content": (
            "The collection dashboard (sandbox_app/services/dashboard.py) aggregates daily settled collections from the payments table. "
            "Only settled production payments (status = 'PAID' AND is_test = 0) should count toward total_collected and payment_count."
        ),
        "tags": ["collection", "dashboard", "numbers", "mismatch", "incorrect", "payments", "reversed", "failed", "total"],
        "source": "Product Spec DASH-v2",
        "is_active": 1,
        "superseded_by": None,
    },
    {
        "id": "DOC-DIALER-001",
        "kind": "product_doc",
        "title": "Agent Dialer & Productivity Capabilities Baseline",
        "content": (
            "Current capabilities in sandbox_app: manual call initiation (dialer.py), agent_metrics tracking calls_per_day (avg 59) "
            "and avg_wrap_up_seconds (avg 176s), and basic daily report exports (reports.py). "
            "No automated call transcription, post-call disposition drafting, or propensity-based queue prioritization exists yet."
        ),
        "tags": ["agent", "productivity", "ai", "dialer", "wrap", "up", "calls", "improve", "summary", "prioritization"],
        "source": "Platform Capability Catalog",
        "is_active": 1,
        "superseded_by": None,
    },
    {
        "id": "BUG-HIST-001",
        "kind": "resolved_bug",
        "title": "Resolved Bug #412: Dashboard Reconciliation Overcount",
        "content": (
            "Previously, dashboard aggregation counted unverified rows alongside settled ledger transactions. "
            "Root-cause investigation pattern: check sandbox_app/logs/app.log for reconciliation_mismatch, query payments GROUP BY status, is_test, "
            "and verify dashboard.py WHERE filters."
        ),
        "tags": ["dashboard", "collection", "numbers", "incorrect", "reconciliation", "paid", "reversed"],
        "source": "Postmortem #412",
        "is_active": 1,
        "superseded_by": None,
    },
    {
        "id": "PRD-HIST-001",
        "kind": "historical_prd",
        "title": "Historical PRD: Agent Dialer Workflow v1",
        "content": (
            "Established mandatory post-call disposition notes within 180 seconds wrap-up SLA and compliance calling hours guardrails. "
            "Agents flagged manual note-taking as the primary bottleneck during high-volume 30-60 DPD campaigns."
        ),
        "tags": ["agent", "productivity", "dialer", "prd", "wrap", "disposition", "notes"],
        "source": "PRD Archive #108",
        "is_active": 1,
        "superseded_by": None,
    },
]


def seed_platform_data(conn: sqlite3.Connection) -> None:
    """Idempotently seed default RBAC users and Knowledge Base entries."""
    for uid, name, role, email in DEFAULT_USERS:
        conn.execute(
            "INSERT OR IGNORE INTO users (id, name, role, email) VALUES (?, ?, ?, ?)",
            (uid, name, role, email),
        )

    now = utc_now()
    for entry in DEFAULT_KB_ENTRIES:
        conn.execute(
            """
            INSERT OR IGNORE INTO kb_entries (id, kind, title, content, tags_json, source, is_active, superseded_by, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                entry["id"],
                entry["kind"],
                entry["title"],
                entry["content"],
                json.dumps(entry["tags"]),
                entry["source"],
                entry["is_active"],
                entry["superseded_by"],
                now,
            ),
        )
    conn.commit()
