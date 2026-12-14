"""Role-Based Access Control (RBAC) enforcement across tools and API actions."""

from typing import Dict, Set


ROLES = ("ops_user", "product_manager", "engineer", "admin")

ROLE_PERMISSIONS: Dict[str, Set[str]] = {
    "ops_user": {
        "create_conversation",
        "send_message",
        "view_workspace",
        "submit_feedback",
        "tool:read_only",
        "tool:propose_sandbox_pr",
        "tool:create_prd",
        "tool:create_ticket",
        "tool:escalate",
    },
    "product_manager": {
        "create_conversation",
        "send_message",
        "view_workspace",
        "submit_feedback",
        "approve_prd",
        "resolve_conflict",
        "update_ticket_status",
        "reopen_issue",
        "trigger_followup",
        "tool:read_only",
        "tool:propose_sandbox_pr",
        "tool:create_prd",
        "tool:create_ticket",
        "tool:escalate",
    },
    "engineer": {
        "create_conversation",
        "send_message",
        "view_workspace",
        "submit_feedback",
        "review_pr",
        "update_ticket_status",
        "reopen_issue",
        "trigger_followup",
        "tool:read_only",
        "tool:propose_sandbox_pr",
        "tool:create_prd",
        "tool:create_ticket",
        "tool:escalate",
    },
    "admin": {
        "create_conversation",
        "send_message",
        "view_workspace",
        "submit_feedback",
        "approve_prd",
        "resolve_conflict",
        "review_pr",
        "update_ticket_status",
        "reopen_issue",
        "trigger_followup",
        "manage_kb",
        "run_evals",
        "tool:read_only",
        "tool:propose_sandbox_pr",
        "tool:create_prd",
        "tool:create_ticket",
        "tool:escalate",
    },
}


class RBACDeniedError(PermissionError):
    """Raised when a role lacks permission for an action or tool."""


def has_permission(role: str, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(role, set())


def require_permission(role: str, permission: str) -> None:
    if not has_permission(role, permission):
        raise RBACDeniedError(
            f"Role '{role}' is not authorized to perform '{permission}'."
        )
