from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models import User
from services.ai import (
    answer_dashboard_question,
    explain_alert,
    generate_executive_briefing,
    summary_sanitizer,
)
from services.modules import ALL_MODULE_SLUGS, ModuleQueryParams

router = APIRouter(prefix="/ai", tags=["AI Reasoning Layer (Two-Layer Hybrid)"])


def _resolve_factory_id(requested_factory_id: Optional[str], current_user: User) -> str:
    if requested_factory_id and requested_factory_id != current_user.factory_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-tenant AI access denied: factory_id does not match authenticated tenant.",
        )
    return current_user.factory_id


class ComparePeriodInput(BaseModel):
    period_a_from: date
    period_a_to: date
    period_b_from: date
    period_b_to: date
    module_slug: Optional[str] = "production"


class AIChatRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=2000)
    factory_id: Optional[str] = None
    date_from: Optional[date] = None
    date_to: Optional[date] = None
    buyer: Optional[str] = None
    style_id: Optional[str] = None
    line_id: Optional[str] = None
    compare_range: Optional[ComparePeriodInput] = None


class ExplainAlertRequest(BaseModel):
    alert_code: str = Field(..., min_length=2, max_length=100)
    module_slug: str
    entity: Optional[str] = None
    alert_message: Optional[str] = None
    factory_id: Optional[str] = None
    date_from: Optional[date] = None
    date_to: Optional[date] = None
    buyer: Optional[str] = None
    style_id: Optional[str] = None
    line_id: Optional[str] = None


@router.get("/context-preview")
def get_sanitized_executive_context(
    factory_id: Optional[str] = Query(None),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Inspect the exact PII-free Executive Context JSON fed to the LLM layer."""
    fid = _resolve_factory_id(factory_id, current_user)
    params = ModuleQueryParams(factory_id=fid, date_from=date_from, date_to=date_to)
    ctx = summary_sanitizer.build_executive_context(db, params)
    return {
        "executive_context": ctx,
        "data_completeness": ctx["overall_status"],
    }


@router.get("/briefing")
def get_executive_briefing(
    period: str = Query("morning", pattern="^(morning|evening)$"),
    factory_id: Optional[str] = Query(None),
    date_from: Optional[date] = Query(None),
    date_to: Optional[date] = Query(None),
    save: bool = Query(True),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Auto Morning & Evening Executive Briefings with 1-click Copy/Send Email format."""
    fid = _resolve_factory_id(factory_id, current_user)
    params = ModuleQueryParams(factory_id=fid, date_from=date_from, date_to=date_to)
    return generate_executive_briefing(
        db=db,
        params=params,
        period=period,
        save_to_db=save,
        generated_by=current_user.email,
    )


@router.post("/chat")
def ask_your_dashboard(
    payload: AIChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """
    Interactive 'Ask Your Dashboard' Chat restricted strictly to 4 read-only summary tools:
    get_overview_summary, get_module_details, get_alerts, compare_periods.
    """
    fid = _resolve_factory_id(payload.factory_id, current_user)
    params = ModuleQueryParams(
        factory_id=fid,
        date_from=payload.date_from,
        date_to=payload.date_to,
        buyer=payload.buyer,
        style_id=payload.style_id,
        line_id=payload.line_id,
    )
    return answer_dashboard_question(
        db=db,
        params=params,
        question=payload.question,
        compare_range=payload.compare_range.model_dump() if payload.compare_range else None,
    )


@router.post("/explain-alert")
def explain_exception_alert(
    payload: ExplainAlertRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Smart Exception Narratives correlating Layer 1 alerts across modules."""
    if payload.module_slug not in ALL_MODULE_SLUGS:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid module_slug '{payload.module_slug}'. Valid: {ALL_MODULE_SLUGS}",
        )
    fid = _resolve_factory_id(payload.factory_id, current_user)
    params = ModuleQueryParams(
        factory_id=fid,
        date_from=payload.date_from,
        date_to=payload.date_to,
        buyer=payload.buyer,
        style_id=payload.style_id,
        line_id=payload.line_id,
    )
    return explain_alert(
        db=db,
        params=params,
        alert_code=payload.alert_code,
        module_slug=payload.module_slug,
        entity=payload.entity,
        alert_message=payload.alert_message,
    )
