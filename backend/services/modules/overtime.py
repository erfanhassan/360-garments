from collections import defaultdict
from typing import Any, Dict, List

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import DataCompleteness
from app.models import DailyOvertime
from services.modules.base import (
    ModuleQueryParams,
    ModuleResult,
    get_factory_settings_or_default,
    make_alert,
    missing_source_result,
    round_num,
    safe_div,
)


def calculate_overtime(db: Session, params: ModuleQueryParams) -> ModuleResult:
    settings = get_factory_settings_or_default(db, params.factory_id)
    std_monthly_hours = float(settings.standard_monthly_hours or 208.0)
    ot_multiplier = float(settings.ot_multiplier or 2.0)

    stmt = select(DailyOvertime).where(DailyOvertime.factory_id == params.factory_id)
    if params.date_from:
        stmt = stmt.where(DailyOvertime.ot_date >= params.date_from)
    if params.date_to:
        stmt = stmt.where(DailyOvertime.ot_date <= params.date_to)
    if params.line_id:
        stmt = stmt.where(DailyOvertime.line_no == params.line_id)
    rows = db.execute(stmt).scalars().all()

    if not rows:
        return missing_source_result("overtime", ["daily_overtime"])

    total_ot_hours = 0.0
    total_ot2_amount = 0.0
    total_eot_amount = 0.0
    total_ot_amount = 0.0
    total_ot_cm_value = 0.0

    has_employee_rate_math = False
    has_ot_roi_inputs = False

    by_line: Dict[str, Dict[str, float]] = defaultdict(
        lambda: {"ot_hours": 0.0, "ot_cost_bdt": 0.0, "extra_cm_value_bdt": 0.0, "has_roi": 0.0}
    )
    by_date: Dict[str, Dict[str, float]] = defaultdict(lambda: {"ot_hours": 0.0, "ot_cost_bdt": 0.0})
    alerts: List[Dict[str, Any]] = []
    records: List[Dict[str, Any]] = []

    for r in rows:
        hours = float(r.approved_ot_hours if r.approved_ot_hours is not None else (r.ot_hours or 0.0))
        total_ot_hours += hours

        # Deterministic OT Cost calculation priority:
        # 1. ot2_amount + eot_amount when provided
        # 2. Employee-level formula: approved_ot_hours * ((basic_monthly_salary / standard_monthly_hours) * ot_multiplier)
        # 3. Direct ot_cost_bdt
        hourly_ot_rate = None
        if r.basic_monthly_salary_bdt is not None and std_monthly_hours > 0:
            has_employee_rate_math = True
            hourly_ot_rate = (float(r.basic_monthly_salary_bdt) / std_monthly_hours) * ot_multiplier

        if r.ot2_amount_bdt is not None or r.eot_amount_bdt is not None:
            ot2 = float(r.ot2_amount_bdt or 0.0)
            eot = float(r.eot_amount_bdt or 0.0)
            row_cost = ot2 + eot
            total_ot2_amount += ot2
            total_eot_amount += eot
        elif hourly_ot_rate is not None and hours > 0:
            row_cost = hours * hourly_ot_rate
        else:
            row_cost = float(r.ot_cost_bdt or 0.0)

        total_ot_amount += row_cost

        # OT ROI Check: Compare OT cost vs CM value of extra pieces produced during OT hours
        extra_cm_val = None
        if r.ot_extra_output_qty is not None and r.unit_cm_bdt is not None:
            has_ot_roi_inputs = True
            extra_cm_val = float(r.ot_extra_output_qty) * float(r.unit_cm_bdt)
            total_ot_cm_value += extra_cm_val

        line_key = r.line_no or r.section or r.department or "FACTORY"
        by_line[line_key]["ot_hours"] += hours
        by_line[line_key]["ot_cost_bdt"] += row_cost
        if extra_cm_val is not None:
            by_line[line_key]["extra_cm_value_bdt"] += extra_cm_val
            by_line[line_key]["has_roi"] = 1.0

        if r.ot_date:
            dkey = r.ot_date.isoformat()
            by_date[dkey]["ot_hours"] += hours
            by_date[dkey]["ot_cost_bdt"] += row_cost

        records.append(
            {
                "id": r.id,
                "ot_date": r.ot_date.isoformat() if r.ot_date else None,
                "department": r.department,
                "section": r.section,
                "line_no": r.line_no,
                "employee_count": r.employee_count,
                "ot_hours": round_num(hours),
                "hourly_ot_rate_bdt": round_num(hourly_ot_rate),
                "ot2_amount_bdt": r.ot2_amount_bdt,
                "eot_amount_bdt": r.eot_amount_bdt,
                "total_ot_amount_bdt": round_num(row_cost),
                "ot_extra_output_qty": r.ot_extra_output_qty,
                "extra_cm_value_bdt": round_num(extra_cm_val),
            }
        )

    line_series: List[Dict[str, Any]] = []
    for ln, d in sorted(by_line.items()):
        roi_ratio = None
        net_roi = None
        below_breakeven = False
        if d["has_roi"] > 0:
            net_roi = round_num(d["extra_cm_value_bdt"] - d["ot_cost_bdt"])
            roi_ratio = safe_div(d["extra_cm_value_bdt"], d["ot_cost_bdt"], digits=2)
            if d["extra_cm_value_bdt"] < d["ot_cost_bdt"]:
                below_breakeven = True
                alerts.append(
                    make_alert(
                        code="OT_BELOW_BREAKEVEN",
                        severity="HIGH",
                        message=(
                            f"Line {ln} OT cost ({round_num(d['ot_cost_bdt'])} BDT) exceeds "
                            f"OT extra CM value ({round_num(d['extra_cm_value_bdt'])} BDT)."
                        ),
                        entity=ln,
                        value=round_num(d["extra_cm_value_bdt"]),
                        threshold=round_num(d["ot_cost_bdt"]),
                    )
                )
        line_series.append(
            {
                "line_no": ln,
                "ot_hours": round_num(d["ot_hours"]),
                "ot_cost_bdt": round_num(d["ot_cost_bdt"]),
                "extra_cm_value_bdt": round_num(d["extra_cm_value_bdt"]) if d["has_roi"] > 0 else None,
                "net_roi_bdt": net_roi,
                "roi_ratio": roi_ratio,
                "below_breakeven": below_breakeven,
            }
        )

    missing_fields: List[str] = []
    if not has_ot_roi_inputs:
        missing_fields.append("ot_extra_output_qty_or_unit_cm_bdt")

    return ModuleResult(
        module_slug="overtime",
        status=DataCompleteness.FULL.value if not missing_fields else DataCompleteness.PARTIAL.value,
        missing_fields=missing_fields,
        kpis={
            "total_ot_hours": round_num(total_ot_hours),
            "total_ot2_amount_bdt": round_num(total_ot2_amount),
            "total_eot_amount_bdt": round_num(total_eot_amount),
            "total_ot_amount_bdt": round_num(total_ot_amount),
            "total_ot_cm_value_bdt": round_num(total_ot_cm_value) if has_ot_roi_inputs else None,
            "net_ot_roi_bdt": (
                round_num(total_ot_cm_value - total_ot_amount) if has_ot_roi_inputs else None
            ),
            "ot_roi_ratio": (
                safe_div(total_ot_cm_value, total_ot_amount, digits=2) if has_ot_roi_inputs else None
            ),
            "standard_monthly_hours": std_monthly_hours,
            "ot_multiplier": ot_multiplier,
            "employee_rate_formula_used": has_employee_rate_math,
        },
        alerts=alerts,
        series={
            "by_line": line_series,
            "by_date": [
                {"date": dt, "ot_hours": round_num(v["ot_hours"]), "ot_cost_bdt": round_num(v["ot_cost_bdt"])}
                for dt, v in sorted(by_date.items())
            ],
        },
        records=records,
    )
