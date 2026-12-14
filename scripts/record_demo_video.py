"""Record an automated Playwright browser demonstration video of all 5 scenarios."""

import shutil
import subprocess
import sys
import time
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
ARTIFACTS = ROOT / "demo_artifacts"
VIDEO_TMP = ARTIFACTS / "video_tmp"


def wait_for_server(url: str, timeout: float = 20.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = httpx.get(url, timeout=1.5)
            if r.status_code == 200:
                return
        except Exception:
            pass
        time.sleep(0.4)
    raise RuntimeError("Server did not start in time")


def main() -> None:
    import os

    ARTIFACTS.mkdir(parents=True, exist_ok=True)
    shutil.rmtree(VIDEO_TMP, ignore_errors=True)
    VIDEO_TMP.mkdir(parents=True, exist_ok=True)
    demo_data_dir = ARTIFACTS / "demo_db"
    shutil.rmtree(demo_data_dir, ignore_errors=True)
    demo_data_dir.mkdir(parents=True, exist_ok=True)

    env = os.environ.copy()
    env["PLATFORM_DATA_DIR"] = str(demo_data_dir)
    env["PLATFORM_DB_PATH"] = str(demo_data_dir / "platform.db")

    server = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "agent_platform.main:app", "--host", "127.0.0.1", "--port", "8011"],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        wait_for_server("http://127.0.0.1:8011/api/health")

        with sync_playwright() as p:
            browser = p.chromium.launch(channel="chrome", headless=True)
            context = browser.new_context(
                viewport={"width": 1440, "height": 900},
                record_video_dir=str(VIDEO_TMP),
                record_video_size={"width": 1440, "height": 900},
            )
            page = context.new_page()
            page.goto("http://127.0.0.1:8011", wait_until="networkidle")
            page.wait_for_timeout(1200)

            # Scenario 1: Ambiguous Bug -> PRs & Diffs -> Engineer Approve
            page.get_by_role("button", name="S1: Dashboard Bug").click()
            page.wait_for_timeout(1800)
            page.get_by_role("button", name="PRs & Diffs").click()
            page.wait_for_timeout(1200)
            page.locator("header select").select_option("USR-ENG")
            page.wait_for_timeout(600)
            page.get_by_role("button", name="Approve & Merge (Engineer)").click()
            page.wait_for_timeout(1000)

            # Scenario 2: Ambiguous Requirement -> Clarify -> PM Approve PRD
            page.get_by_role("button", name="S2: Ambiguous Req").click()
            page.wait_for_timeout(1200)
            page.get_by_placeholder("Reply with clarifications or stakeholder input...").fill(
                "Target post-call wrap-up disposition drafting to reduce wrap-up below 90 seconds for 30-60 DPD agents with 1-click review."
            )
            page.get_by_role("button", name="Send").click()
            page.wait_for_timeout(1200)
            page.get_by_role("button", name="PRD & Conflicts").click()
            page.wait_for_timeout(1000)
            page.locator("header select").select_option("USR-PM")
            page.wait_for_timeout(500)
            page.get_by_role("button", name="Approve PRD (PM/Admin)").click()
            page.wait_for_timeout(1000)

            # Scenario 3: Incorrect Initial Classification -> Traces
            page.get_by_role("button", name="S3: 7 PM Reclassify").click()
            page.wait_for_timeout(1500)
            page.get_by_role("button", name="Traces & Cost").click()
            page.wait_for_timeout(1200)

            # Scenario 4: Stakeholder Conflict -> Resolve Compromise
            page.get_by_role("button", name="S4: Report Conflict").click()
            page.wait_for_timeout(1200)
            page.locator("form select").select_option("stakeholder")
            page.get_by_placeholder("Reply with clarifications or stakeholder input...").fill(
                "Actually, Finance Lead requires unmasked raw phone numbers in CSV export."
            )
            page.get_by_role("button", name="Send").click()
            page.wait_for_timeout(1200)
            page.get_by_role("button", name="PRD & Conflicts").click()
            page.wait_for_timeout(1000)
            page.get_by_role("button", name="Compromise (RBAC Gate)").click()
            page.wait_for_timeout(1000)

            # Scenario 5: Failed Autonomous Fix -> Escalation
            page.get_by_role("button", name="S5: Failed Auto-Fix").click()
            page.wait_for_timeout(1800)
            page.get_by_role("button", name="Tickets & Follow-ups").click()
            page.wait_for_timeout(1200)

            # Knowledge Base & AI Evals tabs
            page.get_by_role("button", name="Knowledge Base").click()
            page.wait_for_timeout(1200)
            page.locator("header select").select_option("USR-ADMIN")
            page.get_by_role("button", name="AI Evals & Quality").click()
            page.wait_for_timeout(600)
            page.get_by_role("button", name="Run Evaluation Suite (Admin)").click()
            page.wait_for_timeout(4500)

            video_path = page.video.path()
            context.close()
            browser.close()

            final_video = ARTIFACTS / "demo_walkthrough.webm"
            if final_video.exists():
                final_video.unlink()
            shutil.move(str(video_path), str(final_video))
            shutil.rmtree(VIDEO_TMP, ignore_errors=True)
            print(f"Recorded demo walkthrough video to {final_video}")
    finally:
        server.terminate()
        server.wait(timeout=10)
        shutil.rmtree(demo_data_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
