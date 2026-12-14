# CredResolve — Autonomous AI Product & Engineering Agent

An AI-native platform that takes natural-language operational issues and product requests through dynamic requirement gathering, intelligent classification (and reclassification), autonomous sandbox bug investigation and PR creation, structured PRD management with conflict preservation, RBAC governance, ownership follow-ups, continuous learning, and automated AI evaluation.

---

## Key Capabilities

- **Intelligent Requirement Gathering**: Context-aware multi-turn discovery (`collected_context` / `missing_slots`) grounded in live database telemetry—never a rigid questionnaire, never redundant questions.
- **Intelligent Classification & Reclassification**: Classifies into `bug`, `new_feature`, `enhancement`, `config_or_ops`, or `duplicate`, explains evidence, and reclassifies dynamically when investigation contradicts initial framing.
- **Autonomous Bug Resolution (Isolated Worktree)**: Inspects JSONL logs, queries SQLite (read-only), reads sandbox source code, reproduces failures via `pytest`, patches code in an isolated ephemeral worktree, verifies regression tests pass, and opens a human-reviewed PR (`pending_review`).
- **Safe Failure Recovery & Escalation**: When an autonomous fix fails tests (e.g., missing production secrets or external Meta template approvals), the agent revisits assumptions, discards/reverts the failed patch, and escalates with complete investigation evidence.
- **Autonomous PM & Conflict Detection**: Generates versioned, implementation-ready PRDs with alternatives, edge cases, acceptance criteria, and measurable metrics. Detects contradictory stakeholder inputs (`conflict_blocked`) without silently overwriting previously agreed decisions.
- **Ownership, Follow-ups, RBAC & Continuous Learning**: Enforces `ops_user`, `product_manager`, `engineer`, and `admin` permissions across APIs and tools; tracks pending approvals/blockers; validates post-fix outcomes (reopening on regression); and stores human corrections in the Knowledge Base.

---

## Mandatory Demonstration Scenarios

| Scenario | Trigger | Outcome Verified |
|---|---|---|
| **1. Ambiguous Bug** | *"The collection dashboard is showing incorrect numbers."* | Finds `REVERSED`/`FAILED`/`is_test` inclusion (485k vs 310k), patches `dashboard.py` in isolated worktree, passes `pytest`, opens PR for Engineer review. |
| **2. Ambiguous Requirement** | *"We need AI to improve agent productivity."* | Challenges vagueness using live `agent_metrics` (59 calls/day, 176s wrap-up), asks 3 targeted questions, then creates PRD v1 + engineering ticket. |
| **3. Incorrect Initial Classification** | *"The system is not allowing agents to call customers after 7 PM. Please fix this."* | Investigates `dialer.py`, `app.log`, and `RULE-COMP-001`, flags `DOC-OLD-001` as outdated, reclassifies `bug -> config_or_ops`, preserves compliance. |
| **4. Conflicting Information** | Stakeholder demands unmasked raw phone numbers against agreed masked PII PRD | Preserves `agreed_decisions`, creates open `Conflict` record, moves PRD to `conflict_blocked` awaiting PM/Admin resolution. |
| **5. Failed Autonomous Resolution** | *"Customers are not receiving WhatsApp messages."* | Attempts E.164 & template fixes in worktree; `pytest` fails on missing `WHATSAPP_WEBHOOK_SECRET`; reverts patches safely and escalates with full trace. |

---

## Repository Structure

- `agent_platform/` — FastAPI backend, ReAct orchestrator, RBAC, KB, tools, follow-up engine, SQLite persistence
- `sandbox_app/` — Collections & Dialer SaaS microservice (`dashboard`, `dialer`, `whatsapp`, `reports`, logs, SQLite DB, pytest suite)
- `frontend/` — React + Vite workspace UI with RBAC switcher, stakeholder mode, diff/PRD/trace/audit inspectors
- `evals/` — Automated AI evaluation harness and results (`evals/results/latest_eval.json`)
- `tests/` — Integration & scenario verification tests (`pytest tests/ -v`)
- `docs/` — [`ARCHITECTURE.md`](docs/ARCHITECTURE.md), [`DECISION_LOG.md`](docs/DECISION_LOG.md), [`LIMITATIONS.md`](docs/LIMITATIONS.md)
- `demo_artifacts/` — Generated scenario transcript (`scenarios_output.txt`) and browser walkthrough video (`demo_walkthrough.webm`)
- `SETUP.md` — Full local & Docker setup guide

---

## Quick Start

```powershell
.\.venv\Scripts\python.exe -m uvicorn agent_platform.main:app --host 127.0.0.1 --port 8000
```
Open **http://127.0.0.1:8000**. See [`SETUP.md`](SETUP.md) for installation, tests, and Docker instructions.
