"""FastAPI router for the sandbox Collections & Dialer SaaS microservice."""

from fastapi import APIRouter, HTTPException, Query

from sandbox_app.db import init_sandbox_db
from sandbox_app.services.dashboard import get_collection_summary
from sandbox_app.services.dialer import ComplianceWindowError, initiate_call
from sandbox_app.services.reports import export_daily_report
from sandbox_app.services.whatsapp import send_whatsapp_reminder

sandbox_router = APIRouter(prefix="/sandbox", tags=["sandbox-app"])


@sandbox_router.on_event("startup")
def _startup() -> None:
    init_sandbox_db()


@sandbox_router.get("/dashboard/summary")
def dashboard_summary(date: str = Query(default="2026-12-14")):
    return get_collection_summary(date)


@sandbox_router.post("/dialer/call")
def dialer_call(agent_id: str, borrower_id: str, local_hour: int | None = None):
    try:
        return initiate_call(agent_id=agent_id, borrower_id=borrower_id, local_hour=local_hour)
    except ComplianceWindowError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@sandbox_router.post("/whatsapp/send")
def whatsapp_send(borrower_id: str, phone: str, amount: float):
    try:
        return send_whatsapp_reminder(borrower_id=borrower_id, raw_phone=phone, amount=amount)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@sandbox_router.get("/reports/export")
def reports_export(date: str = "2026-12-14", fmt: str = "json", mask_pii: bool = True):
    try:
        return export_daily_report(target_date=date, fmt=fmt, mask_pii=mask_pii)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
