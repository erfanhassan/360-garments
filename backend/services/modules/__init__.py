from typing import Any, Callable, Dict

from sqlalchemy.orm import Session

from app.core.constants import DataCompleteness
from services.modules.after_shipment import calculate_after_shipment
from services.modules.attendance import calculate_attendance
from services.modules.base import ModuleQueryParams, ModuleResult
from services.modules.gate_pass import calculate_gate_pass
from services.modules.inventory import calculate_inventory
from services.modules.monthly_shipment import calculate_monthly_shipment
from services.modules.monthly_summary import calculate_monthly_summary
from services.modules.npt import calculate_npt
from services.modules.order_value import calculate_order_value
from services.modules.overtime import calculate_overtime
from services.modules.production import calculate_production
from services.modules.samples import calculate_samples

MODULE_CALCULATORS: Dict[str, Callable[[Session, ModuleQueryParams], ModuleResult]] = {
    "npt": calculate_npt,
    "samples": calculate_samples,
    "attendance": calculate_attendance,
    "production": calculate_production,
    "monthly_summary": calculate_monthly_summary,
    "after_shipment": calculate_after_shipment,
    "monthly_shipment": calculate_monthly_shipment,
    "order_value": calculate_order_value,
    "inventory": calculate_inventory,
    "gate_pass": calculate_gate_pass,
    "overtime": calculate_overtime,
}

ALL_MODULE_SLUGS = list(MODULE_CALCULATORS.keys())


def run_module(db: Session, module_slug: str, params: ModuleQueryParams) -> ModuleResult:
    calculator = MODULE_CALCULATORS.get(module_slug)
    if calculator is None:
        raise KeyError(
            f"Unknown module slug '{module_slug}'. Valid slugs: {', '.join(ALL_MODULE_SLUGS)}"
        )
    return calculator(db, params)


def calculate_dashboard_overview(db: Session, params: ModuleQueryParams) -> Dict[str, Any]:
    """
    Execute all 11 deterministic module engines and aggregate executive overview KPIs,
    alerts, and overall data_completeness.
    """
    modules_out: Dict[str, Dict[str, Any]] = {}
    all_alerts = []
    full_count = 0
    partial_count = 0
    missing_count = 0

    for slug in ALL_MODULE_SLUGS:
        res = run_module(db, slug, params)
        d = res.to_dict()
        modules_out[slug] = {
            "status": d["status"],
            "missing_fields": d["missing_fields"],
            "kpis": d["kpis"],
            "alert_count": len(d["alerts"]),
        }
        for al in d["alerts"]:
            all_alerts.append({"module": slug, **al})

        if res.status == DataCompleteness.FULL.value:
            full_count += 1
        elif res.status == DataCompleteness.PARTIAL.value:
            partial_count += 1
        else:
            missing_count += 1

    if full_count == len(ALL_MODULE_SLUGS):
        overall = DataCompleteness.FULL.value
    elif full_count == 0 and partial_count == 0:
        overall = DataCompleteness.MISSING_SOURCE.value
    else:
        overall = DataCompleteness.PARTIAL.value

    return {
        "factory_id": params.factory_id,
        "status": overall,
        "data_completeness": overall,
        "summary": {
            "total_modules": len(ALL_MODULE_SLUGS),
            "full_modules": full_count,
            "partial_modules": partial_count,
            "missing_modules": missing_count,
            "total_alerts": len(all_alerts),
        },
        "alerts": all_alerts,
        "modules": modules_out,
    }


__all__ = [
    "ALL_MODULE_SLUGS",
    "MODULE_CALCULATORS",
    "ModuleQueryParams",
    "ModuleResult",
    "run_module",
    "calculate_dashboard_overview",
]
