from collections import defaultdict
from datetime import timedelta
from typing import Any, Dict, List

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import DataCompleteness
from app.models import CommercialOrder, DailyAttendance, DailyProduction
from services.modules.base import (
    ModuleQueryParams,
    ModuleResult,
    get_factory_settings_or_default,
    make_alert,
    missing_source_result,
    round_num,
    safe_div,
    safe_pct,
)


def calculate_production(db: Session, params: ModuleQueryParams) -> ModuleResult:
    settings = get_factory_settings_or_default(db, params.factory_id)
    eff_threshold = float(settings.efficiency_alert_pct or 45.0)

    stmt = select(DailyProduction).where(DailyProduction.factory_id == params.factory_id)
    if params.date_from:
        stmt = stmt.where(DailyProduction.production_date >= params.date_from)
    if params.date_to:
        stmt = stmt.where(DailyProduction.production_date <= params.date_to)
    if params.buyer:
        stmt = stmt.where(DailyProduction.buyer == params.buyer)
    if params.style_id:
        stmt = stmt.where(DailyProduction.style_id == params.style_id)
    if params.line_id:
        stmt = stmt.where(DailyProduction.line_no == params.line_id)
    rows = db.execute(stmt).scalars().all()

    if not rows:
        return missing_source_result("production", ["daily_production"])

    # Determine latest date ("today" in report range) for Today vs TTL split
    dated_rows = [r.production_date for r in rows if r.production_date is not None]
    latest_date = max(dated_rows) if dated_rows else params.as_of_date

    # Fetch order quantities from commercial_orders if not populated on daily_production
    order_map: Dict[str, int] = {}
    orders = db.execute(
        select(CommercialOrder).where(CommercialOrder.factory_id == params.factory_id)
    ).scalars().all()
    for o in orders:
        if o.po_number:
            order_map[o.po_number] = order_map.get(o.po_number, 0) + int(o.order_qty or 0)

    # Fetch attendance for present line operators (used in fallback output_per_present_operator)
    att_by_line_date: Dict[tuple, int] = {}
    att_rows = db.execute(
        select(DailyAttendance).where(DailyAttendance.factory_id == params.factory_id)
    ).scalars().all()
    for a in att_rows:
        if a.line_no and a.attendance_date:
            key = (a.line_no, a.attendance_date)
            att_by_line_date[key] = att_by_line_date.get(key, 0) + int(a.present_count or 0)

    # Stage accumulators
    today_stages = defaultdict(int)
    ttl_stages = defaultdict(int)

    # IE & Quality accumulators
    total_produced_minutes = 0.0
    total_attended_minutes = 0.0
    total_target = 0
    total_output = 0
    total_defects = 0
    total_inspected = 0
    total_present_ops = 0

    has_smv = False
    has_target = False
    has_defects = False

    by_line: Dict[str, Dict[str, float]] = defaultdict(
        lambda: {
            "output": 0,
            "target": 0,
            "produced_mins": 0.0,
            "attended_mins": 0.0,
            "defects": 0,
            "inspected": 0,
            "present_ops": 0,
        }
    )
    seen_order_keys: Dict[str, int] = {}
    records: List[Dict[str, Any]] = []

    for r in rows:
        is_today = r.production_date == latest_date
        stage_vals = {
            "cutting": int(r.cutting_qty or 0),
            "sewing_input": int(r.sewing_input_qty or 0),
            "sewing_output": int(r.sewing_output_qty or 0),
            "wash_send": int(r.wash_send_qty or 0),
            "wash_rcvd": int(r.wash_rcvd_qty or 0),
            "getup": int(r.getup_qty or 0),
            "hangtag": int(r.hangtag_qty or 0),
            "poly": int(r.poly_qty or 0),
            "carton": int(r.carton_qty or 0),
        }
        for k, v in stage_vals.items():
            ttl_stages[k] += v
            if is_today:
                today_stages[k] += v

        # Track unique PO/style order_qty
        okey = r.po_number or f"{r.buyer}:{r.style_id}:{r.line_no}"
        if r.order_qty and r.order_qty > 0:
            seen_order_keys[okey] = max(seen_order_keys.get(okey, 0), int(r.order_qty))
        elif r.po_number and r.po_number in order_map:
            seen_order_keys[okey] = order_map[r.po_number]

        out = int(r.sewing_output_qty or 0)
        tgt = int(r.target_qty or 0)
        mp = int(r.manpower or 0)
        if mp == 0 and r.line_no and r.production_date:
            mp = att_by_line_date.get((r.line_no, r.production_date), 0)
        work_mins = float(r.working_hours or 8.0) * 60.0

        total_output += out
        total_present_ops += mp
        if tgt > 0:
            has_target = True
            total_target += tgt

        prod_mins = 0.0
        att_mins = mp * work_mins if mp > 0 else 0.0
        if r.smv is not None and r.smv > 0:
            has_smv = True
            prod_mins = out * float(r.smv)
            total_produced_minutes += prod_mins
        if att_mins > 0:
            total_attended_minutes += att_mins

        defects = r.total_defects if r.total_defects is not None else ((r.reject_qty or 0) + (r.alter_qty or 0))
        inspected = r.pieces_inspected
        if r.total_defects is not None and inspected and inspected > 0:
            has_defects = True
            total_defects += int(defects)
            total_inspected += int(inspected)

        bl = by_line[r.line_no]
        bl["output"] += out
        bl["target"] += tgt
        bl["produced_mins"] += prod_mins
        bl["attended_mins"] += att_mins
        bl["defects"] += int(defects) if (r.total_defects is not None and inspected) else 0
        bl["inspected"] += int(inspected or 0)
        bl["present_ops"] += mp

        records.append(
            {
                "id": r.id,
                "production_date": r.production_date.isoformat() if r.production_date else None,
                "line_no": r.line_no,
                "buyer": r.buyer,
                "style_id": r.style_id,
                "po_number": r.po_number,
                "order_qty": seen_order_keys.get(okey),
                **stage_vals,
                "smv": r.smv,
                "manpower": mp,
                "target_qty": tgt,
                "efficiency_pct": safe_pct(prod_mins, att_mins) if (r.smv and att_mins > 0) else None,
                "output_per_present_operator": safe_div(out, mp, digits=2) if mp > 0 else None,
            }
        )

    total_order_qty = sum(seen_order_keys.values())

    # Exact Stage Math & WIP Balances
    ttl_cut = ttl_stages["cutting"]
    ttl_input = ttl_stages["sewing_input"]
    ttl_output = ttl_stages["sewing_output"]
    ttl_poly = ttl_stages["poly"]

    cut_pct = safe_pct(ttl_cut - total_order_qty, total_order_qty) if total_order_qty > 0 else None
    sewing_input_bl = ttl_input - ttl_cut
    sewing_output_bl = ttl_output - ttl_input
    sr_ex_ship_pct = safe_pct(ttl_poly - total_order_qty, total_order_qty) if total_order_qty > 0 else None

    stage_summary = {
        "order_qty": total_order_qty,
        "cutting": {"today": today_stages["cutting"], "ttl": ttl_cut, "bl": ttl_cut - total_order_qty if total_order_qty else None},
        "sewing_input": {"today": today_stages["sewing_input"], "ttl": ttl_input, "bl": sewing_input_bl},
        "sewing_output": {"today": today_stages["sewing_output"], "ttl": ttl_output, "bl": sewing_output_bl},
        "wash_send": {"today": today_stages["wash_send"], "ttl": ttl_stages["wash_send"], "bl": ttl_stages["wash_send"] - ttl_output},
        "wash_rcvd": {"today": today_stages["wash_rcvd"], "ttl": ttl_stages["wash_rcvd"], "bl": ttl_stages["wash_rcvd"] - ttl_stages["wash_send"]},
        "getup": {"today": today_stages["getup"], "ttl": ttl_stages["getup"], "bl": ttl_stages["getup"] - ttl_stages["wash_rcvd"]},
        "hangtag": {"today": today_stages["hangtag"], "ttl": ttl_stages["hangtag"], "bl": ttl_stages["hangtag"] - ttl_stages["getup"]},
        "poly": {"today": today_stages["poly"], "ttl": ttl_poly, "bl": ttl_poly - total_order_qty if total_order_qty else None},
        "carton": {"today": today_stages["carton"], "ttl": ttl_stages["carton"], "bl": ttl_stages["carton"] - ttl_poly},
    }

    missing_fields: List[str] = []
    if not has_smv:
        missing_fields.append("smv")
    if not has_target:
        missing_fields.append("daily_target")
    if not has_defects:
        missing_fields.append("defects")

    line_efficiency_pct = safe_pct(total_produced_minutes, total_attended_minutes) if has_smv else None
    target_achievement_pct = safe_pct(total_output, total_target) if has_target else None
    dhu = safe_pct(total_defects, total_inspected) if has_defects else None
    output_per_present_op = safe_div(total_output, total_present_ops, digits=2)

    alerts: List[Dict[str, Any]] = []
    line_series: List[Dict[str, Any]] = []
    for ln, d in sorted(by_line.items()):
        leff = safe_pct(d["produced_mins"], d["attended_mins"]) if (has_smv and d["attended_mins"] > 0) else None
        ltgt = safe_pct(d["output"], d["target"]) if d["target"] > 0 else None
        ldhu = safe_pct(d["defects"], d["inspected"]) if d["inspected"] > 0 else None
        l_opo = safe_div(d["output"], d["present_ops"], digits=2) if d["present_ops"] > 0 else None
        if leff is not None and leff < eff_threshold:
            alerts.append(
                make_alert(
                    code="LOW_LINE_EFFICIENCY",
                    severity="HIGH",
                    message=f"Line {ln} efficiency ({leff}%) is below factory threshold ({eff_threshold}%).",
                    entity=ln,
                    value=leff,
                    threshold=eff_threshold,
                )
            )
        line_series.append(
            {
                "line_no": ln,
                "sewing_output": d["output"],
                "target_qty": d["target"],
                "line_efficiency_pct": leff,
                "target_achievement_pct": ltgt,
                "dhu": ldhu,
                "output_per_present_operator": l_opo,
            }
        )

    # Fallback alert: >25% drop in output_per_present_operator vs 30-day rolling average
    rolling_30d_opo = None
    if latest_date is not None:
        window_start = latest_date - timedelta(days=30)
        hist_rows = db.execute(
            select(DailyProduction).where(
                DailyProduction.factory_id == params.factory_id,
                DailyProduction.production_date >= window_start,
                DailyProduction.production_date < latest_date,
            )
        ).scalars().all()
        hist_out = sum(int(h.sewing_output_qty or 0) for h in hist_rows)
        hist_ops = sum(int(h.manpower or 0) for h in hist_rows)
        rolling_30d_opo = safe_div(hist_out, hist_ops, digits=2)

        today_out = sum(int(r.sewing_output_qty or 0) for r in rows if r.production_date == latest_date)
        today_ops = sum(int(r.manpower or 0) for r in rows if r.production_date == latest_date)
        today_opo = safe_div(today_out, today_ops, digits=2)
        if rolling_30d_opo and rolling_30d_opo > 0 and today_opo is not None:
            drop_pct = safe_pct(rolling_30d_opo - today_opo, rolling_30d_opo)
            if drop_pct is not None and drop_pct > 25.0:
                alerts.append(
                    make_alert(
                        code="OUTPUT_PER_OPERATOR_DROP",
                        severity="HIGH",
                        message=(
                            f"Output per present operator dropped {drop_pct}% "
                            f"({today_opo} vs 30-day avg {rolling_30d_opo})."
                        ),
                        value=today_opo,
                        threshold=round_num(rolling_30d_opo * 0.75),
                    )
                )

    return ModuleResult(
        module_slug="production",
        status=DataCompleteness.FULL.value if not missing_fields else DataCompleteness.PARTIAL.value,
        missing_fields=missing_fields,
        kpis={
            "order_qty": total_order_qty,
            "ttl_cut": ttl_cut,
            "ttl_sewing_input": ttl_input,
            "ttl_sewing_output": ttl_output,
            "ttl_poly": ttl_poly,
            "cut_pct": cut_pct,
            "sewing_input_bl": sewing_input_bl,
            "sewing_output_bl": sewing_output_bl,
            "sr_ex_ship_pct": sr_ex_ship_pct,
            "produced_minutes": round_num(total_produced_minutes) if has_smv else None,
            "attended_minutes": round_num(total_attended_minutes) if total_attended_minutes > 0 else None,
            "line_efficiency_pct": line_efficiency_pct,
            "target_achievement_pct": target_achievement_pct,
            "dhu": dhu,
            "output_per_present_operator": output_per_present_op,
            "rolling_30d_output_per_operator": rolling_30d_opo,
        },
        alerts=alerts,
        series={
            "stages": stage_summary,
            "by_line": line_series,
        },
        records=records,
    )
