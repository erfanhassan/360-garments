import io
import json
import sqlite3
from pathlib import Path

from fastapi.testclient import TestClient
from PIL import Image
import pytest

from app.connectors.sql_guard import ReadOnlySQLViolation, validate_read_only_sql
from app.core.database import Base, engine
from app.core.security import compute_hmac_signature
from app.main import app
from app.parsers import (
    clean_tabular_matrix,
    extract_remarks_fields,
    normalize_date,
    normalize_po_number,
    normalize_style_id,
)


@pytest.fixture(scope="module")
def client():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as c:
        yield c


def _onboard(client: TestClient, code: str, email: str):
    resp = client.post(
        "/api/v1/auth/onboard",
        json={
            "factory_name": f"Factory {code}",
            "factory_code": code,
            "owner_name": f"Owner {code}",
            "owner_email": email,
            "owner_password": "Password123!",
        },
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


# =====================================================================
# 1. Smart Parsers & Normalizers Unit Tests
# =====================================================================
def test_date_normalizer():
    assert normalize_date("15/03/2026", "DMY").iso == "2026-03-15"
    assert normalize_date("03/15/2026", "MDY").iso == "2026-03-15"
    assert normalize_date("25-02-26", "DMY").iso == "2026-02-25"
    assert normalize_date("2026-04-01").iso == "2026-04-01"

    future = normalize_date("2099-01-01")
    assert not future.is_valid
    assert future.warning and "future" in future.warning.lower()

    corrupt = normalize_date("99/99/2026")
    assert not corrupt.is_valid
    assert corrupt.value is None


def test_master_join_key_normalizer():
    assert normalize_po_number("  om-906206_01 ") == "OM-906206-01"
    assert normalize_po_number("PO# OM 906206/01") == "OM-906206-01"
    assert normalize_po_number("OM-906206-01") == "OM-906206-01"
    assert normalize_style_id("Style: st_4420/a ") == "ST-4420-A"


def test_remarks_nlp_extractor():
    rmks = "Shipment Ok-27804 Pcs., Reject-05, Rewash send-153 Pcs, Sub contract"
    res = extract_remarks_fields(rmks)
    assert res.extracted_shipped_qty == 27804
    assert res.extracted_reject_qty == 5
    assert res.extracted_rewash_qty == 153
    assert res.is_subcontract is True


def test_garment_print_sheet_cleaner():
    raw_matrix = [
        ["APEX GARMENTS LTD. - DAILY SEWING PRODUCTION REPORT"],
        ["Generated on 11/12/2026"],
        ["DATE", "LINE NO.", "BUYER", "STYLE", "PO NO", "SEWING", "", "EFF%", "RMKS"],
        ["", "", "", "", "", "TARGET", "OUTPUT", "", ""],
        ["10/12/2026", "LINE-01", "H&M", "ST_100", "OM-906206_01", 1200, 1150, "#DIV/0!", "Shipment Ok-1100 Pcs., Reject-05"],
        ["10/12/2026", None, None, None, "OM-906206-02", 1000, 980, "#REF!", "Rewash send-20 Pcs, Sub contract"],
        ["SUBTOTAL", "", "", "", "", 2200, 2130, "", ""],
        ["G. TOTAL", "", "", "", "", 2200, 2130, "", ""],
        ["MONTH WISE GRAND TOTAL", "", "", "", "", 50000, 48000, "", ""],
    ]
    cleaned = clean_tabular_matrix(raw_matrix)
    assert cleaned.stats.banner_rows_skipped == 2
    assert cleaned.stats.multi_row_headers_merged is True
    assert cleaned.stats.summary_rows_filtered == 3
    assert cleaned.stats.error_cells_stripped == 2
    assert cleaned.stats.forward_filled_cells == 3
    assert len(cleaned.rows) == 2
    # Row 2 inherited LINE NO., BUYER, STYLE from Row 1
    assert cleaned.rows[1]["LINE NO."] == "LINE-01"
    assert cleaned.rows[1]["BUYER"] == "H&M"
    assert cleaned.rows[1]["STYLE"] == "ST_100"
    assert cleaned.rows[0]["EFF%"] is None


def test_sql_readonly_guard():
    ok, _ = validate_read_only_sql("SELECT line_no, buyer FROM vw_production WHERE qty > 0")
    assert ok is True

    for dangerous in [
        "INSERT INTO t VALUES (1)",
        "UPDATE t SET x = 1",
        "DELETE FROM t",
        "DROP TABLE users",
        "ALTER TABLE users ADD x INT",
        "TRUNCATE TABLE daily_production",
        "EXEC sp_executesql N'SELECT 1'",
        "SELECT 1; DROP TABLE factories",
    ]:
        with pytest.raises(ReadOnlySQLViolation):
            validate_read_only_sql(dangerous)


# =====================================================================
# 2. Multi-Tenant Isolation, Settings, and All 5 Simultaneous Channels
# =====================================================================
def test_multi_tenant_and_all_5_channels_simultaneously(client: TestClient, tmp_path: Path):
    # Onboard two independent factories
    fa = _onboard(client, "FAC-A", "owner@faca.com")
    fb = _onboard(client, "FAC-B", "owner@facb.com")

    headers_a = {"Authorization": f"Bearer {fa['access_token']}"}
    headers_b = {"Authorization": f"Bearer {fb['access_token']}"}
    factory_a_id = fa["factory"]["id"]

    # Initially MISSING_SOURCE
    assert fa["data_completeness"] == "MISSING_SOURCE"

    # Verify default factory_settings business rules
    s_resp = client.get("/api/v1/factory/settings", headers=headers_a)
    assert s_resp.status_code == 200
    s_data = s_resp.json()["settings"]
    assert s_data["cost_per_minute_bdt"] == 4.5
    assert s_data["standard_monthly_hours"] == 208.0
    assert s_data["ot_multiplier"] == 2.0
    assert s_data["absenteeism_alert_threshold_pct"] == 8.0
    assert s_data["cut_to_ship_alert_pct"] == 97.0
    assert s_data["efficiency_alert_pct"] == 45.0
    assert s_data["currency"] == "USD / BDT"

    # RBAC check: create a VIEWER user and ensure they cannot mutate settings
    u_resp = client.post(
        "/api/v1/auth/users",
        headers=headers_a,
        json={
            "email": "viewer@faca.com",
            "full_name": "Audit Viewer",
            "password": "Password123!",
            "role": "VIEWER",
        },
    )
    assert u_resp.status_code == 201
    v_login = client.post(
        "/api/v1/auth/login",
        json={"email": "viewer@faca.com", "password": "Password123!", "factory_code": "FAC-A"},
    ).json()
    v_headers = {"Authorization": f"Bearer {v_login['access_token']}"}
    assert client.put("/api/v1/factory/settings", headers=v_headers, json={"ot_multiplier": 2.5}).status_code == 403

    # --- OPTION A: Direct External SQL (using a local SQLite replica) + Introspect + Map + Sync ---
    ext_db_path = tmp_path / "external_erp.db"
    ext_conn = sqlite3.connect(ext_db_path)
    ext_conn.execute(
        "CREATE TABLE erp_attendance (att_dt TEXT, dept TEXT, total_emp INT, present_emp INT, rmks TEXT)"
    )
    ext_conn.execute(
        "INSERT INTO erp_attendance VALUES ('10/12/2026', 'SEWING', 500, 470, 'Normal shift')"
    )
    ext_conn.commit()
    ext_conn.close()

    sql_create = client.post(
        "/api/v1/connectors/sql",
        headers=headers_a,
        json={
            "name": "On-Prem Attendance Replica",
            "module_name": "daily_attendance",
            "dialect": "sqlite",
            "database": str(ext_db_path),
            "username": "ro_user",
            "password": "super-secret-password",
        },
    )
    assert sql_create.status_code == 201, sql_create.text
    sql_conn_id = sql_create.json()["connection"]["id"]

    # Introspect external SQL schema
    intro = client.post(
        "/api/v1/connectors/sql/introspect",
        headers=headers_a,
        json={
            "connection_id": sql_conn_id,
            "target_module": "daily_attendance",
        },
    )
    assert intro.status_code == 200, intro.text
    assert intro.json()["schema"]["object_count"] == 1

    # Save visual column mapping
    map_resp = client.post(
        "/api/v1/connectors/sql/map",
        headers=headers_a,
        json={
            "connection_id": sql_conn_id,
            "module_name": "daily_attendance",
            "source_table_or_sheet": "erp_attendance",
            "mapping_json": {
                "attendance_date": "att_dt",
                "department": "dept",
                "total_enrolled": "total_emp",
                "present_count": "present_emp",
                "remarks": "rmks",
            },
        },
    )
    assert map_resp.status_code == 200
    mapping_id = map_resp.json()["mapping"]["id"]

    # Run read-only SQL sync
    sync_sql = client.post(
        f"/api/v1/connectors/sql/sync/{sql_conn_id}",
        headers=headers_a,
        json={"module_name": "daily_attendance", "mapping_id": mapping_id},
    )
    assert sync_sql.status_code == 200, sync_sql.text
    assert sync_sql.json()["result"]["rows_ingested"] == 1
    assert sync_sql.json()["data_completeness"] == "FULL"

    # --- OPTION B: REST API / ERP Webhook Push with X-API-Key + HMAC-SHA256 ---
    wh_create = client.post(
        "/api/v1/connectors/webhook",
        headers=headers_a,
        json={"name": "ERP Overtime Push", "module_name": "daily_overtime"},
    )
    assert wh_create.status_code == 201
    api_key = wh_create.json()["credentials_once"]["x_api_key"]
    hmac_secret = wh_create.json()["credentials_once"]["hmac_secret"]

    wh_payload = json.dumps(
        {
            "records": [
                {
                    "ot_date": "10/12/2026",
                    "department": "SEWING",
                    "line_no": "line 4",
                    "employee_count": 40,
                    "ot_hours": 80.0,
                    "ot_cost_bdt": 14400.0,
                }
            ]
        }
    ).encode("utf-8")

    # Bad signature rejected
    bad_wh = client.post(
        f"/api/v1/ingest/webhook/{factory_a_id}/daily_overtime",
        content=wh_payload,
        headers={
            "Content-Type": "application/json",
            "X-API-Key": api_key,
            "X-Signature-256": "sha256=invalid",
        },
    )
    assert bad_wh.status_code == 401

    # Valid signature accepted
    good_sig = compute_hmac_signature(hmac_secret, wh_payload)
    good_wh = client.post(
        f"/api/v1/ingest/webhook/{factory_a_id}/daily_overtime",
        content=wh_payload,
        headers={
            "Content-Type": "application/json",
            "X-API-Key": api_key,
            "X-Signature-256": good_sig,
        },
    )
    assert good_wh.status_code == 200, good_wh.text
    assert good_wh.json()["result"]["rows_ingested"] == 1

    # --- OPTION C: Automated Folder Sync + Archive + Checksum Deduplication ---
    watch_dir = tmp_path / "watch_orders"
    watch_dir.mkdir()
    csv_text = "ORDER DATE,BUYER,STYLE,PO NO,ORDER QTY,FOB\n05/12/2026,ZARA,st_900,om_906206_01,5000,8.5\n"
    (watch_dir / "orders_dec.csv").write_text(csv_text, encoding="utf-8")

    sync_create = client.post(
        "/api/v1/connectors/sync",
        headers=headers_a,
        json={
            "name": "Orders Folder Watch",
            "module_name": "commercial_orders",
            "sync_mode": "local_folder",
            "folder_path": str(watch_dir),
            "sync_interval_minutes": 15,
        },
    )
    assert sync_create.status_code == 201
    sync_conn_id = sync_create.json()["connection"]["id"]

    run1 = client.post(f"/api/v1/connectors/sync/{sync_conn_id}/run", headers=headers_a)
    assert run1.status_code == 200
    assert run1.json()["result"]["rows_ingested"] == 1
    assert (watch_dir / "archive" / "orders_dec.csv").exists()

    # Re-drop exact same file -> skipped by SHA-256 deduplication!
    (watch_dir / "orders_dec_dup.csv").write_text(csv_text, encoding="utf-8")
    run2 = client.post(f"/api/v1/connectors/sync/{sync_conn_id}/run", headers=headers_a)
    assert run2.status_code == 200
    assert run2.json()["result"]["rows_ingested"] == 0
    assert run2.json()["result"]["metadata"]["files_processed"][0]["status"] == "DUPLICATE_SKIPPED"

    # --- OPTION D: Drag-and-Drop Messy File Uploader ---
    messy_csv = (
        "DAILY PRODUCTION PRINT SHEET\n"
        "DATE,LINE NO.,BUYER,STYLE,PO NO,SEWING OUTPUT,EFF%,RMKS\n"
        '10/12/2026,Line 1,H&M,ST-4420,OM-906206_01,1250,#DIV/0!,"Shipment Ok-27804 Pcs., Reject-05, Rewash send-153 Pcs, Sub contract"\n'
        "10/12/2026,,,,OM-906206-02,900,#VALUE!,Normal\n"
        "G. TOTAL,,,,,2150,,\n"
    ).encode("utf-8")

    up_resp = client.post(
        "/api/v1/ingest/upload/daily_production",
        headers=headers_a,
        files={"file": ("messy_prod.csv", messy_csv, "text/csv")},
        data={"preview_only": "false"},
    )
    assert up_resp.status_code == 200, up_resp.text
    assert up_resp.json()["result"]["rows_ingested"] == 2

    # Verify normalized PO, forward-filled LINE/BUYER/STYLE, and extracted RMKS stored in DB
    prod_recs = client.get("/api/v1/factory/modules/daily_production/records", headers=headers_a).json()
    assert prod_recs["count"] == 2
    assert prod_recs["data_completeness"] == "FULL"
    first_with_rmks = next(r for r in prod_recs["records"] if r["extracted_shipped_qty"] == 27804)
    assert first_with_rmks["po_number"] == "OM-906206-01"
    assert first_with_rmks["extracted_reject_qty"] == 5
    assert first_with_rmks["extracted_rewash_qty"] == 153
    assert first_with_rmks["is_subcontract"] is True

    # --- OPTION E: Vision / OCR Gate Pass Parser + Ditto Mark Resolution + 1-Click Confirm ---
    img_buf = io.BytesIO()
    Image.new("RGB", (200, 100), color="white").save(img_buf, format="PNG")
    img_bytes = img_buf.getvalue()

    ocr_parse = client.post(
        "/api/v1/ingest/ocr/parse",
        headers=headers_a,
        files={"file": ("gate_pass_scan.png", img_bytes, "image/png")},
        data={"doc_type": "gate_pass"},
    )
    assert ocr_parse.status_code == 200, ocr_parse.text
    preview = ocr_parse.json()["preview"]
    assert preview["ditto_marks_resolved"] >= 1
    assert preview["rows"][1]["pass_no"] == preview["rows"][0]["pass_no"]

    ocr_confirm = client.post(
        "/api/v1/ingest/ocr/confirm",
        headers=headers_a,
        json={
            "preview_id": preview["preview_id"],
            "target_module": "gate_passes",
            "rows": preview["rows"],
        },
    )
    assert ocr_confirm.status_code == 200, ocr_confirm.text
    assert ocr_confirm.json()["result"]["rows_ingested"] == len(preview["rows"])
    assert ocr_confirm.json()["data_completeness"] == "FULL"

    # --- Verify Multi-Tenant Isolation: Factory B sees ZERO of Factory A's data ---
    comp_a = client.get("/api/v1/factory/completeness", headers=headers_a).json()
    comp_b = client.get("/api/v1/factory/completeness", headers=headers_b).json()
    assert comp_a["data_completeness"] == "PARTIAL"
    assert comp_a["full_modules"] == 5  # All 5 channels populated 5 distinct modules simultaneously!
    assert comp_b["data_completeness"] == "MISSING_SOURCE"
    assert comp_b["full_modules"] == 0
    assert len(client.get("/api/v1/connectors", headers=headers_b).json()["connections"]) == 0
