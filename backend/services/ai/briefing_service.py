from html import escape
import json
from typing import Any, Dict, List

from sqlalchemy.orm import Session

from app.models import AIBriefing, Factory
from services.ai.llm_adapter import llm_adapter
from services.ai.sanitizer import summary_sanitizer
from services.modules.base import ModuleQueryParams, get_factory_settings_or_default


BRIEFING_SYSTEM_PROMPT = """You are an Executive Garments Manufacturing Advisor.
STRICT GROUNDING RULES:
1. You ONLY have access to the sanitized Executive Context JSON provided below.
2. NEVER invent, estimate, or hallucinate any number not explicitly present in the JSON.
3. If a module is PARTIAL or MISSING_SOURCE, explicitly state which missing_fields are needed.
4. Structure the executive briefing with EXACTLY these four sections:
   (a) Factory Pulse
   (b) What Is Bleeding Time or Money Today
   (c) Missing/Incomplete Data Warnings
   (d) Top 3 Action Items
Keep it concise, boardroom-ready, and actionable for a garment factory owner."""


def _build_deterministic_briefing(
    factory_name: str,
    period: str,
    context: Dict[str, Any],
) -> Dict[str, Any]:
    modules = context.get("modules", {})
    alerts = context.get("alerts", [])
    rankings = context.get("rankings", {})
    summary = context.get("summary", {})

    prod_kpis = modules.get("production", {}).get("kpis", {})
    att_kpis = modules.get("attendance", {}).get("kpis", {})
    npt_kpis = modules.get("npt", {}).get("kpis", {})
    ot_kpis = modules.get("overtime", {}).get("kpis", {})
    ship_kpis = modules.get("monthly_shipment", {}).get("kpis", {})
    ord_kpis = modules.get("order_value", {}).get("kpis", {})
    as_kpis = modules.get("after_shipment", {}).get("kpis", {})
    gp_kpis = modules.get("gate_pass", {}).get("kpis", {})

    # (a) Factory Pulse
    pulse_lines: List[str] = [
        f"Overall Data Completeness: **{context['overall_status']}** "
        f"({summary.get('full_modules', 0)} FULL, {summary.get('partial_modules', 0)} PARTIAL, "
        f"{summary.get('missing_modules', 0)} MISSING_SOURCE across 11 modules)."
    ]
    if prod_kpis.get("ttl_sewing_output") is not None:
        eff_str = (
            f"{prod_kpis['line_efficiency_pct']}% weighted efficiency"
            if prod_kpis.get("line_efficiency_pct") is not None
            else f"{prod_kpis.get('output_per_present_operator', 'N/A')} pcs/operator"
        )
        pulse_lines.append(
            f"Production: **{prod_kpis['ttl_sewing_output']:,} pcs** sewn ({eff_str})."
        )
    if att_kpis.get("absenteeism_pct") is not None:
        pulse_lines.append(
            f"Workforce: **{att_kpis.get('total_present', 0):,} / {att_kpis.get('total_strength', 0):,}** present "
            f"(**{att_kpis['absenteeism_pct']}%** absenteeism)."
        )
    if ship_kpis.get("total_shipped_qty") is not None:
        fob_txt = (
            f" / **${ship_kpis['total_monthly_fob']:,.2f} FOB**"
            if ship_kpis.get("total_monthly_fob") is not None
            else ""
        )
        pulse_lines.append(
            f"Shipments: **{ship_kpis['total_shipped_qty']:,} pcs**{fob_txt}."
        )
    if ord_kpis.get("confirmed_order_qty") is not None:
        val_txt = (
            f" (**${ord_kpis['confirmed_order_book_value']:,.2f}**)"
            if ord_kpis.get("confirmed_order_book_value") is not None
            else ""
        )
        pulse_lines.append(
            f"Confirmed Order Book: **{ord_kpis['confirmed_order_qty']:,} pcs**{val_txt}."
        )

    # (b) What Is Bleeding Time or Money Today
    bleeding_lines: List[str] = []
    if npt_kpis.get("bdt_loss"):
        top_dept = rankings.get("top_5_npt_departments", [{}])[0].get("department", "N/A")
        bleeding_lines.append(
            f"NPT Loss: **{npt_kpis.get('logged_npt_minutes', 0):,.1f} mins** "
            f"(**{npt_kpis['bdt_loss']:,.2f} BDT**), led by **{top_dept}**."
        )
    if ot_kpis.get("total_ot_amount_bdt"):
        roi_note = (
            f" (Net OT ROI: **{ot_kpis['net_ot_roi_bdt']:,.2f} BDT**)"
            if ot_kpis.get("net_ot_roi_bdt") is not None
            else ""
        )
        bleeding_lines.append(
            f"Overtime Spend: **{ot_kpis['total_ot_amount_bdt']:,.2f} BDT** "
            f"({ot_kpis.get('total_ot_hours', 0):,.1f} hrs){roi_note}."
        )
    if as_kpis.get("unaccounted_garments") and as_kpis["unaccounted_garments"] > 0:
        bleeding_lines.append(
            f"Post-Shipment Leakage: **{as_kpis['unaccounted_garments']:,} unaccounted garments** "
            f"(Cut-to-Ship: {as_kpis.get('cut_to_ship_pct', 'N/A')}%)."
        )
    if gp_kpis.get("overdue_returnables_count"):
        bleeding_lines.append(
            f"Gate Pass Exposure: **{gp_kpis['overdue_returnables_count']} overdue returnable pass(es)** "
            f"with **{gp_kpis.get('pending_return_balance', 0):,.0f}** units pending."
        )
    for al in alerts[:5]:
        bleeding_lines.append(f"[{al['severity']}] ({al['module']}) {al['message']}")
    if not bleeding_lines:
        bleeding_lines.append("No active financial leakage or threshold breaches detected in available data.")

    # (c) Missing/Incomplete Data Warnings
    missing_lines: List[str] = []
    for slug, info in modules.items():
        if info["status"] == "MISSING_SOURCE":
            missing_lines.append(
                f"- **{slug}**: `MISSING_SOURCE` — connect source data ({', '.join(info['missing_fields']) or slug})."
            )
        elif info["status"] == "PARTIAL" and info["missing_fields"]:
            missing_lines.append(
                f"- **{slug}**: `PARTIAL` — missing fields: `{', '.join(info['missing_fields'])}`."
            )
    if not missing_lines:
        missing_lines.append("All 11 modules are operating in FULL completeness mode.")

    # (d) Top 3 Action Items
    action_items: List[str] = []
    severity_rank = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "WARNING": 3}
    sorted_alerts = sorted(alerts, key=lambda a: severity_rank.get(a.get("severity", "WARNING"), 4))
    for al in sorted_alerts[:3]:
        action_items.append(
            f"Resolve `{al['code']}` in **{al['module']}** ({al.get('entity') or 'Factory-wide'}): {al['message']}"
        )
    if len(action_items) < 3 and missing_lines and "FULL completeness" not in missing_lines[0]:
        action_items.append(
            "Connect missing data sources or upload missing columns via the Universal Connector Hub to unlock full KPI visibility."
        )
    if len(action_items) < 3:
        action_items.append(
            "Review bottom-performing sewing lines with IE & Production Managers before next shift start."
        )
    action_items = action_items[:3]

    sections = {
        "factory_pulse": pulse_lines,
        "bleeding_time_or_money": bleeding_lines,
        "missing_data_warnings": missing_lines,
        "top_3_action_items": action_items,
    }

    title = f"{period.capitalize()} Executive Briefing — {factory_name} ({context['as_of_date']})"
    md_parts = [
        f"# {title}",
        "",
        "## (a) Factory Pulse",
        *[f"- {line}" for line in pulse_lines],
        "",
        "## (b) What Is Bleeding Time or Money Today",
        *[f"- {line}" for line in bleeding_lines],
        "",
        "## (c) Missing/Incomplete Data Warnings",
        *missing_lines,
        "",
        "## (d) Top 3 Action Items",
        *[f"{idx + 1}. {item}" for idx, item in enumerate(action_items)],
    ]
    markdown = "\n".join(md_parts)
    return {"title": title, "sections": sections, "markdown": markdown}


def _build_email_bundle(title: str, markdown: str) -> Dict[str, str]:
    plain = markdown.replace("**", "").replace("`", "")
    html_lines = []
    for line in markdown.splitlines():
        if line.startswith("# "):
            html_lines.append(f"<h2>{escape(line[2:])}</h2>")
        elif line.startswith("## "):
            html_lines.append(f"<h3>{escape(line[3:])}</h3>")
        elif line.strip():
            html_lines.append(f"<p>{escape(line)}</p>")
    return {
        "email_subject": title,
        "email_plain_text": plain,
        "email_html": "\n".join(html_lines),
        "copy_ready_text": f"Subject: {title}\n\n{plain}",
    }


def generate_executive_briefing(
    db: Session,
    params: ModuleQueryParams,
    period: str = "morning",
    save_to_db: bool = True,
    generated_by: str | None = None,
) -> Dict[str, Any]:
    period_clean = "evening" if (period or "").lower() == "evening" else "morning"
    factory = db.get(Factory, params.factory_id)
    factory_name = factory.name if factory else params.factory_id
    settings = get_factory_settings_or_default(db, params.factory_id)

    # STRICT PRIVACY FIREWALL: Read ONLY sanitized Executive Context JSON
    exec_context = summary_sanitizer.build_executive_context(db, params)
    det = _build_deterministic_briefing(factory_name, period_clean, exec_context)

    user_prompt = (
        f"Generate the {period_clean.upper()} Executive Briefing for '{factory_name}' "
        f"as of {exec_context['as_of_date']} using ONLY this sanitized Executive Context JSON:\n"
        f"{json.dumps(exec_context, indent=2)}"
    )
    llm_res = llm_adapter.generate(
        system_prompt=BRIEFING_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        factory_provider=settings.ai_provider,
        factory_model=settings.ai_model,
        fallback_text=det["markdown"],
    )

    final_markdown = llm_res.text or det["markdown"]
    email_bundle = _build_email_bundle(det["title"], final_markdown)

    briefing_id = None
    if save_to_db:
        row = AIBriefing(
            factory_id=params.factory_id,
            briefing_date=exec_context["as_of_date"],
            title=det["title"],
            summary_markdown=final_markdown,
            alerts_json=exec_context["alerts"],
            data_completeness=exec_context["overall_status"],
            generated_by=generated_by or f"ai:{llm_res.provider}",
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        briefing_id = row.id

    return {
        "briefing_id": briefing_id,
        "factory_id": params.factory_id,
        "period": period_clean,
        "title": det["title"],
        "data_completeness": exec_context["overall_status"],
        "provider": llm_res.provider,
        "model": llm_res.model,
        "sections": det["sections"],
        "briefing_markdown": final_markdown,
        "email_format": email_bundle,
        "executive_context_summary": exec_context["summary"],
    }
