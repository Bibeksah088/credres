"""Business and compliance configuration for the sandbox Collections SaaS application."""

from pathlib import Path

SANDBOX_ROOT = Path(__file__).resolve().parent
DEFAULT_DB_PATH = SANDBOX_ROOT / "data" / "sandbox.db"
LOG_FILE_PATH = SANDBOX_ROOT / "logs" / "app.log"

# RBI / TRAI Fair Practices Code: Outbound customer calling window (local IST hours)
CALLING_WINDOW_START_HOUR = 8   # 08:00 IST
CALLING_WINDOW_END_HOUR = 19    # 19:00 IST (7:00 PM)
COMPLIANCE_POLICY_ID = "RBI-TRAI-2024-CALL-HOURS"
ALLOW_INBOUND_CALLBACK_AFTER_HOURS = False

# WhatsApp Gateway Settings
WHATSAPP_ACTIVE_TEMPLATE = "WA_TMPL_REMINDER_V1"  # Note: V1 deprecated by Meta; V2 pending webhook secret
WHATSAPP_RATE_LIMIT_PER_MIN = 30

# Reporting Settings
REPORT_DEFAULT_MASK_PII = True
REPORT_SUPPORTED_FORMATS = ["json", "csv"]
