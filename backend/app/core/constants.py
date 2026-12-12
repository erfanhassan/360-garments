from enum import Enum
from typing import Dict, List


class UserRole(str, Enum):
    OWNER = "OWNER"
    MANAGER = "MANAGER"
    IE_ADMIN = "IE_ADMIN"
    VIEWER = "VIEWER"


class DataCompleteness(str, Enum):
    FULL = "FULL"
    PARTIAL = "PARTIAL"
    MISSING_SOURCE = "MISSING_SOURCE"


class ConnectorType(str, Enum):
    SQL_DIRECT = "SQL_DIRECT"            # Option A
    WEBHOOK_PUSH = "WEBHOOK_PUSH"        # Option B
    FOLDER_SFTP_CLOUD = "FOLDER_SFTP_CLOUD"  # Option C
    FILE_UPLOAD = "FILE_UPLOAD"          # Option D
    VISION_OCR = "VISION_OCR"            # Option E


class ModuleName(str, Enum):
    DAILY_NPT = "daily_npt_logs"
    MONTHLY_NPT = "monthly_npt_summary"
    SAMPLE_TRACKER = "sample_tracker"
    DAILY_ATTENDANCE = "daily_attendance"
    DAILY_PRODUCTION = "daily_production"
    COMMERCIAL_ORDERS = "commercial_orders"
    COMMERCIAL_SHIPMENTS = "commercial_shipments"
    AFTER_SHIPMENT_RECON = "after_shipment_reconciliation"
    INVENTORY_LEDGER = "inventory_ledger"
    GATE_PASSES = "gate_passes"
    DAILY_OVERTIME = "daily_overtime"


ALL_MODULES: List[str] = [m.value for m in ModuleName]


# Target schema metadata for Visual Column Mapper, auto-mapping, and validation
MODULE_TARGET_FIELDS: Dict[str, List[Dict[str, str]]] = {
    ModuleName.DAILY_NPT.value: [
        {"name": "log_date", "type": "date", "required": "true"},
        {"name": "line_no", "type": "string", "required": "true"},
        {"name": "buyer", "type": "string", "required": "false"},
        {"name": "style_id", "type": "string", "required": "false"},
        {"name": "po_number", "type": "string", "required": "false"},
        {"name": "reason_category", "type": "string", "required": "true"},
        {"name": "reason_detail", "type": "string", "required": "false"},
        {"name": "npt_minutes", "type": "float", "required": "true"},
        {"name": "operators_affected", "type": "int", "required": "false"},
        {"name": "lost_man_minutes", "type": "float", "required": "false"},
        {"name": "remarks", "type": "string", "required": "false"},
    ],
    ModuleName.MONTHLY_NPT.value: [
        {"name": "year_month", "type": "string", "required": "true"},
        {"name": "line_no", "type": "string", "required": "false"},
        {"name": "reason_category", "type": "string", "required": "true"},
        {"name": "total_npt_minutes", "type": "float", "required": "true"},
        {"name": "total_lost_man_minutes", "type": "float", "required": "false"},
        {"name": "estimated_cost_bdt", "type": "float", "required": "false"},
        {"name": "remarks", "type": "string", "required": "false"},
    ],
    ModuleName.SAMPLE_TRACKER.value: [
        {"name": "request_date", "type": "date", "required": "true"},
        {"name": "submission_date", "type": "date", "required": "false"},
        {"name": "buyer", "type": "string", "required": "true"},
        {"name": "style_id", "type": "string", "required": "true"},
        {"name": "po_number", "type": "string", "required": "false"},
        {"name": "sample_type", "type": "string", "required": "true"},
        {"name": "sample_qty", "type": "int", "required": "false"},
        {"name": "status", "type": "string", "required": "true"},
        {"name": "merchandiser", "type": "string", "required": "false"},
        {"name": "remarks", "type": "string", "required": "false"},
    ],
    ModuleName.DAILY_ATTENDANCE.value: [
        {"name": "attendance_date", "type": "date", "required": "true"},
        {"name": "department", "type": "string", "required": "false"},
        {"name": "section", "type": "string", "required": "false"},
        {"name": "line_no", "type": "string", "required": "false"},
        {"name": "total_enrolled", "type": "int", "required": "true"},
        {"name": "present_count", "type": "int", "required": "true"},
        {"name": "absent_count", "type": "int", "required": "false"},
        {"name": "leave_count", "type": "int", "required": "false"},
        {"name": "late_count", "type": "int", "required": "false"},
        {"name": "absenteeism_pct", "type": "float", "required": "false"},
        {"name": "remarks", "type": "string", "required": "false"},
    ],
    ModuleName.DAILY_PRODUCTION.value: [
        {"name": "production_date", "type": "date", "required": "true"},
        {"name": "line_no", "type": "string", "required": "true"},
        {"name": "buyer", "type": "string", "required": "false"},
        {"name": "style_id", "type": "string", "required": "false"},
        {"name": "po_number", "type": "string", "required": "false"},
        {"name": "smv", "type": "float", "required": "false"},
        {"name": "manpower", "type": "int", "required": "false"},
        {"name": "working_hours", "type": "float", "required": "false"},
        {"name": "target_qty", "type": "int", "required": "false"},
        {"name": "cutting_qty", "type": "int", "required": "false"},
        {"name": "sewing_output_qty", "type": "int", "required": "true"},
        {"name": "finishing_qty", "type": "int", "required": "false"},
        {"name": "reject_qty", "type": "int", "required": "false"},
        {"name": "alter_qty", "type": "int", "required": "false"},
        {"name": "efficiency_pct", "type": "float", "required": "false"},
        {"name": "dhu_pct", "type": "float", "required": "false"},
        {"name": "remarks", "type": "string", "required": "false"},
    ],
    ModuleName.COMMERCIAL_ORDERS.value: [
        {"name": "order_date", "type": "date", "required": "false"},
        {"name": "ex_factory_date", "type": "date", "required": "false"},
        {"name": "buyer", "type": "string", "required": "true"},
        {"name": "style_id", "type": "string", "required": "true"},
        {"name": "po_number", "type": "string", "required": "true"},
        {"name": "order_qty", "type": "int", "required": "true"},
        {"name": "fob_price_usd", "type": "float", "required": "false"},
        {"name": "total_value_usd", "type": "float", "required": "false"},
        {"name": "cm_price_usd", "type": "float", "required": "false"},
        {"name": "lc_number", "type": "string", "required": "false"},
        {"name": "order_status", "type": "string", "required": "false"},
        {"name": "remarks", "type": "string", "required": "false"},
    ],
    ModuleName.COMMERCIAL_SHIPMENTS.value: [
        {"name": "shipment_date", "type": "date", "required": "true"},
        {"name": "buyer", "type": "string", "required": "true"},
        {"name": "style_id", "type": "string", "required": "true"},
        {"name": "po_number", "type": "string", "required": "true"},
        {"name": "invoice_no", "type": "string", "required": "false"},
        {"name": "shipped_qty", "type": "int", "required": "true"},
        {"name": "fob_value_usd", "type": "float", "required": "false"},
        {"name": "ship_mode", "type": "string", "required": "false"},
        {"name": "destination_country", "type": "string", "required": "false"},
        {"name": "remarks", "type": "string", "required": "false"},
    ],
    ModuleName.AFTER_SHIPMENT_RECON.value: [
        {"name": "recon_date", "type": "date", "required": "false"},
        {"name": "buyer", "type": "string", "required": "true"},
        {"name": "style_id", "type": "string", "required": "true"},
        {"name": "po_number", "type": "string", "required": "true"},
        {"name": "order_qty", "type": "int", "required": "false"},
        {"name": "cut_qty", "type": "int", "required": "false"},
        {"name": "sewn_qty", "type": "int", "required": "false"},
        {"name": "shipped_qty", "type": "int", "required": "false"},
        {"name": "short_excess_qty", "type": "int", "required": "false"},
        {"name": "cut_to_ship_pct", "type": "float", "required": "false"},
        {"name": "order_to_ship_pct", "type": "float", "required": "false"},
        {"name": "leftover_qty", "type": "int", "required": "false"},
        {"name": "remarks", "type": "string", "required": "false"},
    ],
    ModuleName.INVENTORY_LEDGER.value: [
        {"name": "txn_date", "type": "date", "required": "true"},
        {"name": "item_code", "type": "string", "required": "false"},
        {"name": "item_name", "type": "string", "required": "true"},
        {"name": "category", "type": "string", "required": "false"},
        {"name": "buyer", "type": "string", "required": "false"},
        {"name": "style_id", "type": "string", "required": "false"},
        {"name": "po_number", "type": "string", "required": "false"},
        {"name": "received_qty", "type": "float", "required": "false"},
        {"name": "issued_qty", "type": "float", "required": "false"},
        {"name": "balance_qty", "type": "float", "required": "false"},
        {"name": "unit", "type": "string", "required": "false"},
        {"name": "unit_cost_usd", "type": "float", "required": "false"},
        {"name": "remarks", "type": "string", "required": "false"},
    ],
    ModuleName.GATE_PASSES.value: [
        {"name": "pass_no", "type": "string", "required": "true"},
        {"name": "pass_date", "type": "date", "required": "true"},
        {"name": "direction", "type": "string", "required": "true"},
        {"name": "description", "type": "string", "required": "true"},
        {"name": "buyer", "type": "string", "required": "false"},
        {"name": "style_id", "type": "string", "required": "false"},
        {"name": "po_number", "type": "string", "required": "false"},
        {"name": "in_out_qty", "type": "float", "required": "true"},
        {"name": "return_qty", "type": "float", "required": "false"},
        {"name": "unit", "type": "string", "required": "false"},
        {"name": "company_name", "type": "string", "required": "false"},
        {"name": "bearer_name", "type": "string", "required": "false"},
        {"name": "is_returnable", "type": "bool", "required": "false"},
        {"name": "remarks", "type": "string", "required": "false"},
    ],
    ModuleName.DAILY_OVERTIME.value: [
        {"name": "ot_date", "type": "date", "required": "true"},
        {"name": "department", "type": "string", "required": "false"},
        {"name": "section", "type": "string", "required": "false"},
        {"name": "line_no", "type": "string", "required": "false"},
        {"name": "employee_count", "type": "int", "required": "false"},
        {"name": "ot_hours", "type": "float", "required": "true"},
        {"name": "ot_cost_bdt", "type": "float", "required": "false"},
        {"name": "avg_ot_per_worker", "type": "float", "required": "false"},
        {"name": "remarks", "type": "string", "required": "false"},
    ],
}
