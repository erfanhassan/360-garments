from typing import Any, Dict, List

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import DataCompleteness
from app.models import CommercialShipment, GatePass
from services.modules.base import (
    ModuleQueryParams,
    ModuleResult,
    make_alert,
    missing_source_result,
    round_num,
)


def calculate_gate_pass(db: Session, params: ModuleQueryParams) -> ModuleResult:
    today = params.as_of_date

    stmt = select(GatePass).where(GatePass.factory_id == params.factory_id)
    if params.date_from:
        stmt = stmt.where(GatePass.pass_date >= params.date_from)
    if params.date_to:
        stmt = stmt.where(GatePass.pass_date <= params.date_to)
    if params.buyer:
        stmt = stmt.where(GatePass.buyer == params.buyer)
    if params.style_id:
        stmt = stmt.where(GatePass.style_id == params.style_id)
    rows = db.execute(stmt).scalars().all()

    if not rows:
        return missing_source_result("gate_pass", ["gate_passes"])

    # Load commercial_shipments for Non-Returnable Finished Goods cross-check
    ship_rows = db.execute(
        select(CommercialShipment).where(CommercialShipment.factory_id == params.factory_id)
    ).scalars().all()
    shipped_by_po: Dict[str, int] = {}
    for s in ship_rows:
        if s.po_number:
            shipped_by_po[s.po_number] = shipped_by_po.get(s.po_number, 0) + int(s.shipped_qty or 0)

    total_returnable_outbound = 0.0
    total_returned = 0.0
    total_pending_return = 0.0
    overdue_count = 0
    shipment_mismatch_count = 0

    alerts: List[Dict[str, Any]] = []
    records: List[Dict[str, Any]] = []

    for r in rows:
        direction = (r.direction or "OUT").upper()
        out_qty = float(r.in_out_qty or 0.0)
        ret_qty = float(r.return_qty or 0.0)
        ret_status = (r.return_status or "").strip()
        is_fully_returned = ret_status.lower() == "fully returned" or (
            r.is_returnable and out_qty > 0 and ret_qty >= out_qty
        )

        pending_balance = 0.0
        is_overdue = False

        if r.is_returnable and direction == "OUT":
            pending_balance = max(0.0, out_qty - ret_qty)
            total_returnable_outbound += out_qty
            total_returned += ret_qty
            total_pending_return += pending_balance

            if (
                r.expected_return_date is not None
                and today > r.expected_return_date
                and not is_fully_returned
                and pending_balance > 0
            ):
                is_overdue = True
                overdue_count += 1
                days_late = (today - r.expected_return_date).days
                alerts.append(
                    make_alert(
                        code="OVERDUE",
                        severity="HIGH",
                        message=(
                            f"Returnable Gate Pass {r.pass_no} ({r.company_name or 'Vendor'}) is "
                            f"OVERDUE by {days_late} days with {round_num(pending_balance)} {r.unit or 'units'} pending."
                        ),
                        entity=r.pass_no,
                        value=round_num(pending_balance),
                        threshold=r.expected_return_date.isoformat(),
                    )
                )

        # Cross-check Non-Returnable finished-goods passes against commercial_shipments packing lists
        is_finished_goods = (r.goods_category or "").upper() == "FINISHED_GOODS" or any(
            kw in (r.description or "").upper()
            for kw in ("FINISHED GARMENT", "EXPORT CARTON", "SHIPMENT GARMENT", "FINISHED GOODS")
        )
        shipment_match_status = None
        if not r.is_returnable and direction == "OUT" and is_finished_goods:
            if not r.po_number or r.po_number not in shipped_by_po:
                shipment_mismatch_count += 1
                shipment_match_status = "MISSING_SHIPMENT_PACKING_LIST"
                alerts.append(
                    make_alert(
                        code="SHIPMENT_PACKING_MISMATCH",
                        severity="CRITICAL",
                        message=(
                            f"Non-returnable finished-goods Gate Pass {r.pass_no} (PO {r.po_number or 'UNKNOWN'}, "
                            f"qty {out_qty}) has no matching commercial_shipments packing list."
                        ),
                        entity=r.pass_no,
                        value=out_qty,
                        threshold=0,
                    )
                )
            else:
                shipped_qty = shipped_by_po[r.po_number]
                if abs(out_qty - shipped_qty) > 0.001:
                    shipment_mismatch_count += 1
                    shipment_match_status = "QTY_MISMATCH"
                    alerts.append(
                        make_alert(
                            code="SHIPMENT_PACKING_MISMATCH",
                            severity="CRITICAL",
                            message=(
                                f"Gate Pass {r.pass_no} finished-goods qty ({out_qty}) does not match "
                                f"commercial_shipments qty ({shipped_qty}) for PO {r.po_number}."
                            ),
                            entity=r.pass_no,
                            value=out_qty,
                            threshold=shipped_qty,
                        )
                    )
                else:
                    shipment_match_status = "MATCHED"

        records.append(
            {
                "id": r.id,
                "pass_no": r.pass_no,
                "pass_date": r.pass_date.isoformat() if r.pass_date else None,
                "direction": direction,
                "description": r.description,
                "goods_category": r.goods_category,
                "buyer": r.buyer,
                "style_id": r.style_id,
                "po_number": r.po_number,
                "in_out_qty": out_qty,
                "return_qty": ret_qty,
                "pending_return_balance": round_num(pending_balance),
                "unit": r.unit,
                "company_name": r.company_name,
                "bearer_name": r.bearer_name,
                "is_returnable": r.is_returnable,
                "expected_return_date": (
                    r.expected_return_date.isoformat() if r.expected_return_date else None
                ),
                "return_status": "Fully Returned" if is_fully_returned else (ret_status or "Open"),
                "is_overdue": is_overdue,
                "shipment_match_status": shipment_match_status,
            }
        )

    missing_fields: List[str] = []
    if not ship_rows:
        missing_fields.append("commercial_shipments_for_crosscheck")

    return ModuleResult(
        module_slug="gate_pass",
        status=DataCompleteness.FULL.value if not missing_fields else DataCompleteness.PARTIAL.value,
        missing_fields=missing_fields,
        kpis={
            "total_gate_passes": len(rows),
            "returnable_outbound_qty": round_num(total_returnable_outbound),
            "returned_qty": round_num(total_returned),
            "pending_return_balance": round_num(total_pending_return),
            "overdue_returnables_count": overdue_count,
            "shipment_mismatch_count": shipment_mismatch_count,
        },
        alerts=alerts,
        series={
            "overdue_passes": [rec for rec in records if rec["is_overdue"]],
            "shipment_mismatches": [
                rec for rec in records if rec["shipment_match_status"] in ("MISSING_SHIPMENT_PACKING_LIST", "QTY_MISMATCH")
            ],
        },
        records=records,
    )
