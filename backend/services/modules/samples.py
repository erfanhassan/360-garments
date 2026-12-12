from collections import Counter
import re
from typing import Any, Dict, List

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import DataCompleteness
from app.models import DailyAttendance, GatePass, SampleTracker
from services.modules.base import (
    ModuleQueryParams,
    ModuleResult,
    make_alert,
    missing_source_result,
    safe_pct,
)

CANONICAL_SAMPLE_STATUSES = [
    "Tech Pack Received",
    "Materials Pending",
    "In Pattern/Cutting",
    "In Sewing",
    "QC Check",
    "Submitted",
    "Approved",
    "Rejected/Resubmit",
    "Overdue",
]

_SAMPLE_DISPATCH_RE = re.compile(
    r"\b(fit|pp|pre[\-\s]?production|size\s*set|shipment|proto|top)\s*sample\b",
    re.IGNORECASE,
)


def _canonicalize_status(raw: str | None) -> str:
    s = (raw or "").strip().lower()
    mapping = {
        "tech pack received": "Tech Pack Received",
        "materials pending": "Materials Pending",
        "in pattern/cutting": "In Pattern/Cutting",
        "in sewing": "In Sewing",
        "qc check": "QC Check",
        "submitted": "Submitted",
        "approved": "Approved",
        "rejected/resubmit": "Rejected/Resubmit",
        "rejected": "Rejected/Resubmit",
        "resubmit": "Rejected/Resubmit",
        "overdue": "Overdue",
    }
    return mapping.get(s, raw.strip() if raw else "Tech Pack Received")


def calculate_samples(db: Session, params: ModuleQueryParams) -> ModuleResult:
    today = params.as_of_date

    stmt = select(SampleTracker).where(SampleTracker.factory_id == params.factory_id)
    if params.date_from:
        stmt = stmt.where(SampleTracker.request_date >= params.date_from)
    if params.date_to:
        stmt = stmt.where(SampleTracker.request_date <= params.date_to)
    if params.buyer:
        stmt = stmt.where(SampleTracker.buyer == params.buyer)
    if params.style_id:
        stmt = stmt.where(SampleTracker.style_id == params.style_id)
    samples = db.execute(stmt).scalars().all()

    # Fallback mode when sample_tracker is empty: pull SAMPLE/CAD headcount + sample dispatches from gate_passes
    if not samples:
        att_stmt = select(DailyAttendance).where(DailyAttendance.factory_id == params.factory_id)
        if params.date_from:
            att_stmt = att_stmt.where(DailyAttendance.attendance_date >= params.date_from)
        if params.date_to:
            att_stmt = att_stmt.where(DailyAttendance.attendance_date <= params.date_to)
        att_rows = db.execute(att_stmt).scalars().all()

        sample_cad_att = [
            a
            for a in att_rows
            if any(
                kw in f"{a.department or ''} {a.section or ''}".upper()
                for kw in ("SAMPLE", "CAD")
            )
        ]

        gp_stmt = select(GatePass).where(GatePass.factory_id == params.factory_id)
        if params.date_from:
            gp_stmt = gp_stmt.where(GatePass.pass_date >= params.date_from)
        if params.date_to:
            gp_stmt = gp_stmt.where(GatePass.pass_date <= params.date_to)
        if params.buyer:
            gp_stmt = gp_stmt.where(GatePass.buyer == params.buyer)
        if params.style_id:
            gp_stmt = gp_stmt.where(GatePass.style_id == params.style_id)
        gp_rows = db.execute(gp_stmt).scalars().all()

        sample_dispatches = [
            gp
            for gp in gp_rows
            if (gp.goods_category or "").upper() == "SAMPLE"
            or _SAMPLE_DISPATCH_RE.search(gp.description or "")
        ]

        if not sample_cad_att and not sample_dispatches:
            return missing_source_result("samples", ["sample_tracker"])

        cad_sample_headcount = sum(a.present_count for a in sample_cad_att)
        dispatch_records = [
            {
                "pass_no": gp.pass_no,
                "pass_date": gp.pass_date.isoformat() if gp.pass_date else None,
                "buyer": gp.buyer,
                "style_id": gp.style_id,
                "description": gp.description,
                "qty": gp.in_out_qty,
                "company_name": gp.company_name,
            }
            for gp in sample_dispatches
        ]
        return ModuleResult(
            module_slug="samples",
            status=DataCompleteness.PARTIAL.value,
            missing_fields=["sample_tracker"],
            kpis={
                "sample_cad_present_headcount": cad_sample_headcount,
                "gate_pass_sample_dispatches": len(sample_dispatches),
                "gate_pass_sample_pieces": sum(float(gp.in_out_qty or 0) for gp in sample_dispatches),
                "due_today": None,
                "submitted_today": None,
                "overdue_backlog": None,
                "on_time_submission_pct": None,
                "first_time_approval_pct": None,
            },
            alerts=[],
            series={
                "status_breakdown": [],
                "sample_dispatches": dispatch_records,
            },
            records=dispatch_records,
        )

    # Full calculation mode
    due_today = 0
    submitted_today = 0
    overdue_backlog = 0
    total_due = 0
    submitted_on_time = 0
    total_reviewed = 0
    approved_first_attempt = 0

    status_counts: Counter = Counter({s: 0 for s in CANONICAL_SAMPLE_STATUSES})
    alerts: List[Dict[str, Any]] = []
    records: List[Dict[str, Any]] = []
    missing_fields: List[str] = []

    has_target_date = any(s.target_date is not None for s in samples)
    if not has_target_date:
        missing_fields.append("target_date")

    for s in samples:
        canon_status = _canonicalize_status(s.status)
        is_submitted_or_done = canon_status in ("Submitted", "Approved", "Rejected/Resubmit") or (
            s.submission_date is not None
        )

        # Effective overdue check
        is_overdue = canon_status == "Overdue" or (
            s.target_date is not None and not is_submitted_or_done and s.target_date < today
        )
        effective_status = "Overdue" if is_overdue and not is_submitted_or_done else canon_status
        status_counts[effective_status] += 1

        if s.target_date == today:
            due_today += 1
        if s.submission_date == today:
            submitted_today += 1
        if is_overdue and not is_submitted_or_done:
            overdue_backlog += 1

        if s.target_date is not None and (s.target_date <= today or s.submission_date is not None):
            total_due += 1
            if s.submission_date is not None and s.submission_date <= s.target_date:
                submitted_on_time += 1

        review = (s.review_status or "").strip().upper()
        if canon_status in ("Approved", "Rejected/Resubmit") or review in ("APPROVED", "REJECTED"):
            total_reviewed += 1
            if (canon_status == "Approved" or review == "APPROVED") and (s.attempt_number or 1) == 1:
                approved_first_attempt += 1

        # Critical PP Sample alert: Materials Pending or Overdue before bulk sewing start
        is_pp = "PP" in (s.sample_type or "").upper() or "PRE-PRODUCTION" in (s.sample_type or "").upper()
        before_bulk = s.bulk_sewing_start_date is None or today <= s.bulk_sewing_start_date
        if is_pp and effective_status in ("Materials Pending", "Overdue") and before_bulk:
            alerts.append(
                make_alert(
                    code="PP_SAMPLE_CRITICAL",
                    severity="CRITICAL",
                    message=(
                        f"PP Sample for {s.buyer} / {s.style_id} is '{effective_status}' "
                        f"ahead of bulk sewing start ({s.bulk_sewing_start_date or 'TBD'})."
                    ),
                    entity=f"{s.buyer}:{s.style_id}",
                    value=effective_status,
                )
            )

        records.append(
            {
                "id": s.id,
                "buyer": s.buyer,
                "style_id": s.style_id,
                "po_number": s.po_number,
                "sample_type": s.sample_type,
                "sample_qty": s.sample_qty,
                "status": effective_status,
                "attempt_number": s.attempt_number,
                "request_date": s.request_date.isoformat() if s.request_date else None,
                "target_date": s.target_date.isoformat() if s.target_date else None,
                "submission_date": s.submission_date.isoformat() if s.submission_date else None,
                "bulk_sewing_start_date": (
                    s.bulk_sewing_start_date.isoformat() if s.bulk_sewing_start_date else None
                ),
            }
        )

    on_time_pct = safe_pct(submitted_on_time, total_due)
    fta_pct = safe_pct(approved_first_attempt, total_reviewed)

    return ModuleResult(
        module_slug="samples",
        status=DataCompleteness.FULL.value if not missing_fields else DataCompleteness.PARTIAL.value,
        missing_fields=missing_fields,
        kpis={
            "total_samples": len(samples),
            "due_today": due_today,
            "submitted_today": submitted_today,
            "overdue_backlog": overdue_backlog,
            "on_time_submission_pct": on_time_pct,
            "first_time_approval_pct": fta_pct,
        },
        alerts=alerts,
        series={
            "status_breakdown": [
                {"status": st, "count": status_counts[st]} for st in CANONICAL_SAMPLE_STATUSES
            ]
        },
        records=records,
    )
