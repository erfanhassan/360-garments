from datetime import date, timedelta
import json

from fastapi.testclient import TestClient
import pytest

from app.core.database import Base, SessionLocal, engine
from app.main import app
from app.models import (
    CommercialOrder,
    CommercialShipment,
    DailyAttendance,
    DailyNPTLog,
    DailyOvertime,
    DailyProduction,
    GatePass,
    SampleTracker,
)
from services.ai import ALLOWED_CHAT_TOOLS, MultiProviderLLMAdapter, scrub_pii, summary_sanitizer
from services.modules import ModuleQueryParams


@pytest.fixture()
def seeded_env():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as client:
        fa = client.post(
            "/api/v1/auth/onboard",
            json={
                "factory_name": "Apex Knitwear Ltd.",
                "factory_code": "APEX-AI",
                "owner_name": "Erfan Hassan",
                "owner_email": "owner@apexai.com",
                "owner_password": "Password123!",
            },
        ).json()
        fb = client.post(
            "/api/v1/auth/onboard",
            json={
                "factory_name": "Other Factory",
                "factory_code": "OTHER-AI",
                "owner_name": "Other Owner",
                "owner_email": "owner@otherai.com",
                "owner_password": "Password123!",
            },
        ).json()

        fid = fa["factory"]["id"]
        today = date(2026, 12, 11)
        db = SessionLocal()
        try:
            # Seed correlated LINE-04 operational data + sensitive PII/salary fields
            db.add_all(
                [
                    DailyProduction(
                        factory_id=fid,
                        production_date=today,
                        line_no="LINE-04",
                        buyer="H&M",
                        style_id="ST-400",
                        smv=10.0,
                        manpower=40,
                        working_hours=8.0,
                        sewing_output_qty=700,  # 7000 / 19200 = 36.46% eff (< 45%)
                        target_qty=1000,
                    ),
                    DailyNPTLog(
                        factory_id=fid,
                        log_date=today,
                        line_no="LINE-04",
                        buyer="H&M",
                        style_id="ST-400",
                        responsible_department="MECHANIC",
                        reason_category="Machine Breakdown",
                        operators_affected=15,
                        npt_minutes=40.0,  # 600 mins * 4.5 = 2700 BDT
                        lost_man_minutes=600.0,
                    ),
                    DailyAttendance(
                        factory_id=fid,
                        attendance_date=today,
                        category="SEWING_LINE",
                        line_no="LINE-04",
                        role_group="OP",
                        total_enrolled=50,
                        present_count=43,
                        absent_count=7,  # 14% absenteeism (> 8%)
                        leave_count=0,
                        shifting_count=0,
                    ),
                    DailyOvertime(
                        factory_id=fid,
                        ot_date=today,
                        line_no="LINE-04",
                        employee_count=20,
                        approved_ot_hours=80.0,
                        basic_monthly_salary_bdt=12480.0,  # PII/salary MUST NOT leak to AI!
                        ot_extra_output_qty=40,
                        unit_cm_bdt=100.0,  # 4000 BDT < 9600 BDT -> OT_BELOW_BREAKEVEN
                    ),
                    # Shipment without unit_fob -> PARTIAL mode missing unit_fob
                    CommercialShipment(
                        factory_id=fid,
                        shipment_date=today,
                        buyer="H&M",
                        style_id="ST-400",
                        po_number="PO-400",
                        shipped_qty=1500,
                        ship_mode="SEA",
                    ),
                    CommercialOrder(
                        factory_id=fid,
                        order_date=today - timedelta(days=20),
                        ex_factory_date=today + timedelta(days=15),
                        buyer="H&M",
                        style_id="ST-400",
                        po_number="PO-400",
                        order_qty=5000,
                        fob_price_usd=9.5,
                        order_status="Confirmed",
                    ),
                    GatePass(
                        factory_id=fid,
                        pass_no="GP-101",
                        pass_date=today - timedelta(days=10),
                        expected_return_date=today - timedelta(days=2),
                        direction="OUT",
                        description="Wash send",
                        in_out_qty=300,
                        return_qty=100,
                        is_returnable=True,
                        bearer_name="Md. Rafiqul Islam",  # PII MUST NOT leak!
                    ),
                    SampleTracker(
                        factory_id=fid,
                        request_date=today - timedelta(days=5),
                        target_date=today - timedelta(days=1),
                        buyer="H&M",
                        style_id="ST-400",
                        sample_type="PP",
                        status="Materials Pending",
                        merchandiser="Sadia Rahman",  # PII MUST NOT leak!
                    ),
                ]
            )
            db.commit()
        finally:
            db.close()

        yield {
            "client": client,
            "headers_a": {"Authorization": f"Bearer {fa['access_token']}"},
            "headers_b": {"Authorization": f"Bearer {fb['access_token']}"},
            "fid_a": fid,
            "fid_b": fb["factory"]["id"],
            "today": today,
        }


def test_privacy_firewall_strips_all_pii_and_raw_records(seeded_env):
    db = SessionLocal()
    try:
        ctx = summary_sanitizer.build_executive_context(
            db, ModuleQueryParams(factory_id=seeded_env["fid_a"], as_of_date=seeded_env["today"])
        )
    finally:
        db.close()

    serialized = json.dumps(ctx)
    # Zero PII, individual salaries, or raw row lists allowed
    assert "Md. Rafiqul Islam" not in serialized
    assert "Sadia Rahman" not in serialized
    assert "basic_monthly_salary_bdt" not in serialized
    assert "12480.0" not in serialized
    assert '"records"' not in serialized

    # Verify required executive context structure
    assert len(ctx["modules"]) == 11
    assert len(ctx["alerts"]) >= 3
    assert len(ctx["rankings"]["top_5_lines"]) >= 1
    assert len(ctx["rankings"]["top_5_buyers"]) >= 1
    assert ctx["rankings"]["top_5_npt_departments"][0]["department"] == "MECHANIC"

    # Direct scrub_pii check for emails & phone numbers
    scrubbed = scrub_pii(
        {"employee_name": "John", "salary": 50000, "note": "Contact boss@factory.com or +8801712345678"}
    )
    assert "employee_name" not in scrubbed
    assert "salary" not in scrubbed
    assert "[REDACTED_EMAIL]" in scrubbed["note"]
    assert "[REDACTED_PHONE]" in scrubbed["note"]


def test_multi_provider_adapter_resolution():
    adapter = MultiProviderLLMAdapter()
    # Without external API keys in test env, safely resolves to deterministic grounded engine
    provider, model = adapter.resolve_provider("gemini", None)
    assert provider == "deterministic"
    assert model


def test_morning_and_evening_executive_briefings(seeded_env):
    c = seeded_env["client"]
    h = seeded_env["headers_a"]
    fid = seeded_env["fid_a"]

    resp = c.get(f"/api/v1/ai/briefing?period=morning&factory_id={fid}", headers=h)
    assert resp.status_code == 200, resp.text
    data = resp.json()

    assert data["period"] == "morning"
    assert data["briefing_id"] is not None
    assert data["data_completeness"] == "PARTIAL"
    assert "(a) Factory Pulse" in data["briefing_markdown"]
    assert "(b) What Is Bleeding Time or Money Today" in data["briefing_markdown"]
    assert "(c) Missing/Incomplete Data Warnings" in data["briefing_markdown"]
    assert "(d) Top 3 Action Items" in data["briefing_markdown"]
    assert "email_subject" in data["email_format"]
    assert "email_plain_text" in data["email_format"]
    assert "email_html" in data["email_format"]
    assert "copy_ready_text" in data["email_format"]

    # Evening briefing also works
    ev = c.get(f"/api/v1/ai/briefing?period=evening&factory_id={fid}&save=false", headers=h)
    assert ev.status_code == 200
    assert ev.json()["period"] == "evening"


def test_ask_your_dashboard_chat_tools_and_partial_notice(seeded_env):
    c = seeded_env["client"]
    h = seeded_env["headers_a"]
    fid = seeded_env["fid_a"]

    # Ask about monthly shipment FOB (which is in PARTIAL mode because unit_fob is missing!)
    resp = c.post(
        "/api/v1/ai/chat",
        headers=h,
        json={
            "factory_id": fid,
            "question": "What is our monthly shipment FOB value and any active alerts?",
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()

    called_tools = {t["tool"] for t in data["tool_calls_executed"]}
    assert called_tools.issubset(ALLOWED_CHAT_TOOLS)
    assert "get_module_details" in called_tools
    assert "get_alerts" in called_tools
    # Must explicitly warn the owner about missing unit_fob!
    assert any("unit_fob" in n for n in data["missing_data_notices"])
    assert "unit_fob" in data["answer_markdown"]

    # Test compare_periods tool
    cmp_resp = c.post(
        "/api/v1/ai/chat",
        headers=h,
        json={
            "factory_id": fid,
            "question": "Compare production between last week and this week",
            "compare_range": {
                "period_a_from": "2026-12-01",
                "period_a_to": "2026-12-05",
                "period_b_from": "2026-12-06",
                "period_b_to": "2026-12-12",
                "module_slug": "production",
            },
        },
    )
    assert cmp_resp.status_code == 200
    assert any(t["tool"] == "compare_periods" for t in cmp_resp.json()["tool_calls_executed"])


def test_explain_alert_cross_module_correlation_and_tenant_isolation(seeded_env):
    c = seeded_env["client"]
    h = seeded_env["headers_a"]
    fid_a = seeded_env["fid_a"]
    fid_b = seeded_env["fid_b"]

    # Explain OT_BELOW_BREAKEVEN on LINE-04 -> must correlate NPT, attendance, and production on LINE-04!
    resp = c.post(
        "/api/v1/ai/explain-alert",
        headers=h,
        json={
            "factory_id": fid_a,
            "alert_code": "OT_BELOW_BREAKEVEN",
            "module_slug": "overtime",
            "entity": "LINE-04",
            "alert_message": "Line LINE-04 OT cost exceeds extra CM value.",
        },
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["scoped_line_id"] == "LINE-04"
    signal_modules = {s["module"] for s in data["correlated_signals"]}
    assert {"npt", "attendance", "production", "overtime"}.issubset(signal_modules)
    assert "MECHANIC" in data["root_cause_narrative"] or any(
        "MECHANIC" in s["signal"] for s in data["correlated_signals"]
    )

    # Cross-tenant access MUST be blocked with 403
    assert c.get(f"/api/v1/ai/briefing?factory_id={fid_b}", headers=h).status_code == 403
    assert (
        c.post(
            "/api/v1/ai/chat",
            headers=h,
            json={"factory_id": fid_b, "question": "Show alerts"},
        ).status_code
        == 403
    )
    assert (
        c.post(
            "/api/v1/ai/explain-alert",
            headers=h,
            json={
                "factory_id": fid_b,
                "alert_code": "HIGH_ABSENTEEISM",
                "module_slug": "attendance",
            },
        ).status_code
        == 403
    )
