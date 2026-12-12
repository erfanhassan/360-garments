from datetime import datetime, timezone
import hashlib
import re
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import MODULE_TARGET_FIELDS
from app.models import ColumnMapping, IngestionLog, MODULE_MODEL_MAP
from app.parsers import (
    extract_remarks_fields,
    normalize_date,
    normalize_line_no,
    normalize_po_number,
    normalize_style_id,
    normalize_year_month,
)


# Common real-world RMG factory column header aliases -> internal field names
FIELD_ALIASES: Dict[str, List[str]] = {
    "log_date": ["date", "log date", "npt date", "entry date"],
    "production_date": ["date", "prod date", "production date", "sewing date"],
    "attendance_date": ["date", "att date", "attendance date"],
    "ot_date": ["date", "ot date", "overtime date"],
    "shipment_date": ["date", "ship date", "shipment date", "ex factory", "ex-factory"],
    "order_date": ["order date", "po date", "receive date"],
    "ex_factory_date": ["ex factory", "ex-factory", "ex factory date", "ship date", "delivery date"],
    "recon_date": ["date", "recon date", "reconciliation date"],
    "txn_date": ["date", "txn date", "transaction date", "store date"],
    "pass_date": ["date", "pass date", "gate pass date"],
    "request_date": ["date", "req date", "request date"],
    "submission_date": ["sub date", "submission date", "submit date"],
    "year_month": ["month", "year month", "year_month", "period"],
    "line_no": ["line", "line no", "line no.", "line_no", "line name", "sewing line"],
    "buyer": ["buyer", "buyer name", "customer", "client"],
    "style_id": ["style", "style no", "style no.", "style id", "style_id", "style name"],
    "po_number": ["po", "po no", "po no.", "po number", "po_number", "order no", "order no."],
    "remarks": ["rmks", "remarks", "remark", "note", "notes", "comments"],
    "sewing_output_qty": ["sewing output", "output", "output qty", "sewing qty", "sew qty", "production", "prod qty"],
    "target_qty": ["target", "target qty", "day target"],
    "cutting_qty": ["cut", "cut qty", "cutting", "cutting qty"],
    "finishing_qty": ["finish", "finishing", "finishing qty", "pack qty"],
    "reject_qty": ["reject", "reject qty", "rej", "rej qty"],
    "alter_qty": ["alter", "alter qty", "defect", "defect qty"],
    "smv": ["smv", "sam"],
    "manpower": ["mp", "manpower", "operators", "op", "workers"],
    "working_hours": ["hours", "working hours", "work hrs", "hrs"],
    "efficiency_pct": ["eff", "eff%", "efficiency", "efficiency %", "efficiency_pct"],
    "dhu_pct": ["dhu", "dhu%", "dhu %"],
    "npt_minutes": ["npt", "npt min", "npt mins", "npt minutes", "lost min", "downtime"],
    "reason_category": ["reason", "npt reason", "reason category", "category", "cause"],
    "reason_detail": ["detail", "reason detail", "description"],
    "operators_affected": ["operators", "operators affected", "mp affected", "workers"],
    "lost_man_minutes": ["lost man min", "lost man minutes", "man minutes", "total lost min"],
    "total_npt_minutes": ["total npt", "total npt minutes", "npt minutes"],
    "total_lost_man_minutes": ["total lost man minutes", "lost man minutes"],
    "estimated_cost_bdt": ["cost", "cost bdt", "estimated cost", "loss bdt"],
    "total_enrolled": ["enrolled", "total enrolled", "total manpower", "strength", "headcount"],
    "present_count": ["present", "present count", "total present"],
    "absent_count": ["absent", "absent count", "total absent"],
    "leave_count": ["leave", "leave count", "on leave"],
    "late_count": ["late", "late count"],
    "absenteeism_pct": ["absent%", "absent %", "absenteeism", "absenteeism %", "absenteeism_pct"],
    "department": ["dept", "department"],
    "section": ["sec", "section"],
    "order_qty": ["order qty", "ord qty", "po qty", "qty"],
    "fob_price_usd": ["fob", "fob price", "unit price", "fob usd"],
    "total_value_usd": ["total value", "fob value", "order value", "value usd"],
    "cm_price_usd": ["cm", "cm price", "cm usd"],
    "lc_number": ["lc", "lc no", "lc number", "master lc"],
    "order_status": ["status", "order status"],
    "invoice_no": ["invoice", "invoice no", "inv no"],
    "shipped_qty": ["shipped", "shipped qty", "ship qty", "shipment qty"],
    "fob_value_usd": ["fob value", "invoice value", "value usd"],
    "ship_mode": ["mode", "ship mode", "shipment mode"],
    "destination_country": ["destination", "country", "dest"],
    "cut_qty": ["cut", "cut qty", "cutting qty"],
    "sewn_qty": ["sewn", "sewn qty", "sewing qty"],
    "short_excess_qty": ["short excess", "short/excess", "variance"],
    "cut_to_ship_pct": ["cut to ship", "cut to ship %", "cut-to-ship", "cut_to_ship_pct"],
    "order_to_ship_pct": ["order to ship", "order to ship %", "order-to-ship"],
    "leftover_qty": ["leftover", "leftover qty", "balance qty"],
    "item_code": ["item code", "code", "sku"],
    "item_name": ["item", "item name", "material", "description"],
    "category": ["category", "item category", "group"],
    "received_qty": ["received", "receive qty", "in qty", "rcv qty"],
    "issued_qty": ["issued", "issue qty", "out qty"],
    "balance_qty": ["balance", "stock", "closing balance"],
    "unit": ["unit", "uom"],
    "unit_cost_usd": ["unit cost", "rate", "price"],
    "pass_no": ["pass no", "pass no.", "gate pass", "gp no", "sl no"],
    "direction": ["in/out", "direction", "type", "in out"],
    "description": ["description", "item description", "particulars", "items"],
    "in_out_qty": ["in/out qty", "qty", "quantity", "in out qty"],
    "return_qty": ["return qty", "ret qty", "return"],
    "company_name": ["company", "company name", "party", "party name", "supplier"],
    "bearer_name": ["bearer", "bearer name", "carried by", "person"],
    "is_returnable": ["returnable", "is returnable"],
    "employee_count": ["employees", "employee count", "workers", "ot manpower"],
    "ot_hours": ["ot", "ot hrs", "ot hours", "overtime hours"],
    "ot_cost_bdt": ["ot cost", "ot cost bdt", "ot amount", "amount bdt"],
    "avg_ot_per_worker": ["avg ot", "avg ot hrs"],
    "sample_type": ["sample type", "type", "stage"],
    "sample_qty": ["sample qty", "qty", "pcs"],
    "status": ["status", "approval status"],
    "merchandiser": ["merchandiser", "merchant", "concern"],
}


def compute_sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _norm_header(h: str) -> str:
    return re.sub(r"[\s_\-\.]+", " ", str(h).strip().lower()).strip()


def auto_suggest_mapping(
    source_columns: List[str], module_name: str
) -> Dict[str, str]:
    """
    Auto-map external source columns to internal target fields for the given module.
    Returns { internal_field: source_column }.
    """
    target_fields = MODULE_TARGET_FIELDS.get(module_name, [])
    norm_to_orig = {_norm_header(c): c for c in source_columns}
    mapping: Dict[str, str] = {}

    for field_meta in target_fields:
        internal = field_meta["name"]
        # 1. Exact normalized match
        norm_internal = _norm_header(internal)
        if norm_internal in norm_to_orig:
            mapping[internal] = norm_to_orig[norm_internal]
            continue

        # 2. Alias exact match
        aliases = FIELD_ALIASES.get(internal, [])
        matched = None
        for alias in aliases:
            if _norm_header(alias) in norm_to_orig:
                matched = norm_to_orig[_norm_header(alias)]
                break

        # 3. Substring match fallback
        if not matched:
            for alias in aliases:
                na = _norm_header(alias)
                if len(na) < 3:
                    continue
                for norm_col, orig_col in norm_to_orig.items():
                    if na in norm_col and orig_col not in mapping.values():
                        matched = orig_col
                        break
                if matched:
                    break

        if matched:
            mapping[internal] = matched

    return mapping


def _coerce_int(val: Any) -> Optional[int]:
    if val is None or val == "":
        return None
    if isinstance(val, bool):
        return int(val)
    if isinstance(val, (int, float)):
        return int(round(val))
    cleaned = re.sub(r"[,%\s]", "", str(val))
    cleaned = re.sub(r"(?:pcs?\.?|units?)$", "", cleaned, flags=re.IGNORECASE)
    if not cleaned:
        return None
    try:
        return int(round(float(cleaned)))
    except ValueError:
        return None


def _coerce_float(val: Any) -> Optional[float]:
    if val is None or val == "":
        return None
    if isinstance(val, bool):
        return float(val)
    if isinstance(val, (int, float)):
        return float(val)
    cleaned = re.sub(r"[,%\s$]", "", str(val))
    cleaned = re.sub(r"(?:bdt|usd|hrs?|mins?)$", "", cleaned, flags=re.IGNORECASE)
    if not cleaned:
        return None
    try:
        return float(cleaned)
    except ValueError:
        return None


def _coerce_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if val is None:
        return False
    return str(val).strip().lower() in {"true", "1", "yes", "y", "returnable"}


def normalize_row_for_module(
    raw_row: Dict[str, Any],
    module_name: str,
    mapping: Dict[str, str],
    date_format_hint: Optional[str] = "DMY",
) -> Tuple[Dict[str, Any], List[str]]:
    """
    Transform a single raw row into normalized internal fields for `module_name`:
    - Applies column mapping
    - Normalizes dates (YYYY-MM-DD) & collects warnings
    - Normalizes po_number, style_id, line_no join keys
    - Extracts structured RMKS fields (shipped, reject, rewash, is_subcontract)
    """
    target_fields = MODULE_TARGET_FIELDS.get(module_name, [])
    field_types = {f["name"]: f["type"] for f in target_fields}

    normalized: Dict[str, Any] = {}
    warnings: List[str] = []

    for internal_field, ftype in field_types.items():
        source_col = mapping.get(internal_field)
        raw_val = raw_row.get(source_col) if source_col else raw_row.get(internal_field)

        if internal_field == "po_number":
            normalized[internal_field] = normalize_po_number(raw_val)
        elif internal_field == "style_id":
            normalized[internal_field] = normalize_style_id(raw_val)
        elif internal_field == "line_no":
            normalized[internal_field] = normalize_line_no(raw_val)
        elif internal_field == "year_month":
            ym, w = normalize_year_month(raw_val)
            normalized[internal_field] = ym
            if w:
                warnings.append(w)
        elif ftype == "date":
            dres = normalize_date(raw_val, date_format_hint=date_format_hint)
            normalized[internal_field] = dres.value
            if dres.warning:
                warnings.append(dres.warning)
        elif ftype == "int":
            normalized[internal_field] = _coerce_int(raw_val)
        elif ftype == "float":
            normalized[internal_field] = _coerce_float(raw_val)
        elif ftype == "bool":
            normalized[internal_field] = _coerce_bool(raw_val)
        else:
            normalized[internal_field] = str(raw_val).strip() if raw_val is not None and str(raw_val).strip() != "" else None

    # Remarks NLP/Regex extraction
    rmks_text = normalized.get("remarks")
    extracted = extract_remarks_fields(rmks_text)
    normalized["extracted_shipped_qty"] = extracted.extracted_shipped_qty
    normalized["extracted_reject_qty"] = extracted.extracted_reject_qty
    normalized["extracted_rewash_qty"] = extracted.extracted_rewash_qty
    normalized["is_subcontract"] = extracted.is_subcontract

    if warnings:
        normalized["date_warning"] = "; ".join(warnings)[:250]

    # Module-specific sensible defaults / derived metrics
    _apply_module_defaults(module_name, normalized)
    return normalized, warnings


def _apply_module_defaults(module_name: str, row: Dict[str, Any]) -> None:
    if module_name == "daily_npt_logs":
        row["line_no"] = row.get("line_no") or "UNASSIGNED"
        row["reason_category"] = row.get("reason_category") or "UNSPECIFIED"
        row["npt_minutes"] = row.get("npt_minutes") or 0.0
        row["operators_affected"] = row.get("operators_affected") or 1
        if not row.get("lost_man_minutes"):
            row["lost_man_minutes"] = float(row["npt_minutes"]) * int(row["operators_affected"])
    elif module_name == "monthly_npt_summary":
        row["year_month"] = row.get("year_month") or datetime.now(timezone.utc).strftime("%Y-%m")
        row["reason_category"] = row.get("reason_category") or "UNSPECIFIED"
        row["total_npt_minutes"] = row.get("total_npt_minutes") or 0.0
        row["total_lost_man_minutes"] = row.get("total_lost_man_minutes") or 0.0
        row["estimated_cost_bdt"] = row.get("estimated_cost_bdt") or 0.0
    elif module_name == "sample_tracker":
        row["buyer"] = row.get("buyer") or "UNKNOWN"
        row["style_id"] = row.get("style_id") or "UNKNOWN"
        row["sample_type"] = row.get("sample_type") or "PROTO"
        row["sample_qty"] = row.get("sample_qty") or 1
        row["status"] = row.get("status") or "PENDING"
    elif module_name == "daily_attendance":
        enrolled = row.get("total_enrolled") or 0
        present = row.get("present_count") or 0
        absent = row.get("absent_count")
        if absent is None:
            absent = max(0, enrolled - present)
        row["total_enrolled"] = enrolled
        row["present_count"] = present
        row["absent_count"] = absent
        row["leave_count"] = row.get("leave_count") or 0
        row["late_count"] = row.get("late_count") or 0
        if row.get("absenteeism_pct") is None:
            row["absenteeism_pct"] = round((absent / enrolled) * 100.0, 2) if enrolled > 0 else 0.0
    elif module_name == "daily_production":
        row["line_no"] = row.get("line_no") or "UNASSIGNED"
        for k in ("target_qty", "cutting_qty", "sewing_output_qty", "finishing_qty", "reject_qty", "alter_qty"):
            row[k] = row.get(k) or 0
    elif module_name == "commercial_orders":
        row["buyer"] = row.get("buyer") or "UNKNOWN"
        row["style_id"] = row.get("style_id") or "UNKNOWN"
        row["po_number"] = row.get("po_number") or "UNKNOWN"
        row["order_qty"] = row.get("order_qty") or 0
        row["order_status"] = row.get("order_status") or "OPEN"
    elif module_name == "commercial_shipments":
        row["buyer"] = row.get("buyer") or "UNKNOWN"
        row["style_id"] = row.get("style_id") or "UNKNOWN"
        row["po_number"] = row.get("po_number") or "UNKNOWN"
        row["shipped_qty"] = row.get("shipped_qty") or 0
    elif module_name == "after_shipment_reconciliation":
        row["buyer"] = row.get("buyer") or "UNKNOWN"
        row["style_id"] = row.get("style_id") or "UNKNOWN"
        row["po_number"] = row.get("po_number") or "UNKNOWN"
        for k in ("order_qty", "cut_qty", "sewn_qty", "shipped_qty", "short_excess_qty", "leftover_qty"):
            row[k] = row.get(k) or 0
        if row.get("cut_to_ship_pct") is None and row["cut_qty"] > 0:
            row["cut_to_ship_pct"] = round((row["shipped_qty"] / row["cut_qty"]) * 100.0, 2)
    elif module_name == "inventory_ledger":
        row["item_name"] = row.get("item_name") or "UNSPECIFIED ITEM"
        for k in ("received_qty", "issued_qty", "balance_qty"):
            row[k] = row.get(k) or 0.0
    elif module_name == "gate_passes":
        row["pass_no"] = row.get("pass_no") or "GP-AUTO"
        direction = (row.get("direction") or "OUT").upper()
        row["direction"] = "IN" if "IN" in direction and "OUT" not in direction else "OUT"
        row["description"] = row.get("description") or "Unspecified goods"
        row["in_out_qty"] = row.get("in_out_qty") or 0.0
        row["return_qty"] = row.get("return_qty") or 0.0
        row["is_returnable"] = bool(row.get("is_returnable", False))
    elif module_name == "daily_overtime":
        row["employee_count"] = row.get("employee_count") or 0
        row["ot_hours"] = row.get("ot_hours") or 0.0
        row["ot_cost_bdt"] = row.get("ot_cost_bdt") or 0.0


def ingest_rows(
    db: Session,
    factory_id: str,
    module_name: str,
    connector_type: str,
    rows: List[Dict[str, Any]],
    source_name: Optional[str] = None,
    connection_id: Optional[str] = None,
    explicit_mapping: Optional[Dict[str, str]] = None,
    file_checksum: Optional[str] = None,
    deduplicate: bool = False,
    date_format_hint: Optional[str] = "DMY",
) -> IngestionLog:
    """
    Unified multi-tenant ingestion entry point for all 5 connector channels.
    """
    if module_name not in MODULE_MODEL_MAP:
        raise ValueError(f"Unsupported module_name: '{module_name}'")

    started_at = datetime.now(timezone.utc)

    # Checksum deduplication (primarily for Option C Folder/SFTP/Cloud Sync & Option D)
    if deduplicate and file_checksum:
        existing = db.execute(
            select(IngestionLog).where(
                IngestionLog.factory_id == factory_id,
                IngestionLog.file_checksum == file_checksum,
                IngestionLog.status.in_(["SUCCESS", "PARTIAL"]),
            )
        ).scalar_one_or_none()
        if existing:
            dup_log = IngestionLog(
                factory_id=factory_id,
                connection_id=connection_id,
                connector_type=connector_type,
                module_name=module_name,
                source_name=source_name,
                file_checksum=file_checksum,
                status="DUPLICATE_SKIPPED",
                rows_received=len(rows),
                rows_ingested=0,
                rows_skipped=len(rows),
                warnings_json=[f"Skipped duplicate checksum matching log {existing.id}"],
                started_at=started_at,
                completed_at=datetime.now(timezone.utc),
            )
            db.add(dup_log)
            db.commit()
            db.refresh(dup_log)
            return dup_log

    # Resolve mapping: explicit > saved DB ColumnMapping > auto_suggest_mapping
    mapping = explicit_mapping
    if not mapping:
        saved = db.execute(
            select(ColumnMapping)
            .where(
                ColumnMapping.factory_id == factory_id,
                ColumnMapping.module_name == module_name,
                ColumnMapping.is_active.is_(True),
            )
            .order_by(ColumnMapping.updated_at.desc())
            .limit(1)
        ).scalar_one_or_none()
        if saved and saved.mapping_json:
            mapping = saved.mapping_json
            if not date_format_hint and saved.date_format_hint:
                date_format_hint = saved.date_format_hint
        elif rows:
            mapping = auto_suggest_mapping(list(rows[0].keys()), module_name)
        else:
            mapping = {}

    log = IngestionLog(
        factory_id=factory_id,
        connection_id=connection_id,
        connector_type=connector_type,
        module_name=module_name,
        source_name=source_name,
        file_checksum=file_checksum,
        status="RUNNING",
        rows_received=len(rows),
        started_at=started_at,
    )
    db.add(log)
    db.flush()

    model_cls = MODULE_MODEL_MAP[module_name]
    all_warnings: List[str] = []
    ingested_count = 0
    skipped_count = 0

    try:
        for idx, raw_row in enumerate(rows):
            if not isinstance(raw_row, dict) or not any(v is not None and str(v).strip() != "" for v in raw_row.values()):
                skipped_count += 1
                continue

            norm_data, row_warnings = normalize_row_for_module(
                raw_row, module_name, mapping, date_format_hint=date_format_hint
            )
            if row_warnings:
                all_warnings.extend([f"Row {idx + 1}: {w}" for w in row_warnings])

            record = model_cls(
                factory_id=factory_id,
                ingestion_log_id=log.id,
                **norm_data,
            )
            db.add(record)
            ingested_count += 1

        log.rows_ingested = ingested_count
        log.rows_skipped = skipped_count
        log.warnings_json = all_warnings[:100]
        log.status = "PARTIAL" if (all_warnings and ingested_count > 0) else ("SUCCESS" if ingested_count > 0 else "PARTIAL")
        log.completed_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(log)
        return log
    except Exception as exc:
        db.rollback()
        failed_log = IngestionLog(
            factory_id=factory_id,
            connection_id=connection_id,
            connector_type=connector_type,
            module_name=module_name,
            source_name=source_name,
            file_checksum=file_checksum,
            status="FAILED",
            rows_received=len(rows),
            rows_ingested=0,
            rows_skipped=len(rows),
            error_message=str(exc),
            started_at=started_at,
            completed_at=datetime.now(timezone.utc),
        )
        db.add(failed_log)
        db.commit()
        db.refresh(failed_log)
        raise
