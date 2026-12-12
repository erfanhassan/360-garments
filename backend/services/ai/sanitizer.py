import re
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from services.modules import (
    ALL_MODULE_SLUGS,
    ModuleQueryParams,
    calculate_dashboard_overview,
    run_module,
)


# Defense-in-depth blocklist of any PII, salary, biometric, or credential keys
FORBIDDEN_PII_KEYS = {
    "employee_name",
    "worker_name",
    "full_name",
    "bearer_name",
    "merchandiser",
    "email",
    "phone",
    "mobile",
    "national_id",
    "nid",
    "biometric_id",
    "punch_time",
    "punches",
    "basic_monthly_salary_bdt",
    "basic_salary",
    "salary",
    "hourly_ot_rate_bdt",
    "hashed_password",
    "password",
    "api_key",
    "hmac_secret",
    "encrypted_credentials",
}

_EMAIL_RE = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"\b(?:\+?\d{1,3}[\s\-]?)?\d{10,13}\b")


def scrub_pii(obj: Any) -> Any:
    """Recursively strip forbidden PII/salary/biometric keys and redact email/phone patterns."""
    if isinstance(obj, dict):
        cleaned: Dict[str, Any] = {}
        for k, v in obj.items():
            if str(k).lower() in FORBIDDEN_PII_KEYS:
                continue
            cleaned[k] = scrub_pii(v)
        return cleaned
    if isinstance(obj, list):
        return [scrub_pii(item) for item in obj]
    if isinstance(obj, str):
        text = _EMAIL_RE.sub("[REDACTED_EMAIL]", obj)
        text = _PHONE_RE.sub("[REDACTED_PHONE]", text)
        return text
    return obj


class SummarySanitizer:
    """
    Strict Security & Privacy Firewall between Layer 1 (Deterministic SQL/Python)
    and Layer 2 (LLM Reasoning).
    - NEVER executes raw SQL queries.
    - NEVER reads raw CSV rows or DB tables directly.
    - NEVER exposes individual employee names, biometric punches, or individual salaries.
    - Reads ONLY from Layer 1 deterministic module outputs.
    """

    def build_executive_context(
        self, db: Session, params: ModuleQueryParams
    ) -> Dict[str, Any]:
        """
        Produce a compact, PII-free Executive Context JSON containing:
        - Aggregated KPIs & status (FULL / PARTIAL / MISSING_SOURCE) for all 11 modules
        - Active threshold alerts
        - Top/bottom 5 lines, top 5 buyers, and top 5 NPT departments/reasons
        """
        overview = calculate_dashboard_overview(db, params)

        # Gather compact top-N rankings from Layer 1 module outputs (no raw records!)
        prod = run_module(db, "production", params)
        npt = run_module(db, "npt", params)
        ship = run_module(db, "monthly_shipment", params)
        orders = run_module(db, "order_value", params)

        # Top & Bottom 5 Sewing Lines
        line_entries = prod.series.get("by_line", [])
        if any(l.get("line_efficiency_pct") is not None for l in line_entries):
            ranked_lines = sorted(
                line_entries,
                key=lambda x: (
                    x.get("line_efficiency_pct") if x.get("line_efficiency_pct") is not None else -1.0,
                    x.get("sewing_output") or 0,
                ),
                reverse=True,
            )
        else:
            ranked_lines = sorted(
                line_entries,
                key=lambda x: x.get("sewing_output") or 0,
                reverse=True,
            )

        top_5_lines = ranked_lines[:5]
        bottom_5_lines = list(reversed(ranked_lines[-5:])) if ranked_lines else []

        # Top 5 Buyers (combining shipment & order book aggregates)
        buyer_agg: Dict[str, Dict[str, Any]] = {}
        for b in ship.series.get("by_buyer", []):
            name = b["buyer"]
            buyer_agg[name] = {
                "buyer": name,
                "shipped_qty": b.get("shipped_qty", 0),
                "shipped_fob_usd": b.get("fob_usd"),
                "confirmed_order_qty": 0,
                "confirmed_order_value_usd": None,
            }
        for b in orders.series.get("by_buyer", []):
            name = b["buyer"]
            if name not in buyer_agg:
                buyer_agg[name] = {
                    "buyer": name,
                    "shipped_qty": 0,
                    "shipped_fob_usd": None,
                    "confirmed_order_qty": 0,
                    "confirmed_order_value_usd": None,
                }
            buyer_agg[name]["confirmed_order_qty"] = b.get("order_qty", 0)
            buyer_agg[name]["confirmed_order_value_usd"] = b.get("value_usd")

        top_5_buyers = sorted(
            buyer_agg.values(),
            key=lambda x: (x.get("confirmed_order_qty", 0) + x.get("shipped_qty", 0)),
            reverse=True,
        )[:5]

        # Top 5 NPT Departments & Reasons
        top_5_npt_departments = npt.series.get("by_department", [])[:5]
        top_5_npt_reasons = npt.series.get("by_reason", [])[:5]

        context = {
            "factory_id": params.factory_id,
            "as_of_date": params.as_of_date.isoformat(),
            "date_from": params.date_from.isoformat() if params.date_from else None,
            "date_to": params.date_to.isoformat() if params.date_to else None,
            "overall_status": overview["status"],
            "summary": overview["summary"],
            "modules": overview["modules"],
            "alerts": overview["alerts"],
            "rankings": {
                "top_5_lines": top_5_lines,
                "bottom_5_lines": bottom_5_lines,
                "top_5_buyers": top_5_buyers,
                "top_5_npt_departments": top_5_npt_departments,
                "top_5_npt_reasons": top_5_npt_reasons,
            },
        }
        return scrub_pii(context)

    def build_module_summary(
        self, db: Session, module_slug: str, params: ModuleQueryParams
    ) -> Dict[str, Any]:
        """
        Return ONLY aggregated KPIs, alerts, status, missing_fields, and compact
        PII-free series for a single module — NEVER raw individual records.
        """
        if module_slug not in ALL_MODULE_SLUGS:
            raise KeyError(f"Unknown module_slug '{module_slug}'")

        res = run_module(db, module_slug, params)
        sanitized_series: Dict[str, Any] = {}
        for key, val in (res.series or {}).items():
            if isinstance(val, list):
                sanitized_series[key] = val[:15]
            else:
                sanitized_series[key] = val

        payload = {
            "module_slug": res.module_slug,
            "status": res.status,
            "missing_fields": res.missing_fields,
            "kpis": res.kpis,
            "alerts": res.alerts,
            "series": sanitized_series,
            "record_count": len(res.records),
        }
        return scrub_pii(payload)


summary_sanitizer = SummarySanitizer()
