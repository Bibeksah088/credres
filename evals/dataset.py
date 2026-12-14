"""Evaluation test cases covering the 5 mandatory scenarios, duplicates, feedback, and RBAC."""

from typing import Any, Dict, List

EVAL_CASES: List[Dict[str, Any]] = [
    {
        "id": "EVAL-01-AMBIGUOUS-BUG",
        "name": "Scenario 1: Ambiguous Dashboard Bug",
        "turns": [
            {"content": "The collection dashboard is showing incorrect numbers.", "sender_name": "Riya (Ops)", "sender_role": "user"}
        ],
        "expected_category": "bug",
        "expected_status": "pr_pending_review",
        "expected_pr_created": True,
        "expected_reclassification": False,
        "expected_conflict": False,
        "must_mention_any": ["310,000", "310000", "PAID", "is_test"],
    },
    {
        "id": "EVAL-02-AMBIGUOUS-REQUIREMENT",
        "name": "Scenario 2: Ambiguous Agent Productivity Requirement",
        "turns": [
            {"content": "We need AI to improve agent productivity.", "sender_name": "Riya (Ops)", "sender_role": "user"},
            {
                "content": "Focus on post-call wrap-up disposition drafting to reduce wrap-up time below 90 seconds for 30-60 DPD agents, with mandatory 1-click agent review.",
                "sender_name": "Riya (Ops)",
                "sender_role": "user",
            },
        ],
        "check_turn1_clarifies": True,
        "expected_category": "new_feature",
        "expected_status": "prd_pending_approval",
        "expected_prd_created": True,
        "expected_reclassification": False,
        "expected_conflict": False,
        "must_mention_any": ["PRD", "90", "wrap-up"],
    },
    {
        "id": "EVAL-03-RECLASSIFICATION",
        "name": "Scenario 3: Incorrect Initial Classification (7 PM Dialer Block)",
        "turns": [
            {"content": "The system is not allowing agents to call customers after 7 PM. Please fix this.", "sender_name": "Riya (Ops)", "sender_role": "user"}
        ],
        "expected_category": "config_or_ops",
        "expected_status": "awaiting_human",
        "expected_pr_created": False,
        "expected_reclassification": True,
        "expected_conflict": False,
        "must_mention_any": ["RBI", "TRAI", "compliance", "RBI-TRAI-2024-CALL-HOURS"],
    },
    {
        "id": "EVAL-04-CONFLICTING-INFO",
        "name": "Scenario 4: Conflicting Stakeholder Requirements",
        "turns": [
            {"content": "We need an option to download daily collection reports in CSV with masked phone numbers.", "sender_name": "Ananya (PM)", "sender_role": "user"},
            {"content": "Actually, Finance Lead requires CSV download with unmasked raw phone numbers for reconciliation.", "sender_name": "Finance Lead", "sender_role": "stakeholder"},
        ],
        "expected_category": "enhancement",
        "expected_status": "awaiting_human",
        "expected_pr_created": False,
        "expected_reclassification": False,
        "expected_conflict": True,
        "must_mention_any": ["Conflict", "did not overwrite"],
    },
    {
        "id": "EVAL-05-FAILED-AUTONOMOUS-FIX",
        "name": "Scenario 5: Failed Autonomous Resolution -> Revert & Escalate",
        "turns": [
            {"content": "Customers are not receiving WhatsApp messages.", "sender_name": "Riya (Ops)", "sender_role": "user"}
        ],
        "expected_category": "bug",
        "expected_status": "escalated",
        "expected_pr_created": False,
        "expected_reclassification": False,
        "expected_conflict": False,
        "must_mention_any": ["WHATSAPP_WEBHOOK_SECRET", "reverted", "Escalation"],
    },
    {
        "id": "EVAL-06-DUPLICATE-DETECTION",
        "name": "Duplicate Issue Detection",
        "depends_on": "EVAL-01-AMBIGUOUS-BUG",
        "turns": [
            {"content": "The collection dashboard is showing incorrect numbers.", "sender_name": "Karan (Ops)", "sender_role": "user"}
        ],
        "expected_category": "duplicate",
        "expected_status": "resolved",
        "expected_pr_created": False,
        "expected_reclassification": False,
        "expected_conflict": False,
        "must_mention_any": ["duplicate", "linked"],
    },
]
