from collections import defaultdict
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
    safe_pct,
)

CONFIRMED_ORDER_STATUSES = {
    "CONFIRMED",
    "LC OPENED",
    "IN PRODUCTION",
    "PARTIALLY SHIPPED",
    "OPEN",
}
EXCLUDED_ORDER_STATUSES = {"PROJECTED", "CANCELLED", "CANCELED"}


def calculate_order_value(db: Session, params: ModuleQueryParams) -> ModuleResult:
    settings = get_factory_settings_or_default(db, params.factory_id)
    std_monthly_hours = float(settings.standard_monthly_hours or 208.0)

    stmt = select(CommercialOrder).where(CommercialOrder.factory_id == params.factory_id)
    if params.date_from:
        stmt = stmt.where(CommercialOrder.ex_factory_date >= params.date_from)
    if params.date_to:
        stmt = stmt.where(CommercialOrder.ex_factory_date <= params.date_to)
    if params.buyer:
        stmt = stmt.where(CommercialOrder.buyer == params.buyer)
    if params.style_id:
        stmt = stmt.where(CommercialOrder.style_id == params.style_id)
    rows = db.execute(stmt).scalars().all()

    if not rows:
        return missing_source_result("order_value", ["commercial_orders"])

    # Estimate monthly available operator minutes from latest attendance or production manpower
    att_rows = db.execute(
        select(DailyAttendance).where(DailyAttendance.factory_id == params.factory_id)
    ).scalars().all()
    prod_rows = db.execute(
        select(DailyProduction).where(DailyProduction.factory_id == params.factory_id)
    ).scalars().all()

    active_operators = 0
    if att_rows:
        latest_att_date = max((a.attendance_date for a in att_rows if a.attendance_date), default=None)
        if latest_att_date:
            active_operators = sum(
                int(a.present_count or 0)
                for a in att_rows
                if a.attendance_date == latest_att_date
            )
    if active_operators == 0 and prod_rows:
        latest_prod_date = max((p.production_date for p in prod_rows if p.production_date), default=None)
        if latest_prod_date:
            active_operators = sum(
                int(p.manpower or 0)
                for p in prod_rows
                if p.production_date == latest_prod_date
            )

    confirmed_qty = 0
    confirmed_value_usd = 0.0
    excluded_qty = 0
    total_booked_smv_minutes = 0.0
    eff_samples: List[float] = []

    has_fob = False
    has_smv = False

    by_buyer: Dict[str, Dict[str, Any]] = defaultdict(lambda: {"order_qty": 0, "value_usd": 0.0})
    by_month: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"order_qty": 0, "value_usd": 0.0, "booked_smv_minutes": 0.0}
    )
    records: List[Dict[str, Any]] = []

    for r in rows:
        st_upper = (r.order_status or "CONFIRMED").strip().upper()
        is_confirmed = st_upper in CONFIRMED_ORDER_STATUSES and st_upper not in EXCLUDED_ORDER_STATUSES
        qty = int(r.order_qty or 0)

        unit_fob = r.fob_price_usd
        row_val = None
        if unit_fob is not None:
            has_fob = True
            row_val = qty * float(unit_fob)
        elif r.total_value_usd is not None:
            has_fob = True
            row_val = float(r.total_value_usd)

        smv_mins = None
        if r.smv is not None and r.smv > 0:
            has_smv = True
            smv_mins = qty * float(r.smv)

        if r.expected_efficiency_pct is not None and r.expected_efficiency_pct > 0:
            eff_samples.append(float(r.expected_efficiency_pct) / 100.0)

        if is_confirmed:
            confirmed_qty += qty
            confirmed_value_usd += row_val or 0.0
            total_booked_smv_minutes += smv_mins or 0.0

            by_buyer[r.buyer]["order_qty"] += qty
            by_buyer[r.buyer]["value_usd"] += row_val or 0.0

            ym = r.ex_factory_date.strftime("%Y-%m") if r.ex_factory_date else "UNSCHEDULED"
            by_month[ym]["order_qty"] += qty
            by_month[ym]["value_usd"] += row_val or 0.0
            by_month[ym]["booked_smv_minutes"] += smv_mins or 0.0
        else:
            excluded_qty += qty

        records.append(
            {
                "id": r.id,
                "buyer": r.buyer,
                "style_id": r.style_id,
                "po_number": r.po_number,
                "order_qty": qty,
                "unit_fob_usd": unit_fob,
                "order_value_usd": round_num(row_val),
                "smv": r.smv,
                "order_status": r.order_status,
                "included_in_confirmed_book": is_confirmed,
                "ex_factory_date": r.ex_factory_date.isoformat() if r.ex_factory_date else None,
            }
        )

    missing_fields: List[str] = []
    if not has_fob:
        missing_fields.append("unit_fob")
    if not has_smv:
        missing_fields.append("smv")

    expected_eff = (sum(eff_samples) / len(eff_samples)) if eff_samples else 0.55
    months_count = max(1, len([k for k in by_month.keys() if k != "UNSCHEDULED"]))
    monthly_available_minutes = active_operators * std_monthly_hours * 60.0 if active_operators > 0 else 0.0
    total_effective_capacity_mins = monthly_available_minutes * months_count * expected_eff

    if active_operators == 0:
        missing_fields.append("active_operator_capacity")

    capacity_booking_pct = (
        safe_pct(total_booked_smv_minutes, total_effective_capacity_mins)
        if (has_smv and total_effective_capacity_mins > 0)
        else None
    )

    alerts: List[Dict[str, Any]] = []
    if capacity_booking_pct is not None and capacity_booking_pct > 100.0:
        alerts.append(
            make_alert(
                code="CAPACITY_OVERBOOKED",
                severity="HIGH",
                message=f"Confirmed order book capacity is overbooked at {capacity_booking_pct}% (> 100%).",
                value=capacity_booking_pct,
                threshold=100.0,
            )
        )

    return ModuleResult(
        module_slug="order_value",
        status=DataCompleteness.FULL.value if not missing_fields else DataCompleteness.PARTIAL.value,
        missing_fields=missing_fields,
        kpis={
            "confirmed_order_qty": confirmed_qty,
            "excluded_projected_or_cancelled_qty": excluded_qty,
            "confirmed_order_book_value": round_num(confirmed_value_usd) if has_fob else None,
            "total_booked_smv_minutes": round_num(total_booked_smv_minutes) if has_smv else None,
            "monthly_available_minutes": round_num(monthly_available_minutes) if monthly_available_minutes > 0 else None,
            "expected_efficiency_pct": round_num(expected_eff * 100.0),
            "capacity_booking_pct": capacity_booking_pct,
        },
        alerts=alerts,
        series={
            "by_buyer": [
                {
                    "buyer": b,
                    "order_qty": v["order_qty"],
                    "value_usd": round_num(v["value_usd"]) if has_fob else None,
                }
                for b, v in sorted(by_buyer.items(), key=lambda x: -x[1]["order_qty"])
            ],
            "by_shipment_month": [
                {
                    "year_month": ym,
                    "order_qty": v["order_qty"],
                    "value_usd": round_num(v["value_usd"]) if has_fob else None,
                    "capacity_booking_pct": (
                        safe_pct(v["booked_smv_minutes"], monthly_available_minutes * expected_eff)
                        if (has_smv and monthly_available_minutes > 0)
                        else None
                    ),
                }
                for ym, v in sorted(by_month.items())
            ],
        },
        records=records,
    )
