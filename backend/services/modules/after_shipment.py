from typing import Any, Dict, List

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import DataCompleteness
from app.models import AfterShipmentReconciliation
from services.modules.base import (
    ModuleQueryParams,
    ModuleResult,
    get_factory_settings_or_default,
    make_alert,
    missing_source_result,
    round_num,
    safe_pct,
)


def calculate_after_shipment(db: Session, params: ModuleQueryParams) -> ModuleResult:
    settings = get_factory_settings_or_default(db, params.factory_id)
    cts_threshold = float(settings.cut_to_ship_alert_pct or 97.0)

    stmt = select(AfterShipmentReconciliation).where(
        AfterShipmentReconciliation.factory_id == params.factory_id
    )
    if params.date_from:
        stmt = stmt.where(AfterShipmentReconciliation.recon_date >= params.date_from)
    if params.date_to:
        stmt = stmt.where(AfterShipmentReconciliation.recon_date <= params.date_to)
    if params.buyer:
        stmt = stmt.where(AfterShipmentReconciliation.buyer == params.buyer)
    if params.style_id:
        stmt = stmt.where(AfterShipmentReconciliation.style_id == params.style_id)
    rows = db.execute(stmt).scalars().all()

    if not rows:
        return missing_source_result("after_shipment", ["after_shipment_reconciliation"])

    total_order = 0
    total_cut = 0
    total_shipped = 0
    total_rejects = 0
    total_leftover = 0
    total_unaccounted = 0
    total_invoiced_fob = 0.0
    total_penalties = 0.0

    used_rmks_fallback = False
    has_fob_financials = False
    alerts: List[Dict[str, Any]] = []
    records: List[Dict[str, Any]] = []

    for r in rows:
        order_q = int(r.order_qty or 0)
        cut_q = int(r.cut_qty or 0)

        # Fallback: auto-use extracted_shipped_qty & extracted_reject_qty from RMKS when export cols absent
        if (r.shipped_qty is None or r.shipped_qty == 0) and r.extracted_shipped_qty is not None:
            ship_q = int(r.extracted_shipped_qty)
            used_rmks_fallback = True
        else:
            ship_q = int(r.shipped_qty or 0)

        if r.confirmed_rejects is not None:
            rej_q = int(r.confirmed_rejects)
        elif r.extracted_reject_qty is not None:
            rej_q = int(r.extracted_reject_qty)
            used_rmks_fallback = True
        else:
            rej_q = 0

        leftover_q = int(r.leftover_qty or 0)
        unaccounted = cut_q - (ship_q + rej_q + leftover_q)

        o2s_pct = safe_pct(ship_q, order_q)
        c2s_pct = safe_pct(ship_q, cut_q)

        invoiced = float(r.invoiced_fob_usd) if r.invoiced_fob_usd is not None else None
        penalty = float(r.air_freight_or_penalty_usd or 0.0)
        net_real = None
        if invoiced is not None:
            has_fob_financials = True
            net_real = round_num(invoiced - penalty)
            total_invoiced_fob += invoiced
            total_penalties += penalty

        total_order += order_q
        total_cut += cut_q
        total_shipped += ship_q
        total_rejects += rej_q
        total_leftover += leftover_q
        total_unaccounted += unaccounted

        if c2s_pct is not None and c2s_pct < cts_threshold:
            alerts.append(
                make_alert(
                    code="LOW_CUT_TO_SHIP",
                    severity="HIGH",
                    message=(
                        f"PO {r.po_number} ({r.buyer}/{r.style_id}) cut-to-ship is {c2s_pct}% "
                        f"(< {cts_threshold}% threshold)."
                    ),
                    entity=r.po_number,
                    value=c2s_pct,
                    threshold=cts_threshold,
                )
            )
        if unaccounted > 0:
            alerts.append(
                make_alert(
                    code="UNACCOUNTED_GARMENTS",
                    severity="MEDIUM",
                    message=f"PO {r.po_number} has {unaccounted} unaccounted cut garments.",
                    entity=r.po_number,
                    value=unaccounted,
                    threshold=0,
                )
            )

        records.append(
            {
                "id": r.id,
                "recon_date": r.recon_date.isoformat() if r.recon_date else None,
                "buyer": r.buyer,
                "style_id": r.style_id,
                "po_number": r.po_number,
                "order_qty": order_q,
                "cut_qty": cut_q,
                "shipped_qty": ship_q,
                "confirmed_rejects": rej_q,
                "leftover_qty": leftover_q,
                "unaccounted_garments": unaccounted,
                "order_to_ship_pct": o2s_pct,
                "cut_to_ship_pct": c2s_pct,
                "invoiced_fob_usd": round_num(invoiced),
                "air_freight_or_penalty_usd": round_num(penalty) if has_fob_financials else None,
                "net_realization_usd": net_real,
                "rmks_fallback_used": used_rmks_fallback,
            }
        )

    missing_fields: List[str] = []
    if used_rmks_fallback:
        missing_fields.append("dedicated_shipped_or_reject_columns_using_rmks")
    if not has_fob_financials:
        missing_fields.append("invoiced_fob_usd")

    return ModuleResult(
        module_slug="after_shipment",
        status=DataCompleteness.FULL.value if not missing_fields else DataCompleteness.PARTIAL.value,
        missing_fields=missing_fields,
        kpis={
            "order_qty": total_order,
            "total_cut_qty": total_cut,
            "shipped_qty": total_shipped,
            "confirmed_rejects": total_rejects,
            "logged_leftover_stock": total_leftover,
            "unaccounted_garments": total_unaccounted,
            "order_to_ship_pct": safe_pct(total_shipped, total_order),
            "cut_to_ship_pct": safe_pct(total_shipped, total_cut),
            "cut_to_ship_alert_threshold_pct": cts_threshold,
            "invoiced_fob_usd": round_num(total_invoiced_fob) if has_fob_financials else None,
            "air_freight_or_penalty_usd": round_num(total_penalties) if has_fob_financials else None,
            "net_realization_usd": round_num(total_invoiced_fob - total_penalties) if has_fob_financials else None,
        },
        alerts=alerts,
        series={"by_po": records},
        records=records,
    )
