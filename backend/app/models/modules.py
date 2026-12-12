from datetime import date
from typing import Optional

from sqlalchemy import Boolean, Date, Float, Index, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base
from app.models.mixins import RemarksExtractedMixin, TenantMixin, TimestampMixin, generate_uuid


class DailyNPTLog(TenantMixin, RemarksExtractedMixin, TimestampMixin, Base):
    __tablename__ = "daily_npt_logs"
    __table_args__ = (
        Index("ix_daily_npt_factory_date", "factory_id", "log_date"),
        Index("ix_daily_npt_factory_style_po", "factory_id", "style_id", "po_number"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    log_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True, index=True)
    line_no: Mapped[str] = mapped_column(String(64), nullable=False)
    buyer: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    style_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, index=True)
    po_number: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, index=True)
    reason_category: Mapped[str] = mapped_column(String(128), nullable=False)
    responsible_department: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True)
    reason_detail: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    npt_minutes: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    operators_affected: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    lost_man_minutes: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    bdt_loss: Mapped[Optional[float]] = mapped_column(Float, nullable=True)


class MonthlyNPTSummary(TenantMixin, RemarksExtractedMixin, TimestampMixin, Base):
    __tablename__ = "monthly_npt_summary"
    __table_args__ = (
        Index("ix_monthly_npt_factory_ym", "factory_id", "year_month"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    year_month: Mapped[str] = mapped_column(String(7), nullable=False)  # YYYY-MM
    line_no: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    responsible_department: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    reason_category: Mapped[str] = mapped_column(String(128), nullable=False)
    total_npt_minutes: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_lost_man_minutes: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    estimated_cost_bdt: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)


class SampleTracker(TenantMixin, RemarksExtractedMixin, TimestampMixin, Base):
    __tablename__ = "sample_tracker"
    __table_args__ = (
        Index("ix_sample_tracker_factory_style_po", "factory_id", "style_id", "po_number"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    request_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True, index=True)
    target_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True, index=True)
    submission_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    bulk_sewing_start_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    buyer: Mapped[str] = mapped_column(String(128), nullable=False)
    style_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    po_number: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, index=True)
    sample_type: Mapped[str] = mapped_column(String(64), nullable=False)  # Proto, Fit, PP, TOP, Shipment
    sample_qty: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    status: Mapped[str] = mapped_column(String(64), default="PENDING", nullable=False)
    attempt_number: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    review_status: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    merchandiser: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)


class DailyAttendance(TenantMixin, RemarksExtractedMixin, TimestampMixin, Base):
    __tablename__ = "daily_attendance"
    __table_args__ = (
        Index("ix_daily_attendance_factory_date", "factory_id", "attendance_date"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    attendance_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True, index=True)
    department: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    section: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    line_no: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    category: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)  # STAFF or SEWING_LINE
    role_group: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)  # OP, ASST_OP, IM, STAFF
    total_enrolled: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    present_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    absent_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    leave_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    shifting_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    late_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    new_joiners: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    active_sewing_machines: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    absenteeism_pct: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)


class DailyProduction(TenantMixin, RemarksExtractedMixin, TimestampMixin, Base):
    __tablename__ = "daily_production"
    __table_args__ = (
        Index("ix_daily_production_factory_date", "factory_id", "production_date"),
        Index("ix_daily_production_factory_style_po", "factory_id", "style_id", "po_number"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    production_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True, index=True)
    line_no: Mapped[str] = mapped_column(String(64), nullable=False)
    buyer: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    style_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, index=True)
    po_number: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, index=True)
    smv: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    manpower: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    working_hours: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    order_qty: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    target_qty: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cutting_qty: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sewing_input_qty: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sewing_output_qty: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    wash_send_qty: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    wash_rcvd_qty: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    getup_qty: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    hangtag_qty: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    poly_qty: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    carton_qty: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    finishing_qty: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reject_qty: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    alter_qty: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    pieces_inspected: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    total_defects: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    ot_extra_output_qty: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    efficiency_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    dhu_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)


class MonthlySummaryCache(TenantMixin, TimestampMixin, Base):
    """Pre-aggregated monthly KPI cache per factory for fast Executive Dashboard loads."""
    __tablename__ = "monthly_summary_cache"
    __table_args__ = (
        Index("ix_monthly_summary_cache_factory_ym", "factory_id", "year_month"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    year_month: Mapped[str] = mapped_column(String(7), nullable=False)  # YYYY-MM
    total_sewing_output: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    avg_efficiency_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    avg_absenteeism_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    total_npt_minutes: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_ot_hours: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    total_shipped_qty: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_fob_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    avg_cut_to_ship_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    data_completeness: Mapped[str] = mapped_column(String(32), default="MISSING_SOURCE", nullable=False)
    metrics_json: Mapped[dict] = mapped_column(JSON, default=dict, nullable=False)


class CommercialOrder(TenantMixin, RemarksExtractedMixin, TimestampMixin, Base):
    __tablename__ = "commercial_orders"
    __table_args__ = (
        Index("ix_commercial_orders_factory_po", "factory_id", "po_number"),
        Index("ix_commercial_orders_factory_style", "factory_id", "style_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    order_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    ex_factory_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True, index=True)
    buyer: Mapped[str] = mapped_column(String(128), nullable=False)
    style_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    po_number: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    order_qty: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    fob_price_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    total_value_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    cm_price_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    smv: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    expected_efficiency_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    lc_number: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    order_status: Mapped[str] = mapped_column(String(64), default="OPEN", nullable=False)


class CommercialShipment(TenantMixin, RemarksExtractedMixin, TimestampMixin, Base):
    __tablename__ = "commercial_shipments"
    __table_args__ = (
        Index("ix_commercial_shipments_factory_po", "factory_id", "po_number"),
        Index("ix_commercial_shipments_factory_date", "factory_id", "shipment_date"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    shipment_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True, index=True)
    planned_ex_factory_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    buyer: Mapped[str] = mapped_column(String(128), nullable=False)
    style_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    po_number: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    invoice_no: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    shipped_qty: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    unit_fob_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    unit_cm_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    fob_value_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    ship_mode: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)  # SEA, AIR, ROAD
    destination_country: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)


class AfterShipmentReconciliation(TenantMixin, RemarksExtractedMixin, TimestampMixin, Base):
    __tablename__ = "after_shipment_reconciliation"
    __table_args__ = (
        Index("ix_after_ship_recon_factory_po", "factory_id", "po_number"),
        Index("ix_after_ship_recon_factory_style", "factory_id", "style_id"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    recon_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    buyer: Mapped[str] = mapped_column(String(128), nullable=False)
    style_id: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    po_number: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    order_qty: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cut_qty: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sewn_qty: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    shipped_qty: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    short_excess_qty: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cut_to_ship_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    order_to_ship_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    confirmed_rejects: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    leftover_qty: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    invoiced_fob_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    air_freight_or_penalty_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)


class InventoryLedger(TenantMixin, RemarksExtractedMixin, TimestampMixin, Base):
    __tablename__ = "inventory_ledger"
    __table_args__ = (
        Index("ix_inventory_ledger_factory_date", "factory_id", "txn_date"),
        Index("ix_inventory_ledger_factory_po", "factory_id", "po_number"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    txn_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True, index=True)
    item_code: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    item_name: Mapped[str] = mapped_column(String(255), nullable=False)
    category: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)  # Fabric, Trim, Accessories, Carton
    buyer: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    style_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, index=True)
    po_number: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, index=True)
    booking_qty: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    opening_stock: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    received_qty: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    issued_qty: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    floor_returns: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    balance_qty: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    allocated_stock: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    production_requirement: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    last_movement_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    unit: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    unit_cost_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)


class GatePass(TenantMixin, RemarksExtractedMixin, TimestampMixin, Base):
    __tablename__ = "gate_passes"
    __table_args__ = (
        Index("ix_gate_passes_factory_date", "factory_id", "pass_date"),
        Index("ix_gate_passes_factory_pass_no", "factory_id", "pass_no"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    pass_no: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    pass_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True, index=True)
    direction: Mapped[str] = mapped_column(String(16), nullable=False)  # IN, OUT
    description: Mapped[str] = mapped_column(Text, nullable=False)
    buyer: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    style_id: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, index=True)
    po_number: Mapped[Optional[str]] = mapped_column(String(128), nullable=True, index=True)
    in_out_qty: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    return_qty: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    unit: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    company_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    bearer_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    is_returnable: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    expected_return_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    return_status: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    goods_category: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)


class DailyOvertime(TenantMixin, RemarksExtractedMixin, TimestampMixin, Base):
    __tablename__ = "daily_overtime"
    __table_args__ = (
        Index("ix_daily_overtime_factory_date", "factory_id", "ot_date"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    ot_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True, index=True)
    department: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    section: Mapped[Optional[str]] = mapped_column(String(128), nullable=True)
    line_no: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    employee_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    ot_hours: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    approved_ot_hours: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    ot2_amount_bdt: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    eot_amount_bdt: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    basic_monthly_salary_bdt: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    ot_cost_bdt: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    ot_extra_output_qty: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    unit_cm_bdt: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    avg_ot_per_worker: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
