from collections import defaultdict
from typing import Any, Dict, List

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import DataCompleteness
from app.models import (
    CommercialOrder,
    CommercialShipment,
    DailyAttendance,
    DailyNPTLog,
    DailyOvertime,
    DailyProduction,
    MonthlyNPTSummary,
)
from services.modules.base import (
    ModuleQueryParams,
    ModuleResult,
    get_factory_settings_or_default,
    make_alert,
    missing_source_result,
    round_num,
    safe_pct,
)


def _mom_delta_pct(curr: float | None, prev: float | None) -> float | None:
    if curr is None or prev is None or prev == 0:
        return None
    return round(((curr - prev) / abs(prev)) * 100.0, 2)


def calculate_monthly_summary(db: Session, params: ModuleQueryParams) -> ModuleResult:
    settings = get_factory_settings_or_default(db, params.factory_id)
    cost_per_min = float(settings.cost_per_minute_bdt or 4.5)
    eff_threshold = float(settings.efficiency_alert_pct or 45.0)

    # Fetch all contributing datasets scoped by factory_id & filters
    p_stmt = select(DailyProduction).where(DailyProduction.factory_id == params.factory_id)
    if params.date_from:
        p_stmt = p_stmt.where(DailyProduction.production_date >= params.date_from)
    if params.date_to:
        p_stmt = p_stmt.where(DailyProduction.production_date <= params.date_to)
    if params.buyer:
        p_stmt = p_stmt.where(DailyProduction.buyer == params.buyer)
    if params.style_id:
        p_stmt = p_stmt.where(DailyProduction.style_id == params.style_id)
    if params.line_id:
        p_stmt = p_stmt.where(DailyProduction.line_no == params.line_id)
    prod_rows = db.execute(p_stmt).scalars().all()

    o_stmt = select(CommercialOrder).where(CommercialOrder.factory_id == params.factory_id)
    if params.date_from:
        o_stmt = o_stmt.where(CommercialOrder.order_date >= params.date_from)
    if params.date_to:
        o_stmt = o_stmt.where(CommercialOrder.order_date <= params.date_to)
    if params.buyer:
        o_stmt = o_stmt.where(CommercialOrder.buyer == params.buyer)
    if params.style_id:
        o_stmt = o_stmt.where(CommercialOrder.style_id == params.style_id)
    order_rows = db.execute(o_stmt).scalars().all()

    s_stmt = select(CommercialShipment).where(CommercialShipment.factory_id == params.factory_id)
    if params.date_from:
        s_stmt = s_stmt.where(CommercialShipment.shipment_date >= params.date_from)
    if params.date_to:
        s_stmt = s_stmt.where(CommercialShipment.shipment_date <= params.date_to)
    if params.buyer:
        s_stmt = s_stmt.where(CommercialShipment.buyer == params.buyer)
    if params.style_id:
        s_stmt = s_stmt.where(CommercialShipment.style_id == params.style_id)
    ship_rows = db.execute(s_stmt).scalars().all()

    ot_stmt = select(DailyOvertime).where(DailyOvertime.factory_id == params.factory_id)
    if params.date_from:
        ot_stmt = ot_stmt.where(DailyOvertime.ot_date >= params.date_from)
    if params.date_to:
        ot_stmt = ot_stmt.where(DailyOvertime.ot_date <= params.date_to)
    if params.line_id:
        ot_stmt = ot_stmt.where(DailyOvertime.line_no == params.line_id)
    ot_rows = db.execute(ot_stmt).scalars().all()

    a_stmt = select(DailyAttendance).where(DailyAttendance.factory_id == params.factory_id)
    if params.date_from:
        a_stmt = a_stmt.where(DailyAttendance.attendance_date >= params.date_from)
    if params.date_to:
        a_stmt = a_stmt.where(DailyAttendance.attendance_date <= params.date_to)
    if params.line_id:
        a_stmt = a_stmt.where(DailyAttendance.line_no == params.line_id)
    att_rows = db.execute(a_stmt).scalars().all()

    npt_stmt = select(DailyNPTLog).where(DailyNPTLog.factory_id == params.factory_id)
    if params.date_from:
        npt_stmt = npt_stmt.where(DailyNPTLog.log_date >= params.date_from)
    if params.date_to:
        npt_stmt = npt_stmt.where(DailyNPTLog.log_date <= params.date_to)
    if params.line_id:
        npt_stmt = npt_stmt.where(DailyNPTLog.line_no == params.line_id)
    npt_rows = db.execute(npt_stmt).scalars().all()

    mnpt_rows = db.execute(
        select(MonthlyNPTSummary).where(MonthlyNPTSummary.factory_id == params.factory_id)
    ).scalars().all()

    if not any([prod_rows, order_rows, ship_rows, ot_rows, att_rows, npt_rows, mnpt_rows]):
        return missing_source_result(
            "monthly_summary",
            ["daily_production", "commercial_orders", "commercial_shipments", "daily_attendance", "daily_overtime", "daily_npt_logs"],
        )

    monthly: Dict[str, Dict[str, float]] = defaultdict(
        lambda: {
            "order_qty": 0,
            "cut_qty": 0,
            "input_qty": 0,
            "output_qty": 0,
            "wash_qty": 0,
            "getup_qty": 0,
            "poly_qty": 0,
            "ship_qty": 0,
            "produced_minutes": 0.0,
            "attended_minutes": 0.0,
            "ot_spend_bdt": 0.0,
            "att_absent": 0,
            "att_strength": 0,
            "npt_minutes": 0.0,
        }
    )

    for p in prod_rows:
        if not p.production_date:
            continue
        ym = p.production_date.strftime("%Y-%m")
        m = monthly[ym]
        m["cut_qty"] += int(p.cutting_qty or 0)
        m["input_qty"] += int(p.sewing_input_qty or 0)
        m["output_qty"] += int(p.sewing_output_qty or 0)
        m["wash_qty"] += int(p.wash_rcvd_qty or p.wash_send_qty or 0)
        m["getup_qty"] += int(p.getup_qty or 0)
        m["poly_qty"] += int(p.poly_qty or 0)
        # CRITICAL: Accumulate raw numerator & denominator for Weighted Monthly Efficiency
        if p.smv and p.smv > 0 and p.manpower and p.manpower > 0:
            m["produced_minutes"] += float(p.sewing_output_qty or 0) * float(p.smv)
            m["attended_minutes"] += float(p.manpower) * float(p.working_hours or 8.0) * 60.0

    for o in order_rows:
        dt = o.order_date or o.ex_factory_date
        if dt:
            monthly[dt.strftime("%Y-%m")]["order_qty"] += int(o.order_qty or 0)

    for s in ship_rows:
        if s.shipment_date:
            monthly[s.shipment_date.strftime("%Y-%m")]["ship_qty"] += int(s.shipped_qty or 0)

    for ot in ot_rows:
        if ot.ot_date:
            ym = ot.ot_date.strftime("%Y-%m")
            spend = (
                float(ot.ot2_amount_bdt or 0.0) + float(ot.eot_amount_bdt or 0.0)
                if (ot.ot2_amount_bdt is not None or ot.eot_amount_bdt is not None)
                else float(ot.ot_cost_bdt or 0.0)
            )
            monthly[ym]["ot_spend_bdt"] += spend

    for a in att_rows:
        if a.attendance_date:
            ym = a.attendance_date.strftime("%Y-%m")
            monthly[ym]["att_absent"] += int(a.absent_count or 0)
            monthly[ym]["att_strength"] += int(a.total_enrolled or 0)

    for n in npt_rows:
        if n.log_date:
            ym = n.log_date.strftime("%Y-%m")
            mins = (
                float(n.operators_affected or 1) * float(n.npt_minutes or 0.0)
                if n.npt_minutes
                else float(n.lost_man_minutes or 0.0)
            )
            monthly[ym]["npt_minutes"] += mins

    for mn in mnpt_rows:
        if monthly[mn.year_month]["npt_minutes"] == 0.0:
            monthly[mn.year_month]["npt_minutes"] += float(
                mn.total_lost_man_minutes or mn.total_npt_minutes or 0.0
            )

    sorted_months = sorted(monthly.keys())
    series_rows: List[Dict[str, Any]] = []
    prev_row: Dict[str, Any] | None = None
    alerts: List[Dict[str, Any]] = []

    for ym in sorted_months:
        m = monthly[ym]
        # CRITICAL RULE: Weighted Monthly Efficiency = SUM(produced_minutes) / SUM(attended_minutes) * 100
        weighted_eff = safe_pct(m["produced_minutes"], m["attended_minutes"])
        avg_abs_pct = safe_pct(m["att_absent"], m["att_strength"])
        npt_cost_bdt = round_num(m["npt_minutes"] * cost_per_min)

        row_out = {
            "year_month": ym,
            "order_qty": int(m["order_qty"]),
            "cut_qty": int(m["cut_qty"]),
            "input_qty": int(m["input_qty"]),
            "output_qty": int(m["output_qty"]),
            "wash_qty": int(m["wash_qty"]),
            "getup_qty": int(m["getup_qty"]),
            "poly_qty": int(m["poly_qty"]),
            "ship_qty": int(m["ship_qty"]),
            "produced_minutes": round_num(m["produced_minutes"]),
            "attended_minutes": round_num(m["attended_minutes"]),
            "weighted_efficiency_pct": weighted_eff,
            "total_ot_spend_bdt": round_num(m["ot_spend_bdt"]),
            "avg_absenteeism_pct": avg_abs_pct,
            "total_npt_minutes": round_num(m["npt_minutes"]),
            "npt_financial_cost_bdt": npt_cost_bdt,
            "mom_deltas_pct": {
                "output_qty": _mom_delta_pct(m["output_qty"], prev_row["output_qty"]) if prev_row else None,
                "ship_qty": _mom_delta_pct(m["ship_qty"], prev_row["ship_qty"]) if prev_row else None,
                "weighted_efficiency_pct": _mom_delta_pct(weighted_eff, prev_row["weighted_efficiency_pct"]) if prev_row else None,
                "total_ot_spend_bdt": _mom_delta_pct(m["ot_spend_bdt"], prev_row["total_ot_spend_bdt"]) if prev_row else None,
                "npt_financial_cost_bdt": _mom_delta_pct(npt_cost_bdt, prev_row["npt_financial_cost_bdt"]) if prev_row else None,
            },
        }
        if weighted_eff is not None and weighted_eff < eff_threshold:
            alerts.append(
                make_alert(
                    code="LOW_MONTHLY_EFFICIENCY",
                    severity="HIGH",
                    message=f"Weighted monthly efficiency for {ym} ({weighted_eff}%) is below threshold ({eff_threshold}%).",
                    entity=ym,
                    value=weighted_eff,
                    threshold=eff_threshold,
                )
            )
        series_rows.append(row_out)
        prev_row = row_out

    # Grand rollup KPIs across selected window (still using strict weighted efficiency!)
    tot_prod_mins = sum(monthly[ym]["produced_minutes"] for ym in sorted_months)
    tot_att_mins = sum(monthly[ym]["attended_minutes"] for ym in sorted_months)
    tot_npt_mins = sum(monthly[ym]["npt_minutes"] for ym in sorted_months)
    tot_absent = sum(monthly[ym]["att_absent"] for ym in sorted_months)
    tot_strength = sum(monthly[ym]["att_strength"] for ym in sorted_months)

    missing_fields: List[str] = []
    if not prod_rows:
        missing_fields.append("daily_production")
    if not ship_rows:
        missing_fields.append("commercial_shipments")
    if not att_rows:
        missing_fields.append("daily_attendance")
    if not ot_rows:
        missing_fields.append("daily_overtime")
    if not npt_rows and not mnpt_rows:
        missing_fields.append("npt_logs")
    if tot_att_mins == 0.0:
        missing_fields.append("smv_or_manpower")

    latest = series_rows[-1] if series_rows else None
    return ModuleResult(
        module_slug="monthly_summary",
        status=DataCompleteness.FULL.value if not missing_fields else DataCompleteness.PARTIAL.value,
        missing_fields=missing_fields,
        kpis={
            "total_order_qty": int(sum(monthly[ym]["order_qty"] for ym in sorted_months)),
            "total_cut_qty": int(sum(monthly[ym]["cut_qty"] for ym in sorted_months)),
            "total_input_qty": int(sum(monthly[ym]["input_qty"] for ym in sorted_months)),
            "total_output_qty": int(sum(monthly[ym]["output_qty"] for ym in sorted_months)),
            "total_wash_qty": int(sum(monthly[ym]["wash_qty"] for ym in sorted_months)),
            "total_getup_qty": int(sum(monthly[ym]["getup_qty"] for ym in sorted_months)),
            "total_poly_qty": int(sum(monthly[ym]["poly_qty"] for ym in sorted_months)),
            "total_ship_qty": int(sum(monthly[ym]["ship_qty"] for ym in sorted_months)),
            "weighted_monthly_efficiency_pct": safe_pct(tot_prod_mins, tot_att_mins),
            "total_ot_spend_bdt": round_num(sum(monthly[ym]["ot_spend_bdt"] for ym in sorted_months)),
            "avg_absenteeism_pct": safe_pct(tot_absent, tot_strength),
            "total_npt_minutes": round_num(tot_npt_mins),
            "npt_financial_cost_bdt": round_num(tot_npt_mins * cost_per_min),
            "latest_month_mom_deltas_pct": latest["mom_deltas_pct"] if latest else {},
        },
        alerts=alerts,
        series={"monthly_rollup": series_rows},
        records=series_rows,
    )
