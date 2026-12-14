# Architecture & Design Documentation

## 1. System Overview

**CredResolve** is an Autonomous AI Product & Engineering Agent platform designed for a Lending & Collections SaaS organisation. Instead of acting as a thin LLM-to-ticket wrapper, the platform takes end-to-end ownership of natural-language requests:

1. **Intelligent Requirement Gathering**: Tracks `collected_context` and `missing_slots` per conversation across turns, grounds questions in live system data, challenges vague requests, and avoids redundant questions.
2. **Dynamic Classification & Reclassification**: Classifies requests into `bug`, `new_feature`, `enhancement`, `config_or_ops`, or `duplicate` with confidence, rationale, and evidence—and reclassifies when investigation contradicts initial user framing (e.g., Scenario 3).
3. **Autonomous Bug Resolution in Isolated Worktrees**: Investigates logs, SQLite DBs, APIs, and source code; reproduces failures via `pytest`; patches code inside an isolated temporary worktree (`data/worktrees/`); runs regression tests; and opens a human-reviewed Pull Request (`pending_review`) without ever mutating main/production code directly.
4. **Safe Failure Recovery & Escalation**: If an autonomous patch fails `pytest` (e.g., Scenario 5 due to missing external secrets/Meta approvals), the agent revisits assumptions, discards the broken patch, and escalates to Engineering with complete logs, diffs, and test traces.
5. **Product Management, PRD Evolution & Conflict Preservation**: Produces versioned, implementation-ready PRDs and detects contradictions against `agreed_decisions` (`conflict_blocked`) without silently overwriting prior stakeholder commitments.
6. **Ownership, Follow-ups, RBAC & Continuous Learning**: Enforces Role-Based Access Control (`ops_user`, `product_manager`, `engineer`, `admin`), records immutable audit logs, tracks pending approvals/blockers, validates post-fix outcomes (reopening on regression), and feeds human corrections back into the Knowledge Base.

---

## 2. High-Level Architecture

```
+-------------------------------------------------------------------+
|                     React + Vite SPA (frontend/)                  |
|  Workspace Chat | Stakeholder Mode | PRD/Conflict/PR Inspector    |
|  KB Explorer    | AI Evals & Cost  | Sandbox App Telemetry        |
+---------------------------------+---------------------------------+
                                  | HTTP + RBAC Headers (X-User-Id, X-User-Role)
                                  v
+-------------------------------------------------------------------+
|                   FastAPI Backend (agent_platform/main.py)        |
|  RBAC Guard (rbac.py) -> Audit Logger -> Follow-up Engine         |
+---------------------------------+---------------------------------+
                                  |
                                  v
+-------------------------------------------------------------------+
|               Autonomous Agent Loop (agent_platform/agent.py)     |
|  LLM Adapter (Gemini / OpenAI / Anthropic) + Local Reasoning Core |
|  Latency & Cost Guardrails | Failure Recovery Fallback            |
+----------------+----------------------------------+---------------+
                 |                                  |
                 v                                  v
+---------------------------------+  +------------------------------+
| Authorised Tool Registry        |  | Persistent Store (SQLite)    |
| (agent_platform/tools.py)       |  | conversations, messages,     |
| - search_knowledge_base         |  | classifications, prds,       |
| - check_duplicate_issues        |  | prd_versions, conflicts,     |
| - inspect_sandbox_logs          |  | tickets, pull_requests,      |
| - query_sandbox_db (SELECT only)|  | kb_entries, feedback,        |
| - read_sandbox_code (jailed)    |  | traces, audit_logs, evals    |
| - call_sandbox_api              |  +------------------------------+
| - run_sandbox_tests (pytest)    |
| - propose_and_test_sandbox_patch|
| - create_or_update_prd          |
| - escalate_issue                |
+----------------+----------------+
                 |
                 v
+-------------------------------------------------------------------+
|         Sandbox SaaS Microservice (sandbox_app/)                  |
|  services/dashboard.py | services/dialer.py | services/whatsapp.py|
|  services/reports.py   | logs/app.log       | tests/test_*.py     |
+-------------------------------------------------------------------+
```

---

## 3. Core Subsystems

### 3.1 Multi-Provider LLM + Local Reasoning Resilience (`llm_client.py`, `agent.py`)
- Supports **Gemini** (`gemini-2.5-flash`), **OpenAI** (`gpt-4o-mini`), and **Anthropic** (`claude-3-5-sonnet-latest`) via `httpx` with strict JSON action schemas (`call_tool` vs `respond`).
- Tracks per-step `tokens_in`, `tokens_out`, `latency_ms`, and `cost_usd` against `MAX_AGENT_STEPS` (8) and `MAX_TURN_COST_USD` (\$0.25).
- Includes a deterministic, tool-backed **Local Reasoning Engine (`local-reasoning-v1`)** that runs real tools and branches on live observations. If no external API key is configured—or if an external LLM call errors out—the platform logs a `failure_recovery` trace and falls back seamlessly without failing the user request.

### 3.2 Sandbox Isolation & Patch Safety (`tools.py`)
- `query_sandbox_db`: Regex-enforces `SELECT`/`WITH` queries only and rejects DDL/DML keywords (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `PRAGMA`, `ATTACH`).
- `read_sandbox_code`: Canonicalizes paths via `.resolve()` and verifies confinement under `SANDBOX_ROOT`.
- `propose_and_test_sandbox_patch`: Copies `sandbox_app` into an isolated ephemeral directory under `data/worktrees/`, applies the patch, generates a unified diff (`difflib`), and executes `pytest` with `PYTHONPATH` pointed at the isolated worktree. Only passing patches produce a `PullRequest` (`pending_review`); failing patches are discarded (`reverted=True`) and escalated.

### 3.3 PRD Evolution & Conflict Detection (`tools.py`)
- Each PRD stores structured fields (`problem_statement`, `affected_users`, `alternatives_explored`, `edge_cases`, `acceptance_criteria`, `success_metrics`, `agreed_decisions`) and immutable snapshots in `prd_versions`.
- Incoming stakeholder messages are checked against `agreed_decisions` across semantic opposition pairs (e.g., PII masking vs. unmasked, PDF-only vs. CSV, compliance cutoff vs. bypass). Any contradiction locks the PRD (`conflict_blocked`) and opens a formal `conflicts` record requiring `product_manager` or `admin` resolution.

### 3.4 Role-Based Access Control & Auditability (`rbac.py`, `database.py`)
Four roles (`ops_user`, `product_manager`, `engineer`, `admin`) govern both API endpoints and agent tools:
- `ops_user` can report issues, clarify requirements, view workspaces, and submit feedback—but receives `403 Forbidden` if attempting to merge PRs, approve PRDs, or resolve conflicts.
- `product_manager` approves PRDs, resolves stakeholder conflicts, triggers follow-ups, and validates/reopens issues.
- `engineer` approves/rejects autonomous PRs and updates engineering tickets.
- `admin` holds full access including AI evaluation execution.
Every allowed and denied action is written to `audit_logs`.

### 3.5 Knowledge Base & Continuous Learning (`knowledge_base.py`, `seed.py`)
- Combines token-overlap + tag-weighted scoring across resolved bugs, product docs, historical PRDs, organisational rules (`RULE-COMP-001`, `RULE-SEC-001`, `RULE-OPS-001`), and human feedback corrections (`feedback_correction`).
- Explicitly models outdated/superseded documents (`is_active=0`, `superseded_by="RULE-COMP-001"` on `DOC-OLD-001`) so legacy SOPs do not override active compliance policies.
