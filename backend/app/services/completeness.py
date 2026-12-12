from typing import Any, Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.constants import ALL_MODULES, DataCompleteness
from app.models import DataConnection, IngestionLog, MODULE_MODEL_MAP


def evaluate_module_completeness(
    db: Session, factory_id: str, module_name: str
) -> Dict[str, Any]:
    """
    Determine data_completeness (FULL, PARTIAL, MISSING_SOURCE) for a single module
    scoped strictly to factory_id.
    """
    model = MODULE_MODEL_MAP.get(module_name)
    if model is None:
        return {
            "module_name": module_name,
            "status": DataCompleteness.MISSING_SOURCE.value,
            "row_count": 0,
            "active_connections": 0,
            "channels": [],
            "last_ingested_at": None,
        }

    row_count = db.execute(
        select(func.count()).select_from(model).where(model.factory_id == factory_id)
    ).scalar_one()

    conns = db.execute(
        select(DataConnection).where(
            DataConnection.factory_id == factory_id,
            DataConnection.is_active.is_(True),
            (DataConnection.module_name == module_name) | (DataConnection.module_name.is_(None)),
        )
    ).scalars().all()

    last_log = db.execute(
        select(IngestionLog)
        .where(
            IngestionLog.factory_id == factory_id,
            IngestionLog.module_name == module_name,
        )
        .order_by(IngestionLog.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()

    channels = sorted(
        list(
            {
                c.connector_type
                for c in conns
                if c.module_name == module_name
            }
            | ({last_log.connector_type} if last_log else set())
        )
    )

    if row_count == 0 and not channels:
        status = DataCompleteness.MISSING_SOURCE.value
    elif row_count == 0:
        status = DataCompleteness.PARTIAL.value
    elif last_log and last_log.status in {"PARTIAL", "FAILED"}:
        status = DataCompleteness.PARTIAL.value
    else:
        status = DataCompleteness.FULL.value

    return {
        "module_name": module_name,
        "status": status,
        "row_count": int(row_count),
        "active_connections": len([c for c in conns if c.module_name == module_name]),
        "channels": channels,
        "last_ingested_at": last_log.completed_at.isoformat() if last_log and last_log.completed_at else None,
    }


def evaluate_factory_completeness(
    db: Session, factory_id: str, module_name: Optional[str] = None
) -> Dict[str, Any]:
    """
    Evaluate overall factory data_completeness (FULL, PARTIAL, MISSING_SOURCE)
    or single-module completeness when module_name is specified.
    """
    if module_name:
        mod_info = evaluate_module_completeness(db, factory_id, module_name)
        return {
            "data_completeness": mod_info["status"],
            "module_summary": mod_info,
        }

    modules_report: List[Dict[str, Any]] = [
        evaluate_module_completeness(db, factory_id, m) for m in ALL_MODULES
    ]
    full_count = sum(1 for m in modules_report if m["status"] == DataCompleteness.FULL.value)
    partial_count = sum(1 for m in modules_report if m["status"] == DataCompleteness.PARTIAL.value)
    missing_count = sum(1 for m in modules_report if m["status"] == DataCompleteness.MISSING_SOURCE.value)

    if full_count == len(ALL_MODULES):
        overall = DataCompleteness.FULL.value
    elif full_count == 0 and partial_count == 0:
        overall = DataCompleteness.MISSING_SOURCE.value
    else:
        overall = DataCompleteness.PARTIAL.value

    return {
        "data_completeness": overall,
        "total_modules": len(ALL_MODULES),
        "full_modules": full_count,
        "partial_modules": partial_count,
        "missing_modules": missing_count,
        "modules": modules_report,
    }
