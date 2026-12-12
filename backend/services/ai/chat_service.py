from datetime import date
import json
import re
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from services.ai.llm_adapter import llm_adapter
from services.ai.sanitizer import scrub_pii, summary_sanitizer
from services.modules import ALL_MODULE_SLUGS
from services.modules.base import ModuleQueryParams, get_factory_settings_or_default


CHAT_SYSTEM_PROMPT = """You are the 360° Garments Factory Executive AI Assistant.
STRICT SECURITY & ACCURACY RULES:
1. You have ZERO access to raw database tables, SQL, CSVs, employee names, biometric punches, or individual salaries.
2. You may ONLY answer using the outputs of the 4 read-only summary tools:
   - get_overview_summary
   - get_module_details(module_slug)
   - get_alerts
   - compare_periods
3. NEVER invent, guess, or fabricate any number.
4. If a metric or module is in PARTIAL or MISSING_SOURCE mode (e.g., unit_fob or smv missing), clearly state which exact source field is missing and needed from the owner.
Be concise, factual, and executive-ready."""


ALLOWED_CHAT_TOOLS = {
    "get_overview_summary",
    "get_module_details",
    "get_alerts",
    "compare_periods",
}

_MODULE_KEYWORDS: Dict[str, List[str]] = {
    "npt": ["npt", "non-productive", "downtime", "idle", "lost time", "breakdown"],
    "samples": ["sample", "pp sample", "fit sample", "approval", "cad"],
    "attendance": ["attendance", "absent", "absenteeism", "manpower", "present", "machine ratio", "joiner"],
    "production": ["production", "sewing", "cutting", "efficiency", "dhu", "target", "output", "wip", "poly"],
    "monthly_summary": ["monthly summary", "mtd", "mom", "weighted efficiency", "month over month"],
    "after_shipment": ["after shipment", "cut to ship", "cut-to-ship", "reconciliation", "unaccounted", "shortage", "leftover"],
    "monthly_shipment": ["shipment", "fob", "cm", "otd", "on time delivery", "air shipment"],
    "order_value": ["order value", "order book", "capacity", "booking", "pipeline", "confirmed order"],
    "inventory": ["inventory", "stock", "store", "bom", "dead stock", "aging", "fabric", "trim"],
    "gate_pass": ["gate pass", "returnable", "overdue pass", "packing list", "security"],
    "overtime": ["overtime", "ot ", "ot cost", "eot", "ot2", "break-even", "breakeven", "roi"],
}


class ReadOnlySummaryToolkit:
    """
    Strictly read-only summary tool executor for 'Ask Your Dashboard' chat.
    Every tool delegates through SummarySanitizer (Layer 1 aggregates only, zero PII, zero SQL).
    """

    def __init__(self, db: Session, base_params: ModuleQueryParams) -> None:
        self.db = db
        self.base_params = base_params

    def get_overview_summary(self) -> Dict[str, Any]:
        return summary_sanitizer.build_executive_context(self.db, self.base_params)

    def get_module_details(self, module_slug: str) -> Dict[str, Any]:
        if module_slug not in ALL_MODULE_SLUGS:
            return {"error": f"Invalid module_slug '{module_slug}'. Valid: {ALL_MODULE_SLUGS}"}
        return summary_sanitizer.build_module_summary(self.db, module_slug, self.base_params)

    def get_alerts(self) -> Dict[str, Any]:
        ctx = summary_sanitizer.build_executive_context(self.db, self.base_params)
        return {
            "overall_status": ctx["overall_status"],
            "total_alerts": len(ctx["alerts"]),
            "alerts": ctx["alerts"],
        }

    def compare_periods(
        self,
        period_a_from: date,
        period_a_to: date,
        period_b_from: date,
        period_b_to: date,
        module_slug: str = "production",
    ) -> Dict[str, Any]:
        if module_slug not in ALL_MODULE_SLUGS:
            return {"error": f"Invalid module_slug '{module_slug}'"}
        pa = ModuleQueryParams(
            factory_id=self.base_params.factory_id,
            date_from=period_a_from,
            date_to=period_a_to,
            buyer=self.base_params.buyer,
            style_id=self.base_params.style_id,
            line_id=self.base_params.line_id,
            as_of_date=self.base_params.as_of_date,
        )
        pb = ModuleQueryParams(
            factory_id=self.base_params.factory_id,
            date_from=period_b_from,
            date_to=period_b_to,
            buyer=self.base_params.buyer,
            style_id=self.base_params.style_id,
            line_id=self.base_params.line_id,
            as_of_date=self.base_params.as_of_date,
        )
        res_a = summary_sanitizer.build_module_summary(self.db, module_slug, pa)
        res_b = summary_sanitizer.build_module_summary(self.db, module_slug, pb)

        deltas: Dict[str, Optional[float]] = {}
        for k, va in (res_a.get("kpis") or {}).items():
            vb = (res_b.get("kpis") or {}).get(k)
            if isinstance(va, (int, float)) and isinstance(vb, (int, float)):
                deltas[k] = round(float(vb) - float(va), 2)

        return scrub_pii(
            {
                "module_slug": module_slug,
                "period_a": {
                    "from": period_a_from.isoformat(),
                    "to": period_a_to.isoformat(),
                    "status": res_a["status"],
                    "missing_fields": res_a["missing_fields"],
                    "kpis": res_a["kpis"],
                },
                "period_b": {
                    "from": period_b_from.isoformat(),
                    "to": period_b_to.isoformat(),
                    "status": res_b["status"],
                    "missing_fields": res_b["missing_fields"],
                    "kpis": res_b["kpis"],
                },
                "deltas_b_minus_a": deltas,
            }
        )


def _detect_target_modules(question: str) -> List[str]:
    q = f" {question.lower()} "
    matched: List[str] = []
    for slug, keywords in _MODULE_KEYWORDS.items():
        if any(kw in q for kw in keywords):
            matched.append(slug)
    return matched


def _extract_iso_dates(question: str) -> List[date]:
    found: List[date] = []
    for m in re.findall(r"\b(\d{4}-\d{2}-\d{2})\b", question):
        try:
            found.append(date.fromisoformat(m))
        except ValueError:
            pass
    return found


def _build_grounded_chat_answer(
    question: str,
    tool_outputs: Dict[str, Any],
    missing_notices: List[str],
) -> str:
    lines: List[str] = []
    if "get_alerts" in tool_outputs:
        al_data = tool_outputs["get_alerts"]
        alerts = al_data.get("alerts", [])
        lines.append(f"**Active Alerts ({len(alerts)}):**")
        if alerts:
            for a in alerts[:6]:
                lines.append(f"- [{a['severity']}] `{a['code']}` ({a['module']}): {a['message']}")
        else:
            lines.append("- No active threshold alerts.")

    for key, val in tool_outputs.items():
        if key.startswith("get_module_details:"):
            slug = key.split(":", 1)[1]
            status = val.get("status")
            kpis = val.get("kpis", {})
            lines.append(f"**Module `{slug}` (Status: {status}):**")
            if status == "MISSING_SOURCE":
                lines.append(
                    f"- No source data ingested yet for `{slug}`. Needed: `{', '.join(val.get('missing_fields', []))}`."
                )
            else:
                non_null = {k: v for k, v in kpis.items() if v is not None}
                for k, v in list(non_null.items())[:8]:
                    lines.append(f"- `{k}`: **{v}**")
                if val.get("missing_fields"):
                    lines.append(
                        f"- *Partial Mode Notice:* Missing source field(s) `{', '.join(val['missing_fields'])}` — provide these to unlock full metrics."
                    )

        elif key == "compare_periods":
            lines.append(f"**Period Comparison (`{val.get('module_slug')}`):**")
            lines.append(f"- Period A ({val['period_a']['from']} to {val['period_a']['to']}): {val['period_a']['kpis']}")
            lines.append(f"- Period B ({val['period_b']['from']} to {val['period_b']['to']}): {val['period_b']['kpis']}")
            lines.append(f"- Deltas (B - A): {val['deltas_b_minus_a']}")

    if not lines and "get_overview_summary" in tool_outputs:
        ov = tool_outputs["get_overview_summary"]
        s = ov.get("summary", {})
        lines.append(
            f"**Factory Overview (`{ov.get('overall_status')}`):** "
            f"{s.get('full_modules', 0)} FULL, {s.get('partial_modules', 0)} PARTIAL, "
            f"{s.get('missing_modules', 0)} MISSING_SOURCE modules, with **{s.get('total_alerts', 0)}** active alerts."
        )

    if missing_notices:
        lines.append("")
        lines.append("**Data Completeness Notices:**")
        for n in missing_notices:
            lines.append(f"- {n}")

    return "\n".join(lines)


def answer_dashboard_question(
    db: Session,
    params: ModuleQueryParams,
    question: str,
    compare_range: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    settings = get_factory_settings_or_default(db, params.factory_id)
    toolkit = ReadOnlySummaryToolkit(db, params)

    tool_calls_executed: List[Dict[str, Any]] = []
    tool_outputs: Dict[str, Any] = {}
    cited_modules: List[str] = []
    missing_notices: List[str] = []

    q_lower = question.lower()
    target_modules = _detect_target_modules(question)

    # 1. Always support compare_periods if compare_range provided or 4 dates mentioned with 'compare'
    if compare_range:
        mod = compare_range.get("module_slug") or (target_modules[0] if target_modules else "production")
        res = toolkit.compare_periods(
            period_a_from=compare_range["period_a_from"],
            period_a_to=compare_range["period_a_to"],
            period_b_from=compare_range["period_b_from"],
            period_b_to=compare_range["period_b_to"],
            module_slug=mod,
        )
        tool_calls_executed.append({"tool": "compare_periods", "args": {"module_slug": mod}})
        tool_outputs["compare_periods"] = res
        cited_modules.append(mod)
    elif "compare" in q_lower:
        dates = _extract_iso_dates(question)
        if len(dates) >= 4:
            mod = target_modules[0] if target_modules else "production"
            res = toolkit.compare_periods(dates[0], dates[1], dates[2], dates[3], module_slug=mod)
            tool_calls_executed.append({"tool": "compare_periods", "args": {"module_slug": mod}})
            tool_outputs["compare_periods"] = res
            cited_modules.append(mod)

    # 2. Call get_alerts when asking about alerts/risks/bleeding/issues
    if any(w in q_lower for w in ("alert", "risk", "bleed", "issue", "problem", "overdue", "shortage", "why")):
        al = toolkit.get_alerts()
        tool_calls_executed.append({"tool": "get_alerts", "args": {}})
        tool_outputs["get_alerts"] = al

    # 3. Call get_module_details for each matched module
    for slug in target_modules[:3]:
        mod_summary = toolkit.get_module_details(slug)
        tool_calls_executed.append({"tool": "get_module_details", "args": {"module_slug": slug}})
        tool_outputs[f"get_module_details:{slug}"] = mod_summary
        if slug not in cited_modules:
            cited_modules.append(slug)
        if mod_summary.get("status") in ("PARTIAL", "MISSING_SOURCE") and mod_summary.get("missing_fields"):
            missing_notices.append(
                f"Module `{slug}` is in `{mod_summary['status']}` mode — missing source field(s): "
                f"`{', '.join(mod_summary['missing_fields'])}`."
            )

    # 4. Always fetch overview if no specific module matched (or overview asked)
    if not tool_calls_executed or any(w in q_lower for w in ("overview", "summary", "pulse", "overall", "all")):
        ov = toolkit.get_overview_summary()
        tool_calls_executed.append({"tool": "get_overview_summary", "args": {}})
        tool_outputs["get_overview_summary"] = ov

    overall_completeness = (
        tool_outputs.get("get_overview_summary", {}).get("overall_status")
        or toolkit.get_overview_summary()["overall_status"]
    )

    grounded_fallback = _build_grounded_chat_answer(question, tool_outputs, missing_notices)
    user_prompt = (
        f"Owner Question: {question}\n\n"
        f"Read-Only Sanitized Tool Outputs (ONLY source of truth):\n"
        f"{json.dumps(tool_outputs, indent=2)}"
    )
    llm_res = llm_adapter.generate(
        system_prompt=CHAT_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        factory_provider=settings.ai_provider,
        factory_model=settings.ai_model,
        fallback_text=grounded_fallback,
    )

    return {
        "question": question,
        "answer_markdown": llm_res.text or grounded_fallback,
        "tool_calls_executed": tool_calls_executed,
        "cited_modules": cited_modules,
        "missing_data_notices": missing_notices,
        "provider": llm_res.provider,
        "model": llm_res.model,
        "data_completeness": overall_completeness,
    }
