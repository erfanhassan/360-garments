import json
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from services.ai.llm_adapter import llm_adapter
from services.ai.sanitizer import scrub_pii, summary_sanitizer
from services.modules.base import ModuleQueryParams, get_factory_settings_or_default


EXPLAIN_ALERT_SYSTEM_PROMPT = """You are a Senior Garments Operations & IE Analyst.
Explain WHY the specified factory alert occurred by correlating ONLY the sanitized cross-module KPIs provided below.
STRICT RULES:
1. NEVER invent numbers or reference raw employee names/salaries.
2. Highlight concrete cross-module links (e.g., OT cost spike linked to high NPT or high absenteeism on the same line/date; Cut-to-Ship drop linked to unaccounted garments or overdue wash gate passes).
3. Give 2-3 specific operational actions for the floor manager.
4. Note any PARTIAL/MISSING_SOURCE caveats."""


# Cross-module correlation map: which companion modules explain an alert from a given source module
CORRELATION_MAP: Dict[str, List[str]] = {
    "overtime": ["overtime", "npt", "attendance", "production"],
    "production": ["production", "npt", "attendance", "overtime", "inventory"],
    "npt": ["npt", "production", "attendance", "overtime"],
    "attendance": ["attendance", "production", "npt", "overtime"],
    "after_shipment": ["after_shipment", "production", "gate_pass", "monthly_shipment"],
    "gate_pass": ["gate_pass", "monthly_shipment", "after_shipment", "samples"],
    "samples": ["samples", "inventory", "gate_pass", "attendance"],
    "inventory": ["inventory", "production", "order_value", "gate_pass"],
    "monthly_shipment": ["monthly_shipment", "production", "after_shipment", "gate_pass"],
    "order_value": ["order_value", "production", "attendance", "monthly_shipment"],
    "monthly_summary": ["monthly_summary", "production", "npt", "attendance", "overtime"],
}


def explain_alert(
    db: Session,
    params: ModuleQueryParams,
    alert_code: str,
    module_slug: str,
    entity: Optional[str] = None,
    alert_message: Optional[str] = None,
) -> Dict[str, Any]:
    settings = get_factory_settings_or_default(db, params.factory_id)

    # Scope correlation queries to the same line if entity looks like a sewing line
    corr_line_id = params.line_id
    if not corr_line_id and entity and entity.upper().startswith("LINE"):
        corr_line_id = entity.upper()

    corr_params = ModuleQueryParams(
        factory_id=params.factory_id,
        date_from=params.date_from,
        date_to=params.date_to,
        buyer=params.buyer,
        style_id=params.style_id,
        line_id=corr_line_id,
        as_of_date=params.as_of_date,
    )

    related_slugs = CORRELATION_MAP.get(module_slug, [module_slug, "production", "npt", "attendance"])
    correlated_data: Dict[str, Any] = {}
    correlated_signals: List[Dict[str, Any]] = []
    missing_caveats: List[str] = []

    for slug in related_slugs:
        mod_sum = summary_sanitizer.build_module_summary(db, slug, corr_params)
        correlated_data[slug] = mod_sum
        if mod_sum["status"] in ("PARTIAL", "MISSING_SOURCE") and mod_sum["missing_fields"]:
            missing_caveats.append(
                f"`{slug}` is {mod_sum['status']} (missing: {', '.join(mod_sum['missing_fields'])})."
            )

    # Deterministic cross-module signal extraction
    npt_k = correlated_data.get("npt", {}).get("kpis", {})
    att_k = correlated_data.get("attendance", {}).get("kpis", {})
    prod_k = correlated_data.get("production", {}).get("kpis", {})
    ot_k = correlated_data.get("overtime", {}).get("kpis", {})
    as_k = correlated_data.get("after_shipment", {}).get("kpis", {})
    gp_k = correlated_data.get("gate_pass", {}).get("kpis", {})
    inv_k = correlated_data.get("inventory", {}).get("kpis", {})

    if npt_k.get("logged_npt_minutes"):
        top_dept = (
            correlated_data.get("npt", {}).get("series", {}).get("by_department", [{}])[0].get("department")
        )
        correlated_signals.append(
            {
                "module": "npt",
                "signal": (
                    f"Logged NPT of {npt_k['logged_npt_minutes']} mins ({npt_k.get('bdt_loss', 0)} BDT loss)"
                    + (f", primary department: {top_dept}" if top_dept else "")
                    + "."
                ),
            }
        )
    if att_k.get("absenteeism_pct") is not None:
        correlated_signals.append(
            {
                "module": "attendance",
                "signal": (
                    f"Absenteeism at {att_k['absenteeism_pct']}% "
                    f"({att_k.get('total_absent', 0)} absent out of {att_k.get('total_strength', 0)})."
                ),
            }
        )
    if prod_k.get("line_efficiency_pct") is not None:
        correlated_signals.append(
            {
                "module": "production",
                "signal": (
                    f"Line efficiency at {prod_k['line_efficiency_pct']}% "
                    f"(output: {prod_k.get('ttl_sewing_output', 0)} pcs)."
                ),
            }
        )
    if ot_k.get("total_ot_amount_bdt"):
        correlated_signals.append(
            {
                "module": "overtime",
                "signal": (
                    f"Overtime spend {ot_k['total_ot_amount_bdt']} BDT "
                    f"(Net OT ROI: {ot_k.get('net_ot_roi_bdt', 'N/A')} BDT)."
                ),
            }
        )
    if as_k.get("unaccounted_garments"):
        correlated_signals.append(
            {
                "module": "after_shipment",
                "signal": f"{as_k['unaccounted_garments']} unaccounted garments (Cut-to-Ship: {as_k.get('cut_to_ship_pct')}%).",
            }
        )
    if gp_k.get("overdue_returnables_count") or gp_k.get("shipment_mismatch_count"):
        correlated_signals.append(
            {
                "module": "gate_pass",
                "signal": (
                    f"{gp_k.get('overdue_returnables_count', 0)} overdue returnable pass(es), "
                    f"{gp_k.get('shipment_mismatch_count', 0)} shipment packing mismatch(es)."
                ),
            }
        )
    if inv_k.get("shortage_alerts_count"):
        correlated_signals.append(
            {
                "module": "inventory",
                "signal": f"{inv_k['shortage_alerts_count']} active material shortage(s) impacting production.",
            }
        )

    scope_label = corr_line_id or entity or "Factory-wide"
    fallback_lines = [
        f"### Root-Cause Analysis: `{alert_code}` ({module_slug} — {scope_label})",
        f"**Triggered Alert:** {alert_message or alert_code}",
        "",
        "**Cross-Module Correlated Signals:**",
    ]
    if correlated_signals:
        for sig in correlated_signals:
            fallback_lines.append(f"- **{sig['module']}**: {sig['signal']}")
    else:
        fallback_lines.append("- No companion module anomalies found for this scope.")

    recommended_actions = [
        f"Audit {scope_label} with IE, Production, and Maintenance leads using the correlated signals above.",
        "Address the primary upstream bottleneck (NPT downtime, operator absenteeism, or material shortage) before approving additional overtime.",
    ]
    fallback_lines.extend(
        ["", "**Recommended Actions:**", *[f"{i + 1}. {a}" for i, a in enumerate(recommended_actions)]]
    )
    fallback_narrative = "\n".join(fallback_lines)

    sanitized_bundle = scrub_pii(
        {
            "alert": {
                "code": alert_code,
                "module": module_slug,
                "entity": entity,
                "message": alert_message,
                "scoped_line_id": corr_line_id,
            },
            "correlated_modules": correlated_data,
        }
    )

    llm_res = llm_adapter.generate(
        system_prompt=EXPLAIN_ALERT_SYSTEM_PROMPT,
        user_prompt=f"Explain this alert using ONLY this sanitized cross-module JSON:\n{json.dumps(sanitized_bundle, indent=2)}",
        factory_provider=settings.ai_provider,
        factory_model=settings.ai_model,
        fallback_text=fallback_narrative,
    )

    overall_status = correlated_data.get(module_slug, {}).get("status", "PARTIAL")
    return {
        "alert_code": alert_code,
        "module_slug": module_slug,
        "entity": entity,
        "scoped_line_id": corr_line_id,
        "root_cause_narrative": llm_res.text or fallback_narrative,
        "correlated_signals": correlated_signals,
        "recommended_actions": recommended_actions,
        "missing_data_caveats": missing_caveats,
        "provider": llm_res.provider,
        "model": llm_res.model,
        "data_completeness": overall_status,
    }
