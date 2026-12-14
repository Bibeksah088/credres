"""Run all 5 mandatory demonstration scenarios end-to-end and save a readable report."""

import json
import uuid
from pathlib import Path

from agent_platform.agent import run_agent_turn
from agent_platform.config import PLATFORM_DB_PATH, ROOT_DIR, SANDBOX_DB_PATH
from agent_platform.database import get_db, init_platform_db, utc_now
from agent_platform.seed import seed_platform_data
from evals.runner import run_evaluation_suite
from sandbox_app.db import init_sandbox_db


def main() -> None:
    init_platform_db(PLATFORM_DB_PATH, reset=True)
    init_sandbox_db(SANDBOX_DB_PATH, reset=True)
    conn = get_db(PLATFORM_DB_PATH)
    seed_platform_data(conn)

    lines = []

    def add_conv(title: str) -> str:
        cid = f"CONV-{uuid.uuid4().hex[:6].upper()}"
        now = utc_now()
        conn.execute(
            "INSERT INTO conversations (id, user_id, title, status, created_at, updated_at) VALUES (?, 'USR-OPS', ?, 'gathering', ?, ?)",
            (cid, title, now, now),
        )
        conn.commit()
        return cid

    scenarios = [
        ("Scenario 1: Ambiguous Bug", [("The collection dashboard is showing incorrect numbers.", "Riya (Ops)", "user", "USR-OPS", "ops_user")]),
        (
            "Scenario 2: Ambiguous Requirement",
            [
                ("We need AI to improve agent productivity.", "Riya (Ops)", "user", "USR-OPS", "ops_user"),
                ("Focus on post-call wrap-up disposition drafting to reduce wrap-up below 90 seconds for 30-60 DPD agents with 1-click agent confirmation.", "Riya (Ops)", "user", "USR-OPS", "ops_user"),
            ],
        ),
        ("Scenario 3: Incorrect Initial Classification", [("The system is not allowing agents to call customers after 7 PM. Please fix this.", "Riya (Ops)", "user", "USR-OPS", "ops_user")]),
        (
            "Scenario 4: Conflicting Information",
            [
                ("We need an option to download daily collection reports in CSV with masked phone numbers.", "Ananya (PM)", "user", "USR-PM", "product_manager"),
                ("Actually, Finance Lead requires CSV download with unmasked raw phone numbers for reconciliation.", "Finance Lead", "stakeholder", "USR-OPS", "ops_user"),
            ],
        ),
        ("Scenario 5: Failed Autonomous Resolution", [("Customers are not receiving WhatsApp messages.", "Riya (Ops)", "user", "USR-OPS", "ops_user")]),
    ]

    for title, turns in scenarios:
        cid = add_conv(title)
        lines.append("=" * 80)
        lines.append(f"{title} ({cid})")
        for msg, sname, srole, uid, role in turns:
            out = run_agent_turn(conn, cid, msg, uid, role, sname, srole, SANDBOX_DB_PATH)
            lines.append(f"\n[{sname}]: {msg}")
            lines.append(f"[Agent | class={out['conversation']['current_classification']} | status={out['status']}]:\n{out['reply']}")

    eval_report = run_evaluation_suite(save_to_db_conn=conn)
    lines.append("\n" + "=" * 80)
    lines.append(f"EVALUATION SUMMARY: {eval_report['passed_cases']}/{eval_report['total_cases']} PASSED")
    lines.append(json.dumps(eval_report["metrics"], indent=2))
    conn.close()

    out_dir = ROOT_DIR / "demo_artifacts"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "scenarios_output.txt"
    out_file.write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    print(f"\nSaved full demo transcript to {out_file}")


if __name__ == "__main__":
    main()
