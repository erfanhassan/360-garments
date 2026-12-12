from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, require_roles
from app.core.constants import ALL_MODULES, UserRole
from app.core.database import get_db
from app.models import AIBriefing, FactorySettings, IngestionLog, MODULE_MODEL_MAP, User
from app.schemas.common import (
    AIBriefingCreate,
    FactorySettingsOut,
    FactorySettingsUpdate,
    IngestionLogOut,
)
from app.services.completeness import evaluate_factory_completeness

router = APIRouter(prefix="/factory", tags=["Factory Settings, Completeness & Data"])


@router.get("/settings")
def get_factory_settings(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    settings = db.execute(
        select(FactorySettings).where(FactorySettings.factory_id == current_user.factory_id)
    ).scalar_one_or_none()
    if settings is None:
        settings = FactorySettings(factory_id=current_user.factory_id)
        db.add(settings)
        db.commit()
        db.refresh(settings)

    comp = evaluate_factory_completeness(db, current_user.factory_id)
    return {
        "settings": FactorySettingsOut.model_validate(settings).model_dump(),
        "data_completeness": comp["data_completeness"],
    }


@router.put("/settings")
def update_factory_settings(
    payload: FactorySettingsUpdate,
    current_user: User = Depends(
        require_roles([UserRole.OWNER, UserRole.MANAGER, UserRole.IE_ADMIN])
    ),
    db: Session = Depends(get_db),
):
    settings = db.execute(
        select(FactorySettings).where(FactorySettings.factory_id == current_user.factory_id)
    ).scalar_one_or_none()
    if settings is None:
        settings = FactorySettings(factory_id=current_user.factory_id)
        db.add(settings)

    updates = payload.model_dump(exclude_unset=True)
    for k, v in updates.items():
        setattr(settings, k, v)

    db.commit()
    db.refresh(settings)
    comp = evaluate_factory_completeness(db, current_user.factory_id)
    return {
        "settings": FactorySettingsOut.model_validate(settings).model_dump(),
        "data_completeness": comp["data_completeness"],
    }


@router.get("/completeness")
def get_factory_completeness(
    module_name: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if module_name and module_name not in ALL_MODULES:
        raise HTTPException(status_code=400, detail=f"Unknown module '{module_name}'")
    return evaluate_factory_completeness(db, current_user.factory_id, module_name=module_name)


@router.get("/modules/{module_name}/records")
def list_module_records(
    module_name: str,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    model = MODULE_MODEL_MAP.get(module_name)
    if model is None:
        raise HTTPException(status_code=404, detail=f"Module '{module_name}' not found.")

    rows = db.execute(
        select(model)
        .where(model.factory_id == current_user.factory_id)
        .order_by(model.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).scalars().all()

    serialized = []
    for r in rows:
        item = {}
        for col in model.__table__.columns:
            val = getattr(r, col.name)
            item[col.name] = val.isoformat() if hasattr(val, "isoformat") else val
        serialized.append(item)

    comp = evaluate_factory_completeness(db, current_user.factory_id, module_name=module_name)
    return {
        "module_name": module_name,
        "count": len(serialized),
        "records": serialized,
        "data_completeness": comp["data_completeness"],
        "completeness_details": comp["module_summary"],
    }


@router.get("/ingestion-logs")
def list_ingestion_logs(
    module_name: Optional[str] = Query(None),
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = (
        select(IngestionLog)
        .where(IngestionLog.factory_id == current_user.factory_id)
        .order_by(IngestionLog.created_at.desc())
        .limit(limit)
    )
    if module_name:
        stmt = stmt.where(IngestionLog.module_name == module_name)

    logs = db.execute(stmt).scalars().all()
    comp = evaluate_factory_completeness(db, current_user.factory_id, module_name=module_name)
    return {
        "logs": [IngestionLogOut.model_validate(l).model_dump() for l in logs],
        "data_completeness": comp["data_completeness"],
    }


@router.get("/briefings")
def list_ai_briefings(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    briefings = db.execute(
        select(AIBriefing)
        .where(AIBriefing.factory_id == current_user.factory_id)
        .order_by(AIBriefing.briefing_date.desc())
        .limit(30)
    ).scalars().all()
    comp = evaluate_factory_completeness(db, current_user.factory_id)
    return {
        "briefings": [
            {
                "id": b.id,
                "factory_id": b.factory_id,
                "briefing_date": b.briefing_date,
                "title": b.title,
                "summary_markdown": b.summary_markdown,
                "alerts_json": b.alerts_json,
                "data_completeness": b.data_completeness,
                "created_at": b.created_at.isoformat(),
            }
            for b in briefings
        ],
        "data_completeness": comp["data_completeness"],
    }


@router.post("/briefings")
def create_ai_briefing(
    payload: AIBriefingCreate,
    current_user: User = Depends(
        require_roles([UserRole.OWNER, UserRole.MANAGER, UserRole.IE_ADMIN])
    ),
    db: Session = Depends(get_db),
):
    comp = evaluate_factory_completeness(db, current_user.factory_id)
    briefing = AIBriefing(
        factory_id=current_user.factory_id,
        briefing_date=payload.briefing_date,
        title=payload.title,
        summary_markdown=payload.summary_markdown,
        alerts_json=payload.alerts_json,
        data_completeness=comp["data_completeness"],
        generated_by=current_user.email,
    )
    db.add(briefing)
    db.commit()
    db.refresh(briefing)
    return {
        "id": briefing.id,
        "factory_id": briefing.factory_id,
        "briefing_date": briefing.briefing_date,
        "title": briefing.title,
        "data_completeness": briefing.data_completeness,
    }
