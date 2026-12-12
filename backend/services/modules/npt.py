from collections import defaultdict
from datetime import date
from typing import Any, Dict, List

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import DataCompleteness
from app.models import DailyAttendance, DailyNPTLog, DailyProduction, MonthlyNPTSummary
from services.modules.base import (
    ModuleQueryParams,
    ModuleResult,
    get_factory_settings_or_default,
    make_alert,
    missing_source_result,
    round_num,
    safe_pct,
)

NPT_DEPARTMENTS = [
    "MERCHANT",
    "STORE",
    "CAD",
    "TECHNICAL",
    "CUTTING",
    "MECHANIC",
    "QUALITY",
    "ELECTRICAL",
    "UTILITY",
    "HR & ADMIN",
]


def _normalize_department(raw: str | None, reason: str | None) -> str:
    candidate = (raw or "").strip().upper()
    if candidate in NPT_DEPARTMENTS:
        return candidate
    text = f"{raw or ''} {reason or ''}".upper()
    if any(k in text for k in ("MECH", "MACHINE", "NEEDLE", "MOTOR", "BREAKDOWN")):
        return "MECHANIC"
    if any(k in text for k in ("CUT", "BUNDLE", "INPUT")):
        return "CUTTING"
    if any(k in text for k in ("STORE", "FABRIC", "TRIM", "ACCESSOR")):
        return "STORE"
    if any(k in text for k in ("MERCH", "APPROVAL", "BUYER")):
        return "MERCHANT"
    if any(k in text for k in ("CAD", "PATTERN", "MARKER")):
        return "CAD"
    if any(k in text for k in ("TECH", "SAMPLE", "LAYOUT")):
        return "TECHNICAL"
    if any(k in text for k in ("QUAL", "QC", "ALTER", "DEFECT")):
        return "QUALITY"
    if any(k in text for k in ("ELEC", "POWER", "GENERATOR")):
        return "ELECTRICAL"
    if any(k in text for k in ("UTIL", "STEAM", "BOILER", "AIR", "COMPRESSOR")):
        return "UTILITY"
    if any(k in text for k in ("HR", "ADMIN", "ABSENT", "MANPOWER")):
        return "HR & ADMIN"
    return candidate or "TECHNICAL"


def calculate_npt(db: Session, params: ModuleQueryParams) -> ModuleResult:
    settings = get_factory_settings_or_default(db, params.factory_id)
    cost_per_min = float(settings.cost_per_minute_bdt or 4.5)

    # 1. Fetch line-level daily_npt_logs
    stmt = select(DailyNPTLog).where(DailyNPTLog.factory_id == params.factory_id)
    if params.date_from:
        stmt = stmt.where(DailyNPTLog.log_date >= params.date_from)
    if params.date_to:
        stmt = stmt.where(DailyNPTLog.log_date <= params.date_to)
    if params.buyer:
        stmt = stmt.where(DailyNPTLog.buyer == params.buyer)
    if params.style_id:
        stmt = stmt.where(DailyNPTLog.style_id == params.style_id)
    if params.line_id:
        stmt = stmt.where(DailyNPTLog.line_no == params.line_id)
    daily_logs = db.execute(stmt).scalars().all()

    # 2. Fetch monthly_npt_summary (for 6-month trend & fallback mode)
    m_stmt = select(MonthlyNPTSummary).where(MonthlyNPTSummary.factory_id == params.factory_id)
    if params.line_id:
        m_stmt = m_stmt.where(MonthlyNPTSummary.line_no == params.line_id)
    monthly_summaries = db.execute(m_stmt).scalars().all()

    if not daily_logs and not monthly_summaries:
        return missing_source_result("npt", ["daily_npt_logs", "monthly_npt_summary"])

    # 3. Fetch production & attendance for available_minutes and output*SMV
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

    a_stmt = select(DailyAttendance).where(DailyAttendance.factory_id == params.factory_id)
    if params.date_from:
        a_stmt = a_stmt.where(DailyAttendance.attendance_date >= params.date_from)
    if params.date_to:
        a_stmt = a_stmt.where(DailyAttendance.attendance_date <= params.date_to)
    if params.line_id:
        a_stmt = a_stmt.where(DailyAttendance.line_no == params.line_id)
    att_rows = db.execute(a_stmt).scalars().all()

    missing_fields: List[str] = []
    alerts: List[Dict[str, Any]] = []
    by_department: Dict[str, Dict[str, float]] = defaultdict(
        lambda: {"npt_minutes": 0.0, "bdt_loss": 0.0}
    )
    by_line: Dict[str, Dict[str, float]] = defaultdict(
        lambda: {"npt_minutes": 0.0, "bdt_loss": 0.0}
    )
    by_reason: Dict[str, Dict[str, float]] = defaultdict(
        lambda: {"npt_minutes": 0.0, "bdt_loss": 0.0}
    )
    monthly_trend_map: Dict[str, Dict[str, float]] = defaultdict(
        lambda: {"npt_minutes": 0.0, "bdt_loss": 0.0}
    )
    records: List[Dict[str, Any]] = []

    # Fallback mode: no line-level daily logs, only monthly_npt_summary
    if not daily_logs:
        missing_fields.extend(["line_npt_logs", "smv"])
        total_npt_minutes = 0.0
        total_bdt_loss = 0.0
        for ms in monthly_summaries:
            mins = float(ms.total_lost_man_minutes or ms.total_npt_minutes or 0.0)
            loss = float(ms.estimated_cost_bdt) if ms.estimated_cost_bdt else mins * cost_per_min
            dept = _normalize_department(ms.responsible_department, ms.reason_category)
            total_npt_minutes += mins
            total_bdt_loss += loss
            by_department[dept]["npt_minutes"] += mins
            by_department[dept]["bdt_loss"] += loss
            by_reason[ms.reason_category]["npt_minutes"] += mins
            by_reason[ms.reason_category]["bdt_loss"] += loss
            monthly_trend_map[ms.year_month]["npt_minutes"] += mins
            monthly_trend_map[ms.year_month]["bdt_loss"] += loss
            records.append(
                {
                    "year_month": ms.year_month,
                    "responsible_department": dept,
                    "reason_category": ms.reason_category,
                    "npt_minutes": round_num(mins),
                    "bdt_loss": round_num(loss),
                }
            )

        trend_6m = [
            {
                "year_month": ym,
                "npt_minutes": round_num(v["npt_minutes"]),
                "bdt_loss": round_num(v["bdt_loss"]),
            }
            for ym, v in sorted(monthly_trend_map.items())[-6:]
        ]
        return ModuleResult(
            module_slug="npt",
            status=DataCompleteness.PARTIAL.value,
            missing_fields=missing_fields,
            kpis={
                "logged_npt_minutes": round_num(total_npt_minutes),
                "available_minutes": None,
                "npt_pct": None,
                "unlogged_idle_minutes": None,
                "bdt_loss": round_num(total_bdt_loss),
                "cost_per_minute_bdt": cost_per_min,
            },
            alerts=alerts,
            series={
                "by_department": [
                    {"department": d, "npt_minutes": round_num(v["npt_minutes"]), "bdt_loss": round_num(v["bdt_loss"])}
                    for d, v in sorted(by_department.items(), key=lambda x: -x[1]["npt_minutes"])
                ],
                "by_line": [],
                "by_reason": [
                    {"reason": r, "npt_minutes": round_num(v["npt_minutes"]), "bdt_loss": round_num(v["bdt_loss"])}
                    for r, v in sorted(by_reason.items(), key=lambda x: -x[1]["npt_minutes"])
                ],
                "six_month_trend": trend_6m,
            },
            records=records,
        )

    # Full calculation path using daily_npt_logs
    total_logged_npt = 0.0
    total_bdt_loss = 0.0
    for log in daily_logs:
        ops = int(log.operators_affected or 1)
        mins_lost = float(log.npt_minutes or 0.0)
        logged_mins = ops * mins_lost if (ops > 0 and mins_lost > 0) else float(log.lost_man_minutes or 0.0)
        bdt = float(log.bdt_loss) if log.bdt_loss is not None else (logged_mins * cost_per_min)
        dept = _normalize_department(log.responsible_department, log.reason_category)

        total_logged_npt += logged_mins
        total_bdt_loss += bdt

        by_department[dept]["npt_minutes"] += logged_mins
        by_department[dept]["bdt_loss"] += bdt
        by_line[log.line_no]["npt_minutes"] += logged_mins
        by_line[log.line_no]["bdt_loss"] += bdt
        by_reason[log.reason_category]["npt_minutes"] += logged_mins
        by_reason[log.reason_category]["bdt_loss"] += bdt

        if log.log_date:
            ym = log.log_date.strftime("%Y-%m")
            monthly_trend_map[ym]["npt_minutes"] += logged_mins
            monthly_trend_map[ym]["bdt_loss"] += bdt

        records.append(
            {
                "id": log.id,
                "log_date": log.log_date.isoformat() if log.log_date else None,
                "line_no": log.line_no,
                "buyer": log.buyer,
                "style_id": log.style_id,
                "responsible_department": dept,
                "reason_category": log.reason_category,
                "operators_affected": ops,
                "minutes_lost": round_num(mins_lost),
                "logged_npt_minutes": round_num(logged_mins),
                "bdt_loss": round_num(bdt),
            }
        )

    # Merge any additional historical monthly summaries into 6-month trend
    for ms in monthly_summaries:
        if ms.year_month not in monthly_trend_map:
            mins = float(ms.total_lost_man_minutes or ms.total_npt_minutes or 0.0)
            loss = float(ms.estimated_cost_bdt) if ms.estimated_cost_bdt else mins * cost_per_min
            monthly_trend_map[ms.year_month]["npt_minutes"] += mins
            monthly_trend_map[ms.year_month]["bdt_loss"] += loss

    # Available minutes & Produced minutes (output_pieces * smv)
    available_minutes = 0.0
    produced_minutes = 0.0
    has_smv = False

    for pr in prod_rows:
        mp = pr.manpower or 0
        hrs = pr.working_hours or 8.0
        if mp > 0:
            available_minutes += mp * hrs * 60.0
        if pr.smv is not None and pr.smv > 0:
            has_smv = True
            produced_minutes += float(pr.sewing_output_qty or 0) * float(pr.smv)

    if available_minutes == 0.0 and att_rows:
        for ar in att_rows:
            if ar.present_count > 0:
                available_minutes += float(ar.present_count) * 480.0  # 8-hour shift default

    if available_minutes == 0.0:
        missing_fields.append("available_minutes")
    if not has_smv:
        missing_fields.append("smv")

    npt_pct = safe_pct(total_logged_npt, available_minutes) if available_minutes > 0 else None

    unlogged_idle_minutes = None
    if available_minutes > 0 and has_smv:
        unlogged_idle_minutes = round_num(
            available_minutes - produced_minutes - total_logged_npt
        )
        # Flag hidden idle time if unlogged_idle_minutes > 5% of available_minutes (min 60 mins)
        idle_threshold = max(60.0, available_minutes * 0.05)
        if unlogged_idle_minutes is not None and unlogged_idle_minutes > idle_threshold:
            alerts.append(
                make_alert(
                    code="HIDDEN_IDLE_TIME",
                    severity="HIGH",
                    message=(
                        f"Unlogged hidden idle time of {unlogged_idle_minutes} mins exceeds "
                        f"threshold ({round_num(idle_threshold)} mins)."
                    ),
                    value=unlogged_idle_minutes,
                    threshold=round_num(idle_threshold),
                )
            )

    status = DataCompleteness.FULL.value if not missing_fields else DataCompleteness.PARTIAL.value
    trend_6m = [
        {
            "year_month": ym,
            "npt_minutes": round_num(v["npt_minutes"]),
            "bdt_loss": round_num(v["bdt_loss"]),
        }
        for ym, v in sorted(monthly_trend_map.items())[-6:]
    ]

    return ModuleResult(
        module_slug="npt",
        status=status,
        missing_fields=missing_fields,
        kpis={
            "logged_npt_minutes": round_num(total_logged_npt),
            "available_minutes": round_num(available_minutes) if available_minutes > 0 else None,
            "produced_minutes": round_num(produced_minutes) if has_smv else None,
            "npt_pct": npt_pct,
            "unlogged_idle_minutes": unlogged_idle_minutes,
            "bdt_loss": round_num(total_bdt_loss),
            "cost_per_minute_bdt": cost_per_min,
        },
        alerts=alerts,
        series={
            "by_department": [
                {"department": d, "npt_minutes": round_num(v["npt_minutes"]), "bdt_loss": round_num(v["bdt_loss"])}
                for d, v in sorted(by_department.items(), key=lambda x: -x[1]["npt_minutes"])
            ],
            "by_line": [
                {"line_no": ln, "npt_minutes": round_num(v["npt_minutes"]), "bdt_loss": round_num(v["bdt_loss"])}
                for ln, v in sorted(by_line.items(), key=lambda x: -x[1]["npt_minutes"])
            ],
            "by_reason": [
                {"reason": r, "npt_minutes": round_num(v["npt_minutes"]), "bdt_loss": round_num(v["bdt_loss"])}
                for r, v in sorted(by_reason.items(), key=lambda x: -x[1]["npt_minutes"])
            ],
            "six_month_trend": trend_6m,
        },
        records=records,
    )
