from collections import defaultdict
from typing import Any, Dict, List

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import DataCompleteness
from app.models import CommercialShipment
from services.modules.base import (
    ModuleQueryParams,
    ModuleResult,
    make_alert,
    missing_source_result,
    round_num,
    safe_pct,
)


def calculate_monthly_shipment(db: Session, params: ModuleQueryParams) -> ModuleResult:
    stmt = select(CommercialShipment).where(CommercialShipment.factory_id == params.factory_id)
    if params.date_from:
        stmt = stmt.where(CommercialShipment.shipment_date >= params.date_from)
    if params.date_to:
        stmt = stmt.where(CommercialShipment.shipment_date <= params.date_to)
    if params.buyer:
        stmt = stmt.where(CommercialShipment.buyer == params.buyer)
    if params.style_id:
        stmt = stmt.where(CommercialShipment.style_id == params.style_id)
    rows = db.execute(stmt).scalars().all()

    if not rows:
        return missing_source_result("monthly_shipment", ["commercial_shipments"])

    total_shipped_qty = 0
    air_shipped_qty = 0
    total_fob = 0.0
    total_cm = 0.0
    total_pos_with_plan = 0
    on_time_pos = 0

    has_unit_fob = False
    has_unit_cm = False
    has_planned_date = False

    by_month: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"shipped_qty": 0, "fob_usd": 0.0, "cm_usd": 0.0, "air_qty": 0}
    )
    by_buyer: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {"shipped_qty": 0, "fob_usd": 0.0, "cm_usd": 0.0}
    )
    records: List[Dict[str, Any]] = []
    alerts: List[Dict[str, Any]] = []

    for r in rows:
        qty = int(r.shipped_qty or 0)
        total_shipped_qty += qty
        is_air = (r.ship_mode or "").strip().upper() == "AIR"
        if is_air:
            air_shipped_qty += qty

        row_fob = None
        if r.unit_fob_usd is not None:
            has_unit_fob = True
            row_fob = qty * float(r.unit_fob_usd)
            total_fob += row_fob
        elif r.fob_value_usd is not None:
            has_unit_fob = True
            row_fob = float(r.fob_value_usd)
            total_fob += row_fob

        row_cm = None
        if r.unit_cm_usd is not None:
            has_unit_cm = True
            row_cm = qty * float(r.unit_cm_usd)
            total_cm += row_cm

        on_time = None
        if r.planned_ex_factory_date is not None and r.shipment_date is not None:
            has_planned_date = True
            total_pos_with_plan += 1
            on_time = r.shipment_date <= r.planned_ex_factory_date
            if on_time:
                on_time_pos += 1

        ym = r.shipment_date.strftime("%Y-%m") if r.shipment_date else "UNKNOWN"
        by_month[ym]["shipped_qty"] += qty
        by_month[ym]["fob_usd"] += row_fob or 0.0
        by_month[ym]["cm_usd"] += row_cm or 0.0
        if is_air:
            by_month[ym]["air_qty"] += qty

        by_buyer[r.buyer]["shipped_qty"] += qty
        by_buyer[r.buyer]["fob_usd"] += row_fob or 0.0
        by_buyer[r.buyer]["cm_usd"] += row_cm or 0.0

        records.append(
            {
                "id": r.id,
                "shipment_date": r.shipment_date.isoformat() if r.shipment_date else None,
                "planned_ex_factory_date": (
                    r.planned_ex_factory_date.isoformat() if r.planned_ex_factory_date else None
                ),
                "buyer": r.buyer,
                "style_id": r.style_id,
                "po_number": r.po_number,
                "invoice_no": r.invoice_no,
                "shipped_qty": qty,
                "unit_fob_usd": r.unit_fob_usd,
                "unit_cm_usd": r.unit_cm_usd,
                "fob_value_usd": round_num(row_fob),
                "cm_value_usd": round_num(row_cm),
                "ship_mode": r.ship_mode,
                "on_time": on_time,
            }
        )

    missing_fields: List[str] = []
    if not has_unit_fob:
        missing_fields.append("unit_fob")
    if not has_unit_cm:
        missing_fields.append("unit_cm")
    if not has_planned_date:
        missing_fields.append("planned_ex_factory_date")

    otd_pct = safe_pct(on_time_pos, total_pos_with_plan) if has_planned_date else None
    air_ratio_pct = safe_pct(air_shipped_qty, total_shipped_qty)

    if air_ratio_pct is not None and air_ratio_pct > 10.0:
        alerts.append(
            make_alert(
                code="HIGH_AIR_SHIPMENT_RATIO",
                severity="HIGH",
                message=f"Air shipment ratio is {air_ratio_pct}% (> 10% benchmark).",
                value=air_ratio_pct,
                threshold=10.0,
            )
        )
    if otd_pct is not None and otd_pct < 90.0:
        alerts.append(
            make_alert(
                code="LOW_OTD_PCT",
                severity="MEDIUM",
                message=f"On-Time Delivery (OTD) is {otd_pct}% (< 90% target).",
                value=otd_pct,
                threshold=90.0,
            )
        )

    return ModuleResult(
        module_slug="monthly_shipment",
        status=DataCompleteness.FULL.value if not missing_fields else DataCompleteness.PARTIAL.value,
        missing_fields=missing_fields,
        kpis={
            "total_shipped_qty": total_shipped_qty,
            "total_monthly_fob": round_num(total_fob) if has_unit_fob else None,
            "total_monthly_cm": round_num(total_cm) if has_unit_cm else None,
            "otd_pct": otd_pct,
            "air_shipped_qty": air_shipped_qty,
            "air_shipment_ratio_pct": air_ratio_pct,
        },
        alerts=alerts,
        series={
            "by_month": [
                {
                    "year_month": ym,
                    "shipped_qty": v["shipped_qty"],
                    "fob_usd": round_num(v["fob_usd"]) if has_unit_fob else None,
                    "cm_usd": round_num(v["cm_usd"]) if has_unit_cm else None,
                    "air_ratio_pct": safe_pct(v["air_qty"], v["shipped_qty"]),
                }
                for ym, v in sorted(by_month.items())
            ],
            "by_buyer": [
                {
                    "buyer": b,
                    "shipped_qty": v["shipped_qty"],
                    "fob_usd": round_num(v["fob_usd"]) if has_unit_fob else None,
                    "cm_usd": round_num(v["cm_usd"]) if has_unit_cm else None,
                }
                for b, v in sorted(by_buyer.items(), key=lambda x: -x[1]["shipped_qty"])
            ],
        },
        records=records,
    )
