# Known Limitations & Unresolved Problems

In line with prioritizing a reliable, verifiable end-to-end platform, the following scope boundaries and limitations are documented explicitly:

## 1. Local Reasoning Fallback vs. Arbitrary Unseen Semantics
- When no external LLM API key (`GEMINI_API_KEY`, `OPENAI_API_KEY`, or `ANTHROPIC_API_KEY`) is configured, the platform uses `local-reasoning-v1`.
- While `local-reasoning-v1` executes real tools, slot-tracking, KB lookup, and conflict detection, its natural-language understanding on completely novel phrasing relies on keyword/token-overlap signals rather than deep semantic embeddings.
- **Mitigation**: Configure `GEMINI_API_KEY` or `OPENAI_API_KEY` in `.env` for full open-ended LLM reasoning across arbitrary unseen problem statements, while retaining `local-reasoning-v1` as a zero-cost fallback.

## 2. Simulated Git Pull Requests & Production Merge Execution
- Autonomous PRs (`pull_requests` table) execute real patches and `pytest` inside isolated ephemeral worktrees (`data/worktrees/`) and produce real `unified_diff` output.
- Approving/merging a PR in the UI updates the PR status to `approved_merged` and notifies the requester, rather than pushing to a remote GitHub/GitLab repository or hot-reloading `sandbox_app/` in-place (which keeps the sandbox reproducible for repeated demonstrations).

## 3. Header-Based RBAC Authentication (No JWT/OAuth IdP)
- RBAC roles (`ops_user`, `product_manager`, `engineer`, `admin`) are enforced strictly at the API and tool layers via `X-User-Id` and `X-User-Role` headers to enable instant role-switching during evaluation.
- Production deployment would replace trusted headers with signed OIDC/JWT tokens validated against an identity provider.

## 4. Token-Overlap Retrieval vs. Dense Vector Embeddings
- `knowledge_base.py` uses normalized token overlap + Jaccard + tag weighting rather than dense vector embeddings. Synonym-heavy queries without shared keywords (e.g., *"telephony lag"* vs *"dialer slow"*) have lower recall in offline mode.

## 5. External Secrets & Third-Party Provisioning (Scenario 5)
- As demonstrated in Scenario 5 (WhatsApp delivery failure), the agent intentionally cannot provision missing runtime secrets (`WHATSAPP_WEBHOOK_SECRET`) or approve templates on Meta Business Manager—those remain blocked pending DevOps/Engineering action.

## 6. Follow-up Triggering Mode
- `followup_engine.py` runs on demand (`POST /api/followups/scan` or UI button) rather than via an always-on background cron scheduler, keeping test runs deterministic.
