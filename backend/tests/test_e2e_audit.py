import io
import json
import math

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from app.core.database import Base, engine
from app.main import app
from services.modules import ALL_MODULE_SLUGS


def _assert_no_nan_or_inf(obj, path="root"):
    if isinstance(obj, float):
        assert not math.isnan(obj) and not math.isinf(obj), f"Invalid float at {path}: {obj}"
    elif isinstance(obj, dict):
        for k, v in obj.items():
            _assert_no_nan_or_inf(v, f"{path}.{k}")
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            _assert_no_nan_or_inf(item, f"{path}[{idx}]")


@pytest.fixture()
def audit_client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as client:
        yield client


def test_e2e_sql_readonly_firewall_rejects_all_mutations(audit_client: TestClient):
    fa = audit_client.post(
        "/api/v1/auth/onboard",
        json={
            "factory_name": "Audit SQL Guard Factory",
            "factory_code": "SQLG-01",
            "owner_name": "Audit Owner",
            "owner_email": "owner@sqlg.com",
            "owner_password": "Password123!",
        },
    ).json()
    headers = {"Authorization": f"Bearer {fa['access_token']}"}

    # Every non-SELECT / mutation / comment-obfuscated / stacked SQL statement MUST be rejected with 400
    malicious_queries = [
        "INSERT INTO daily_production (line_no) VALUES ('LINE-99')",
        "UPDATE daily_production SET sewing_output_qty = 0",
        "DELETE FROM factories",
        "DROP TABLE users",
        "ALTER TABLE factory_settings ADD COLUMN hacked INT",
        "TRUNCATE TABLE gate_passes",
        "EXEC xp_cmdshell 'whoami'",
        "SELECT 1; DELETE FROM factories",
        "/* stealth */ DELETE /* comment */ FROM commercial_orders",
        "WITH d AS (DELETE FROM users RETURNING *) SELECT * FROM d",
    ]
    for q in malicious_queries:
        resp = audit_client.post(
            "/api/v1/connectors/sql/validate-query",
            headers=headers,
            json={"query": q, "dialect": "postgresql"},
        )
        assert resp.status_code == 400, f"Expected 400 for query: {q}, got {resp.status_code}"

        # Also rejected when trying to save as a custom_select_query in column mapping
        map_resp = audit_client.post(
            "/api/v1/connectors/sql/map",
            headers=headers,
            json={
                "module_name": "daily_production",
                "custom_select_query": q,
                "mapping_json": {"line_no": "line_no"},
            },
        )
        assert map_resp.status_code == 400, f"Mapping accepted dangerous query: {q}"

    # Pure SELECT succeeds
    ok_resp = audit_client.post(
        "/api/v1/connectors/sql/validate-query",
        headers=headers,
        json={"query": "SELECT line_no, buyer, sewing_output_qty FROM vw_prod", "dialect": "mssql"},
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["is_read_only"] is True


def test_e2e_messy_only_onboarding_fallback_mode_and_isolation(audit_client: TestClient):
    """
    Simulate onboarding a factory using ONLY messy CSV + scanned Gate Pass image exports
    (NO FOB, NO SMV, NO Sample Tracker, NO line-level NPT logs).
    Verify all 11 dashboard cards, drill-downs, AI briefing, and tenant isolation work with zero crashes.
    """
    fa = audit_client.post(
        "/api/v1/auth/onboard",
        json={
            "factory_name": "Messy Exports Garments Ltd.",
            "factory_code": "MESSY-01",
            "owner_name": "Owner Messy",
            "owner_email": "owner@messy.com",
            "owner_password": "Password123!",
        },
    ).json()
    fb = audit_client.post(
        "/api/v1/auth/onboard",
        json={
            "factory_name": "Rival Factory B",
            "factory_code": "RIVAL-02",
            "owner_name": "Owner Rival",
            "owner_email": "owner@rival.com",
            "owner_password": "Password123!",
        },
    ).json()

    ha = {"Authorization": f"Bearer {fa['access_token']}"}
    hb = {"Authorization": f"Bearer {fb['access_token']}"}
    fid_a = fa["factory"]["id"]
    fid_b = fb["factory"]["id"]

    # 1. Upload messy Daily Production CSV (NO SMV, NO Target, NO Defects, WITH banner, #DIV/0!, G. TOTAL)
    messy_prod = (
        "MESSY EXPORTS GARMENTS LTD - DAILY SEWING PRINT SHEET\n"
        "DATE,LINE NO.,BUYER,STYLE,PO NO,MANPOWER,SEWING OUTPUT,EFF%,RMKS\n"
        '10/12/2026,Line 1,H&M,ST_101,OM-906206_01,40,800,#DIV/0!,"Shipment Ok-780 Pcs., Reject-04"\n'
        "10/12/2026,,,,OM-906206-02,35,700,#REF!,Normal\n"
        "G. TOTAL,,,,,75,1500,,\n"
        "MONTH WISE GRAND TOTAL,,,,,75,1500,,\n"
    ).encode("utf-8")
    r_prod = audit_client.post(
        "/api/v1/ingest/upload/daily_production",
        headers=ha,
        files={"file": ("prod.csv", messy_prod, "text/csv")},
    )
    assert r_prod.status_code == 200, r_prod.text
    assert r_prod.json()["result"]["rows_ingested"] == 2

    # 2. Upload messy Daily Attendance CSV (includes SAMPLE/CAD headcount for samples fallback!)
    messy_att = (
        "ATTENDANCE SHEET\n"
        "DATE,DEPARTMENT,SECTION,LINE NO.,ENROLLED,PRESENT,ABSENT,LEAVE\n"
        "10/12/2026,SEWING,FLOOR-1,LINE-01,50,44,5,1\n"
        "10/12/2026,SAMPLE,CAD,,20,19,1,0\n"
        "TOTAL,,,,70,63,6,1\n"
    ).encode("utf-8")
    assert (
        audit_client.post(
            "/api/v1/ingest/upload/daily_attendance",
            headers=ha,
            files={"file": ("att.csv", messy_att, "text/csv")},
        ).status_code
        == 200
    )

    # 3. Upload messy Monthly NPT Summary CSV ONLY (NO line-level daily_npt_logs!)
    messy_npt = (
        "MONTH,REASON,TOTAL NPT MINUTES,COST BDT\n"
        "2026-12,Machine Breakdown,300,1350\n"
        "GRAND TOTAL,,300,1350\n"
    ).encode("utf-8")
    assert (
        audit_client.post(
            "/api/v1/ingest/upload/monthly_npt_summary",
            headers=ha,
            files={"file": ("npt_m.csv", messy_npt, "text/csv")},
        ).status_code
        == 200
    )

    # 4. Upload Commercial Shipments CSV WITHOUT unit_fob and WITHOUT planned_ex_factory_date
    messy_ship = (
        "SHIP DATE,BUYER,STYLE,PO NO,SHIPPED QTY,MODE\n"
        "10/12/2026,H&M,ST-101,OM-906206-01,780,SEA\n"
    ).encode("utf-8")
    assert (
        audit_client.post(
            "/api/v1/ingest/upload/commercial_shipments",
            headers=ha,
            files={"file": ("ship.csv", messy_ship, "text/csv")},
        ).status_code
        == 200
    )

    # 5. Upload After Shipment Reconciliation CSV with shipped_qty=0 so RMKS fallback activates!
    messy_recon = (
        "DATE,BUYER,STYLE,PO NO,ORDER QTY,CUT QTY,SHIPPED QTY,RMKS\n"
        '10/12/2026,H&M,ST-101,OM-906206-01,800,820,0,"Shipment Ok-780 Pcs., Reject-10"\n'
    ).encode("utf-8")
    assert (
        audit_client.post(
            "/api/v1/ingest/upload/after_shipment_reconciliation",
            headers=ha,
            files={"file": ("recon.csv", messy_recon, "text/csv")},
        ).status_code
        == 200
    )

    # 6. Upload Commercial Orders CSV WITHOUT FOB and WITHOUT SMV
    messy_orders = (
        "ORDER DATE,EX FACTORY,BUYER,STYLE,PO NO,ORDER QTY,STATUS\n"
        "01/12/2026,28/12/2026,H&M,ST-101,OM-906206-01,800,Confirmed\n"
    ).encode("utf-8")
    assert (
        audit_client.post(
            "/api/v1/ingest/upload/commercial_orders",
            headers=ha,
            files={"file": ("orders.csv", messy_orders, "text/csv")},
        ).status_code
        == 200
    )

    # 7. Upload Scanned Gate Pass Image (Option E OCR) with PII bearer_name & ditto '"' marks
    img_buf = io.BytesIO()
    Image.new("RGB", (180, 90), color="white").save(img_buf, format="PNG")
    ocr_parse = audit_client.post(
        "/api/v1/ingest/ocr/parse",
        headers=ha,
        files={"file": ("gp_scan.png", img_buf.getvalue(), "image/png")},
        data={"doc_type": "gate_pass"},
    )
    assert ocr_parse.status_code == 200
    preview = ocr_parse.json()["preview"]
    assert (
        audit_client.post(
            "/api/v1/ingest/ocr/confirm",
            headers=ha,
            json={
                "preview_id": preview["preview_id"],
                "target_module": "gate_passes",
                "rows": preview["rows"],
            },
        ).status_code
        == 200
    )

    # --- Verify Dashboard Overview & ALL 11 Module Drill-Downs Render Cleanly ---
    ov = audit_client.get(f"/api/v1/dashboard/overview?factory_id={fid_a}", headers=ha)
    assert ov.status_code == 200
    ov_data = ov.json()
    _assert_no_nan_or_inf(ov_data)
    assert ov_data["status"] == "PARTIAL"
    assert set(ov_data["modules"].keys()) == set(ALL_MODULE_SLUGS)

    for slug in ALL_MODULE_SLUGS:
        mr = audit_client.get(f"/api/v1/modules/{slug}?factory_id={fid_a}", headers=ha)
        assert mr.status_code == 200, f"Module {slug} failed: {mr.text}"
        md = mr.json()
        _assert_no_nan_or_inf(md)
        assert md["status"] in ("FULL", "PARTIAL", "MISSING_SOURCE")

    # Verify specific Fallback Modes activated accurately
    prod_d = audit_client.get(f"/api/v1/modules/production?factory_id={fid_a}", headers=ha).json()
    assert prod_d["status"] == "PARTIAL"
    assert "smv" in prod_d["missing_fields"]
    assert prod_d["kpis"]["output_per_present_operator"] == 20.0

    npt_d = audit_client.get(f"/api/v1/modules/npt?factory_id={fid_a}", headers=ha).json()
    assert npt_d["status"] == "PARTIAL"
    assert "line_npt_logs" in npt_d["missing_fields"]
    assert npt_d["kpis"]["bdt_loss"] == 1350.0

    samp_d = audit_client.get(f"/api/v1/modules/samples?factory_id={fid_a}", headers=ha).json()
    assert samp_d["status"] == "PARTIAL"
    assert samp_d["missing_fields"] == ["sample_tracker"]
    assert samp_d["kpis"]["sample_cad_present_headcount"] == 19

    ship_d = audit_client.get(f"/api/v1/modules/monthly_shipment?factory_id={fid_a}", headers=ha).json()
    assert ship_d["status"] == "PARTIAL"
    assert "unit_fob" in ship_d["missing_fields"]
    assert ship_d["kpis"]["total_shipped_qty"] == 780

    ord_d = audit_client.get(f"/api/v1/modules/order_value?factory_id={fid_a}", headers=ha).json()
    assert ord_d["status"] == "PARTIAL"
    assert "unit_fob" in ord_d["missing_fields"] and "smv" in ord_d["missing_fields"]
    assert ord_d["kpis"]["confirmed_order_qty"] == 800

    recon_d = audit_client.get(f"/api/v1/modules/after_shipment?factory_id={fid_a}", headers=ha).json()
    assert recon_d["kpis"]["shipped_qty"] == 780
    assert recon_d["kpis"]["confirmed_rejects"] == 10

    # --- Verify AI Context & Briefing Strip PII & Enforce Tenant Isolation ---
    ctx_a = audit_client.get(f"/api/v1/ai/context-preview?factory_id={fid_a}", headers=ha)
    assert ctx_a.status_code == 200
    assert "Md. Rafiqul Islam" not in json.dumps(ctx_a.json())

    brief_a = audit_client.get(f"/api/v1/ai/briefing?period=morning&factory_id={fid_a}", headers=ha)
    assert brief_a.status_code == 200
    assert "Md. Rafiqul Islam" not in brief_a.text

    # Rival Factory B sees ZERO of Factory A's data and gets 403 on cross-tenant requests
    ov_b = audit_client.get(f"/api/v1/dashboard/overview?factory_id={fid_b}", headers=hb).json()
    assert ov_b["status"] == "MISSING_SOURCE"
    assert ov_b["summary"]["full_modules"] == 0
    assert ov_b["summary"]["partial_modules"] == 0
    assert audit_client.get(f"/api/v1/dashboard/overview?factory_id={fid_a}", headers=hb).status_code == 403
    assert audit_client.get(f"/api/v1/ai/context-preview?factory_id={fid_a}", headers=hb).status_code == 403
