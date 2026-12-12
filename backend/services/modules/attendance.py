from collections import defaultdict
from typing import Any, Dict, List

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import DataCompleteness
from app.models import DailyAttendance
from services.modules.base import (
    ModuleQueryParams,
    ModuleResult,
    get_factory_settings_or_default,
    make_alert,
    missing_source_result,
    safe_div,
    safe_pct,
)


def calculate_attendance(db: Session, params: ModuleQueryParams) -> ModuleResult:
    settings = get_factory_settings_or_default(db, params.factory_id)
    alert_threshold = float(settings.absenteeism_alert_threshold_pct or 8.0)

    stmt = select(DailyAttendance).where(DailyAttendance.factory_id == params.factory_id)
    if params.date_from:
        stmt = stmt.where(DailyAttendance.attendance_date >= params.date_from)
    if params.date_to:
        stmt = stmt.where(DailyAttendance.attendance_date <= params.date_to)
    if params.line_id:
        stmt = stmt.where(DailyAttendance.line_no == params.line_id)
    rows = db.execute(stmt).scalars().all()

    if not rows:
        return missing_source_result("attendance", ["daily_attendance"])

    total_strength = 0
    total_present = 0
    total_absent = 0
    total_leave = 0
    total_shifting = 0
    total_new_joiners = 0
    total_machines = 0
    has_machine_count = False
    strength_mismatches = 0

    staff_sections: Dict[str, Dict[str, int]] = defaultdict(
        lambda: {"strength": 0, "present": 0, "absent": 0, "leave": 0, "shifting": 0, "new_joiners": 0}
    )
    sewing_lines: Dict[str, Dict[str, Any]] = defaultdict(
        lambda: {
            "strength": 0,
            "present": 0,
            "absent": 0,
            "leave": 0,
            "shifting": 0,
            "new_joiners": 0,
            "machines": 0,
            "roles": defaultdict(lambda: {"strength": 0, "present": 0, "absent": 0}),
        }
    )
    daily_trend: Dict[str, Dict[str, int]] = defaultdict(lambda: {"strength": 0, "present": 0, "absent": 0})
    alerts: List[Dict[str, Any]] = []
    records: List[Dict[str, Any]] = []

    for r in rows:
        strength = int(r.total_enrolled or 0)
        present = int(r.present_count or 0)
        absent = int(r.absent_count or 0)
        leave = int(r.leave_count or 0)
        shifting = int(r.shifting_count or 0)
        joiners = int(r.new_joiners or 0)

        reconciled_sum = present + absent + leave + shifting
        strength_valid = strength == reconciled_sum
        if not strength_valid:
            strength_mismatches += 1
            alerts.append(
                make_alert(
                    code="STRENGTH_RECONCILIATION_MISMATCH",
                    severity="WARNING",
                    message=(
                        f"Strength ({strength}) != present+absent+leave+shifting ({reconciled_sum}) "
                        f"for {r.line_no or r.section or r.department}."
                    ),
                    entity=r.line_no or r.section or r.department,
                    value=reconciled_sum,
                    threshold=strength,
                )
            )

        total_strength += strength
        total_present += present
        total_absent += absent
        total_leave += leave
        total_shifting += shifting
        total_new_joiners += joiners

        if r.active_sewing_machines is not None and r.active_sewing_machines > 0:
            has_machine_count = True
            total_machines += int(r.active_sewing_machines)

        is_sewing_line = bool(r.line_no) or (r.category or "").upper() == "SEWING_LINE"
        if is_sewing_line:
            line_key = r.line_no or r.section or "UNASSIGNED"
            sl = sewing_lines[line_key]
            sl["strength"] += strength
            sl["present"] += present
            sl["absent"] += absent
            sl["leave"] += leave
            sl["shifting"] += shifting
            sl["new_joiners"] += joiners
            if r.active_sewing_machines:
                sl["machines"] += int(r.active_sewing_machines)

            role_key = (r.role_group or "OP").upper()
            sl["roles"][role_key]["strength"] += strength
            sl["roles"][role_key]["present"] += present
            sl["roles"][role_key]["absent"] += absent
        else:
            sec_key = r.section or r.department or "GENERAL STAFF"
            ss = staff_sections[sec_key]
            ss["strength"] += strength
            ss["present"] += present
            ss["absent"] += absent
            ss["leave"] += leave
            ss["shifting"] += shifting
            ss["new_joiners"] += joiners

        if r.attendance_date:
            dkey = r.attendance_date.isoformat()
            daily_trend[dkey]["strength"] += strength
            daily_trend[dkey]["present"] += present
            daily_trend[dkey]["absent"] += absent

        row_abs_pct = safe_pct(absent, strength)
        records.append(
            {
                "id": r.id,
                "attendance_date": r.attendance_date.isoformat() if r.attendance_date else None,
                "category": "SEWING_LINE" if is_sewing_line else "STAFF",
                "department": r.department,
                "section": r.section,
                "line_no": r.line_no,
                "role_group": r.role_group,
                "strength": strength,
                "present": present,
                "absent": absent,
                "leave": leave,
                "shifting": shifting,
                "new_joiners": joiners,
                "strength_valid": strength_valid,
                "absenteeism_pct": row_abs_pct,
                "active_sewing_machines": r.active_sewing_machines,
            }
        )

    # Check per-sewing-line operator absenteeism against factory threshold
    sewing_line_series: List[Dict[str, Any]] = []
    for line_no, data in sorted(sewing_lines.items()):
        # Prefer OP role absenteeism if role_group breakdown exists; otherwise line total
        op_data = data["roles"].get("OP")
        if op_data and op_data["strength"] > 0:
            op_abs_pct = safe_pct(op_data["absent"], op_data["strength"])
        else:
            op_abs_pct = safe_pct(data["absent"], data["strength"])

        line_abs_pct = safe_pct(data["absent"], data["strength"])
        if op_abs_pct is not None and op_abs_pct > alert_threshold:
            alerts.append(
                make_alert(
                    code="HIGH_ABSENTEEISM",
                    severity="HIGH",
                    message=(
                        f"Sewing line {line_no} operator absenteeism ({op_abs_pct}%) "
                        f"exceeds threshold ({alert_threshold}%)."
                    ),
                    entity=line_no,
                    value=op_abs_pct,
                    threshold=alert_threshold,
                )
            )
        sewing_line_series.append(
            {
                "line_no": line_no,
                "strength": data["strength"],
                "present": data["present"],
                "absent": data["absent"],
                "leave": data["leave"],
                "shifting": data["shifting"],
                "new_joiners": data["new_joiners"],
                "absenteeism_pct": line_abs_pct,
                "operator_absenteeism_pct": op_abs_pct,
                "man_to_machine_ratio": safe_div(data["present"], data["machines"], digits=2)
                if data["machines"] > 0
                else None,
                "roles": {
                    rk: {
                        "strength": rv["strength"],
                        "present": rv["present"],
                        "absent": rv["absent"],
                        "absenteeism_pct": safe_pct(rv["absent"], rv["strength"]),
                    }
                    for rk, rv in data["roles"].items()
                },
            }
        )

    missing_fields: List[str] = []
    if not has_machine_count:
        missing_fields.append("active_sewing_machines")

    overall_abs_pct = safe_pct(total_absent, total_strength)
    mm_ratio = safe_div(total_present, total_machines, digits=2) if has_machine_count else None

    return ModuleResult(
        module_slug="attendance",
        status=DataCompleteness.FULL.value if not missing_fields else DataCompleteness.PARTIAL.value,
        missing_fields=missing_fields,
        kpis={
            "total_strength": total_strength,
            "total_present": total_present,
            "total_absent": total_absent,
            "total_leave": total_leave,
            "total_shifting": total_shifting,
            "new_joiners": total_new_joiners,
            "strength_mismatches": strength_mismatches,
            "absenteeism_pct": overall_abs_pct,
            "man_to_machine_ratio": mm_ratio,
            "alert_threshold_pct": alert_threshold,
        },
        alerts=alerts,
        series={
            "staff_sections": [
                {
                    "section": sec,
                    **vals,
                    "absenteeism_pct": safe_pct(vals["absent"], vals["strength"]),
                }
                for sec, vals in sorted(staff_sections.items())
            ],
            "sewing_lines": sewing_line_series,
            "daily_trend": [
                {
                    "date": d,
                    "present": v["present"],
                    "absent": v["absent"],
                    "absenteeism_pct": safe_pct(v["absent"], v["strength"]),
                }
                for d, v in sorted(daily_trend.items())
            ],
        },
        records=records,
    )
