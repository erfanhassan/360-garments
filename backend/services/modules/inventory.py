from typing import Any, Dict, List

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import DataCompleteness
from app.models import InventoryLedger
from services.modules.base import (
    ModuleQueryParams,
    ModuleResult,
    make_alert,
    missing_source_result,
    round_num,
)


def calculate_inventory(db: Session, params: ModuleQueryParams) -> ModuleResult:
    today = params.as_of_date

    stmt = select(InventoryLedger).where(InventoryLedger.factory_id == params.factory_id)
    if params.date_from:
        stmt = stmt.where(InventoryLedger.txn_date >= params.date_from)
    if params.date_to:
        stmt = stmt.where(InventoryLedger.txn_date <= params.date_to)
    if params.buyer:
        stmt = stmt.where(InventoryLedger.buyer == params.buyer)
    if params.style_id:
        stmt = stmt.where(InventoryLedger.style_id == params.style_id)
    rows = db.execute(stmt).scalars().all()

    if not rows:
        return missing_source_result("inventory", ["inventory_ledger"])

    total_closing_stock = 0.0
    total_stock_valuation = 0.0
    total_bom_balance = 0.0
    total_inhand = 0.0
    shortage_count = 0
    dead_stock_count = 0

    has_unit_cost = False
    has_movement_date = False
    has_bom_booking = False

    aging_buckets = {
        "0-30": {"items": 0, "qty": 0.0, "valuation_usd": 0.0},
        "31-60": {"items": 0, "qty": 0.0, "valuation_usd": 0.0},
        "61-90": {"items": 0, "qty": 0.0, "valuation_usd": 0.0},
        ">90": {"items": 0, "qty": 0.0, "valuation_usd": 0.0},
    }

    alerts: List[Dict[str, Any]] = []
    records: List[Dict[str, Any]] = []

    for r in rows:
        received = float(r.received_qty or 0.0)
        issued = float(r.issued_qty or 0.0)
        floor_ret = float(r.floor_returns or 0.0)

        # BOM tracking math
        bom_balance = None
        if r.booking_qty is not None:
            has_bom_booking = True
            bom_balance = round_num(received - float(r.booking_qty))
            total_bom_balance += bom_balance or 0.0
        inhand = round_num(received - issued) or 0.0
        total_inhand += inhand

        # Full store ledger math
        if r.opening_stock is not None:
            closing_stock = float(r.opening_stock) + received - issued + floor_ret
        elif r.balance_qty:
            closing_stock = float(r.balance_qty)
        else:
            closing_stock = received - issued + floor_ret

        total_closing_stock += closing_stock

        valuation = None
        if r.unit_cost_usd is not None:
            has_unit_cost = True
            valuation = round_num(closing_stock * float(r.unit_cost_usd))
            total_stock_valuation += valuation or 0.0

        # Aging buckets since last_movement_date (fallback to txn_date)
        move_dt = r.last_movement_date or r.txn_date
        age_days = None
        bucket = None
        if move_dt is not None:
            if r.last_movement_date is not None:
                has_movement_date = True
            age_days = max(0, (today - move_dt).days)
            if age_days <= 30:
                bucket = "0-30"
            elif age_days <= 60:
                bucket = "31-60"
            elif age_days <= 90:
                bucket = "61-90"
            else:
                bucket = ">90"

            aging_buckets[bucket]["items"] += 1
            aging_buckets[bucket]["qty"] += closing_stock
            aging_buckets[bucket]["valuation_usd"] += valuation or 0.0

            if age_days > 90 and closing_stock > 0:
                dead_stock_count += 1
                alerts.append(
                    make_alert(
                        code="DEAD_STOCK",
                        severity="MEDIUM",
                        message=(
                            f"Item '{r.item_name}' ({r.item_code or 'N/A'}) has {round_num(closing_stock)} "
                            f"{r.unit or 'units'} stagnant for {age_days} days (>90 days)."
                        ),
                        entity=r.item_code or r.item_name,
                        value=age_days,
                        threshold=90,
                    )
                )

        # Shortage alert when allocated_stock < production_requirement
        is_shortage = False
        if r.allocated_stock is not None and r.production_requirement is not None:
            if float(r.allocated_stock) < float(r.production_requirement):
                is_shortage = True
                shortage_count += 1
                deficit = round_num(float(r.production_requirement) - float(r.allocated_stock))
                alerts.append(
                    make_alert(
                        code="SHORTAGE",
                        severity="HIGH",
                        message=(
                            f"Material shortage for '{r.item_name}': allocated {r.allocated_stock} "
                            f"< requirement {r.production_requirement} (deficit {deficit})."
                        ),
                        entity=r.item_code or r.item_name,
                        value=float(r.allocated_stock),
                        threshold=float(r.production_requirement),
                    )
                )

        records.append(
            {
                "id": r.id,
                "item_code": r.item_code,
                "item_name": r.item_name,
                "category": r.category,
                "buyer": r.buyer,
                "style_id": r.style_id,
                "po_number": r.po_number,
                "booking_qty": r.booking_qty,
                "opening_stock": r.opening_stock,
                "received_qty": received,
                "issued_qty": issued,
                "floor_returns": floor_ret,
                "bom_balance": bom_balance,
                "inhand_qty": inhand,
                "closing_stock": round_num(closing_stock),
                "unit_cost_usd": r.unit_cost_usd,
                "stock_valuation_usd": valuation,
                "age_days": age_days,
                "aging_bucket": bucket,
                "is_shortage": is_shortage,
            }
        )

    missing_fields: List[str] = []
    if not has_unit_cost:
        missing_fields.append("unit_cost_usd")
    if not has_movement_date:
        missing_fields.append("last_movement_date")

    aging_series = [
        {
            "bucket": b,
            "items": v["items"],
            "qty": round_num(v["qty"]),
            "valuation_usd": round_num(v["valuation_usd"]) if has_unit_cost else None,
        }
        for b, v in aging_buckets.items()
    ]

    return ModuleResult(
        module_slug="inventory",
        status=DataCompleteness.FULL.value if not missing_fields else DataCompleteness.PARTIAL.value,
        missing_fields=missing_fields,
        kpis={
            "total_items": len(rows),
            "total_closing_stock": round_num(total_closing_stock),
            "total_inhand_qty": round_num(total_inhand),
            "total_bom_balance": round_num(total_bom_balance) if has_bom_booking else None,
            "stock_valuation_usd": round_num(total_stock_valuation) if has_unit_cost else None,
            "shortage_alerts_count": shortage_count,
            "dead_stock_items_count": dead_stock_count,
            "dead_stock_valuation_usd": (
                round_num(aging_buckets[">90"]["valuation_usd"]) if has_unit_cost else None
            ),
        },
        alerts=alerts,
        series={"aging_buckets": aging_series},
        records=records,
    )
