# Architecture & Engineering Decision Log

This log documents the key design choices considered, rejected, and implemented while building CredResolve.

---

## DL-01: Custom ReAct Tool Loop vs. Heavy Agent Orchestration Frameworks (LangGraph / CrewAI)
- **Options Considered**:
  1. LangGraph / CrewAI multi-agent framework.
  2. Lightweight, explicit ReAct + stateful SQLite orchestrator (`agent_platform/agent.py`).
- **Decision**: **Implemented Option 2** (custom ReAct loop + explicit tool schemas + SQLite persistence).
- **Reasoning**:
  - The assignment explicitly notes *"We are interested in how you solve the problem, not how many frameworks you use."*
  - Explicit control over step budgets (`MAX_AGENT_STEPS`), USD cost caps (`MAX_TURN_COST_USD`), RBAC tool checks, and trace logging makes every decision transparent and easy to modify live during evaluation.
  - Zero third-party framework lock-in and clean compatibility with Python 3.15.
- **Rejected**: LangGraph/CrewAI added abstraction overhead and obscured fine-grained trace/cost instrumentation.

---

## DL-02: Isolated Worktree Copies vs. In-Place Git Checkout for Autonomous Bug Patching
- **Options Considered**:
  1. Running `git checkout -b` and modifying `sandbox_app/` directly in the main workspace.
  2. Copying `sandbox_app/` into an ephemeral isolated directory (`data/worktrees/<branch>-<id>/`), applying the patch, computing a unified diff, and running `pytest` with `PYTHONPATH` scoped to the worktree.
- **Decision**: **Implemented Option 2**.
- **Reasoning**:
  - In-place patching mutates the live workspace, creates race conditions across concurrent requests or evaluation runs, and risks leaving broken code behind if a crash occurs before `git checkout -- .`.
  - Ephemeral worktrees guarantee that main `sandbox_app/` stays clean and reproducible while still running real `pytest` against real patched Python code and generating authentic `unified_diff` PRs.
- **Rejected**: In-place file mutation.

---

## DL-03: Dual-Mode Reasoning (External LLM Adapters + Local Reasoning Engine Fallback)
- **Options Considered**:
  1. Require a live `OPENAI_API_KEY` or `GEMINI_API_KEY` for everything.
  2. Purely mocked static string replies without tool calls.
  3. Multi-provider REST adapter (`Gemini`, `OpenAI`, `Anthropic`) paired with a stateful, tool-executing **Local Reasoning Engine** (`local-reasoning-v1`).
- **Decision**: **Implemented Option 3**.
- **Reasoning**:
  - Evaluators and CI pipelines often run without external API credentials. Pure mocks fail to demonstrate real DB queries, log inspection, or pytest verification.
  - `local-reasoning-v1` genuinely executes `search_knowledge_base`, `query_sandbox_db`, `inspect_sandbox_logs`, `read_sandbox_code`, `propose_and_test_sandbox_patch`, and `create_or_update_prd`—and acts as an automatic `failure_recovery` fallback if an external LLM request times out or hits quota limits.
- **Rejected**: External-key-only coupling and static fake responses.

---

## DL-04: SQLite Relational Store vs. In-Memory State or External Vector DB
- **Options Considered**:
  1. In-memory dictionaries / JSON files.
  2. External Postgres + Pinecone/Qdrant.
  3. Single-file SQLite (`data/platform.db`) with normalized tables for conversations, messages, classifications, PRDs, PRD versions, conflicts, tickets, PRs, KB entries, feedback, traces, audit logs, and eval runs.
- **Decision**: **Implemented Option 3**.
- **Reasoning**:
  - Zero-dependency deployability (single `uvicorn` process or Docker container) while maintaining full ACID persistence, foreign-key integrity, and auditable history across restarts.
  - Token-overlap + tag-weighted KB scoring is deterministic, explainable, and fast (<15 ms) without external embedding API latency.
- **Rejected**: In-memory state (loses workflow state on restart) and external DB cluster (unnecessary operational friction for local evaluation).

---

## DL-05: Header-Based RBAC Enforcement at Both API and Tool Layers
- **Options Considered**:
  1. UI-only role hiding (client disables buttons).
  2. Dual-layer RBAC (`rbac.py`) enforced on FastAPI endpoints AND inside `tools.py`, logging every `allowed` / `denied` attempt to `audit_logs`.
- **Decision**: **Implemented Option 2**.
- **Reasoning**:
  - UI-only checks are trivially bypassed. Enforcing RBAC at the API and tool boundaries guarantees an `ops_user` cannot merge a PR (`403`), approve a PRD (`403`), or resolve a stakeholder conflict (`403`) even via direct API calls, and creates an immutable security audit trail.

---

## DL-06: Conflict Preservation via Explicit `agreed_decisions` & `conflict_blocked` State
- **Options Considered**:
  1. Last-write-wins PRD JSON overwrite.
  2. Extracting structured `agreed_decisions` and checking incoming stakeholder requirements against opposition pairs before incrementing PRD version.
- **Decision**: **Implemented Option 2**.
- **Reasoning**:
  - Directly prevents silent requirement loss (Scenario 4). When a conflict is detected, the PRD moves to `conflict_blocked`, existing agreed decisions remain intact, and an explicit `conflicts` record requires `product_manager` or `admin` resolution (`keep_existing`, `adopt_new`, or `compromise`).
