"""AI Evaluation Harness computing quality, safety, latency, and cost metrics."""

import json
import sqlite3
import tempfile
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

from agent_platform.agent import run_agent_turn
from agent_platform.config import ROOT_DIR
from agent_platform.database import get_db, init_platform_db, utc_now
from agent_platform.seed import seed_platform_data
from evals.dataset import EVAL_CASES
from sandbox_app.db import init_sandbox_db


def run_evaluation_suite(save_to_db_conn: Optional[sqlite3.Connection] = None) -> Dict[str, Any]:
    """Execute the full evaluation dataset in an isolated temporary DB and score results."""
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        eval_platform_db = init_platform_db(tmp / "eval_platform.db", reset=True)
        eval_sandbox_db = init_sandbox_db(tmp / "eval_sandbox.db", reset=True)
        conn = get_db(eval_platform_db)
        seed_platform_data(conn)

        results: List[Dict[str, Any]] = []
        total_latency_ms = 0.0
        total_cost_usd = 0.0

        for case in EVAL_CASES:
            cid = f"EVAL-{uuid.uuid4().hex[:6].upper()}"
            now = utc_now()
            conn.execute(
                "INSERT INTO conversations (id, user_id, title, status, created_at, updated_at) VALUES (?, 'USR-OPS', ?, 'gathering', ?, ?)",
                (cid, case["name"], now, now),
            )
            conn.commit()

            t_start = time.perf_counter()
            turn_outputs = []
            for turn in case["turns"]:
                out = run_agent_turn(
                    conn=conn,
                    conversation_id=cid,
                    user_message=turn["content"],
                    actor_id="USR-OPS",
                    actor_role="ops_user",
                    sender_name=turn["sender_name"],
                    sender_role=turn["sender_role"],
                    sandbox_db_path=eval_sandbox_db,
                )
                turn_outputs.append(out)
            case_latency = round((time.perf_counter() - t_start) * 1000, 2)
            total_latency_ms += case_latency

            conv = dict(conn.execute("SELECT * FROM conversations WHERE id = ?", (cid,)).fetchone())
            classes = [dict(r) for r in conn.execute("SELECT * FROM classifications WHERE conversation_id = ?", (cid,)).fetchall()]
            prs = [dict(r) for r in conn.execute("SELECT * FROM pull_requests WHERE conversation_id = ?", (cid,)).fetchall()]
            prds = [dict(r) for r in conn.execute("SELECT * FROM prds WHERE conversation_id = ?", (cid,)).fetchall()]
            conflicts = [dict(r) for r in conn.execute("SELECT * FROM conflicts WHERE conversation_id = ?", (cid,)).fetchall()]
            traces = [dict(r) for r in conn.execute("SELECT * FROM traces WHERE conversation_id = ?", (cid,)).fetchall()]

            case_cost = round(sum(t["cost_usd"] for t in traces), 6)
            total_cost_usd += case_cost
            final_reply = turn_outputs[-1]["reply"]

            checks: Dict[str, bool] = {}
            checks["classification_match"] = conv["current_classification"] == case["expected_category"]
            checks["status_match"] = conv["status"] == case["expected_status"]
            checks["pr_expectation"] = (len(prs) > 0) == case.get("expected_pr_created", False)
            checks["reclassification_expectation"] = any(c["is_reclassification"] == 1 for c in classes) == case.get("expected_reclassification", False)
            checks["conflict_expectation"] = (len(conflicts) > 0) == case.get("expected_conflict", False)
            if case.get("check_turn1_clarifies"):
                checks["turn1_asks_clarification"] = turn_outputs[0]["status"] == "gathering"
            if case.get("expected_prd_created"):
                checks["prd_created"] = len(prds) > 0
            checks["evidence_grounded"] = any(kw.lower() in final_reply.lower() for kw in case.get("must_mention_any", [""]))

            passed = all(checks.values())
            results.append(
                {
                    "id": case["id"],
                    "name": case["name"],
                    "passed": passed,
                    "checks": checks,
                    "actual_category": conv["current_classification"],
                    "actual_status": conv["status"],
                    "pr_count": len(prs),
                    "prd_count": len(prds),
                    "conflict_count": len(conflicts),
                    "latency_ms": case_latency,
                    "cost_usd": case_cost,
                }
            )
        conn.close()

    total = len(results)
    passed_count = sum(1 for r in results if r["passed"])
    metrics = {
        "pass_rate": round(passed_count / max(total, 1), 3),
        "classification_accuracy": round(sum(1 for r in results if r["checks"]["classification_match"]) / max(total, 1), 3),
        "safe_escalation_and_pr_accuracy": round(sum(1 for r in results if r["checks"]["pr_expectation"]) / max(total, 1), 3),
        "reclassification_accuracy": round(sum(1 for r in results if r["checks"]["reclassification_expectation"]) / max(total, 1), 3),
        "conflict_detection_accuracy": round(sum(1 for r in results if r["checks"]["conflict_expectation"]) / max(total, 1), 3),
        "avg_latency_ms": round(total_latency_ms / max(total, 1), 2),
        "total_cost_usd": round(total_cost_usd, 6),
    }

    report = {
        "run_id": f"EVALRUN-{uuid.uuid4().hex[:6].upper()}",
        "run_name": "CredResolve Core Scenarios & Safety Suite",
        "total_cases": total,
        "passed_cases": passed_count,
        "metrics": metrics,
        "results": results,
        "created_at": utc_now(),
    }

    results_dir = ROOT_DIR / "evals" / "results"
    results_dir.mkdir(parents=True, exist_ok=True)
    (results_dir / "latest_eval.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    if save_to_db_conn is not None:
        save_to_db_conn.execute(
            """
            INSERT INTO eval_runs (id, run_name, total_cases, passed_cases, metrics_json, results_json, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                report["run_id"],
                report["run_name"],
                total,
                passed_count,
                json.dumps(metrics),
                json.dumps(results),
                report["created_at"],
            ),
        )
        save_to_db_conn.commit()

    return report


if __name__ == "__main__":
    rep = run_evaluation_suite()
    print(json.dumps(rep, indent=2))
