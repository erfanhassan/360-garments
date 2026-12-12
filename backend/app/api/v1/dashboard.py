from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.models import User
from services.modules import (
    ALL_MODULE_SLUGS,
    ModuleQueryParams,
    calculate_dashboard_overview,
    run_module,
)

router = APIRouter(tags=["Deterministic Executive Dashboard & 11 Modules"])


def _resolve_tenant_factory_id(
    requested_factory_id: Optional[str], current_user: User
) -> str:
    if requested_factory_id and requested_factory_id != current_user.factory_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cross-tenant access denied: factory_id does not match authenticated tenant.",
        )
    return current_user.factory_id


@router.get("/dashboard/overview")
def get_dashboard_overview(
    factory_id: Optional[str] = Query(None, description="Tenant factory_id (must match auth token)"),
    date_from: Optional[date] = Query(None, description="Start date YYYY-MM-DD"),
    date_to: Optional[date] = Query(None, description="End date YYYY-MM-DD"),
    buyer: Optional[str] = Query(None),
    style_id: Optional[str] = Query(None),
    line_id: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    resolved_fid = _resolve_tenant_factory_id(factory_id, current_user)
    params = ModuleQueryParams(
        factory_id=resolved_fid,
        date_from=date_from,
        date_to=date_to,
        buyer=buyer,
        style_id=style_id,
        line_id=line_id,
    )
    return calculate_dashboard_overview(db, params)


@router.get("/modules/{module_slug}")
def get_module_analytics(
    module_slug: str,
    factory_id: Optional[str] = Query(None, description="Tenant factory_id (must match auth token)"),
    date_from: Optional[date] = Query(None, description="Start date YYYY-MM-DD"),
    date_to: Optional[date] = Query(None, description="End date YYYY-MM-DD"),
    buyer: Optional[str] = Query(None),
    style_id: Optional[str] = Query(None),
    line_id: Optional[str] = Query(None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if module_slug not in ALL_MODULE_SLUGS:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Unknown module_slug '{module_slug}'. Valid modules: {ALL_MODULE_SLUGS}",
        )
    resolved_fid = _resolve_tenant_factory_id(factory_id, current_user)
    params = ModuleQueryParams(
        factory_id=resolved_fid,
        date_from=date_from,
        date_to=date_to,
        buyer=buyer,
        style_id=style_id,
        line_id=line_id,
    )
    return run_module(db, module_slug, params).to_dict()
