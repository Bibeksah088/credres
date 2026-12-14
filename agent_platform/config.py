"""Platform configuration, paths, and model cost/latency guardrails."""

import os
from pathlib import Path
from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")

DATA_DIR = Path(os.getenv("PLATFORM_DATA_DIR", str(ROOT_DIR / "data")))
PLATFORM_DB_PATH = Path(os.getenv("PLATFORM_DB_PATH", str(DATA_DIR / "platform.db")))
SANDBOX_ROOT = ROOT_DIR / "sandbox_app"
SANDBOX_DB_PATH = Path(os.getenv("SANDBOX_DB_PATH", str(SANDBOX_ROOT / "data" / "sandbox.db")))
WORKTREES_DIR = DATA_DIR / "worktrees"

LLM_PROVIDER = os.getenv("LLM_PROVIDER", "auto").lower()
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
ANTHROPIC_MODEL = os.getenv("ANTHROPIC_MODEL", "claude-3-5-sonnet-latest")

MAX_AGENT_STEPS = int(os.getenv("MAX_AGENT_STEPS", "8"))
MAX_TURN_COST_USD = float(os.getenv("MAX_TURN_COST_USD", "0.25"))
ALLOW_AUTONOMOUS_PR = os.getenv("ALLOW_AUTONOMOUS_PR", "true").lower() == "true"

# Approximate USD cost per 1M tokens (input, output) for cost awareness telemetry
MODEL_COSTS_PER_1M = {
    "gemini-2.5-flash": (0.15, 0.60),
    "gpt-4o-mini": (0.15, 0.60),
    "claude-3-5-sonnet-latest": (3.00, 15.00),
    "local-reasoning-v1": (0.0, 0.0),
}
