from datetime import date, timedelta

from fastapi.testclient import TestClient
import pytest

from app.core.database import Base, SessionLocal, engine
from app.main import app
from app.models import (
    AfterShipmentReconciliation,
    CommercialOrder,
    CommercialShipment,
    DailyAttendance,
    DailyNPTLog,
    DailyOvertime,
    DailyProduction,
    Factory,
    FactorySettings,
    GatePass,
    InventoryLedger,
    MonthlyNPTSummary,
    SampleTracker,
)
from services.modules import (
    ALL_MODULE_SLUGS,
    ModuleQueryParams,
    calculate_dashboard_overview,
    run_module,
)
from services.modules.base import safe_div, safe_pct


@pytest.fixture()
def db_session():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _create_factory(db, code: str = "CALC-01") -> Factory:
    f = Factory(name=f"Factory {code}", code=code)
    db.add(f)
    db.flush()
    db.add(FactorySettings(factory_id=f.id))
    db.commit()
    db.refresh(f)
    return f


# =====================================================================
# 1. Division-by-Zero Guards
# =====================================================================
def test_division_by_zero_guards():
    assert safe_div(100, 0) is None
    assert safe_div(100, 0, default=0.0) == 0.0
    assert safe_div(None, 10) is None
    assert safe_pct(50, 0) is None
    assert safe_pct(50, 0, default=0.0) == 0.0
    assert safe_pct(25, 100) == 25.0


# =====================================================================
# 2. Module 1: npt (Full Math + Hidden Idle Alert + Fallback Mode)
# =====================================================================
def test_npt_full_and_fallback(db_session):
    f1 = _create_factory(db_session, "NPT-FULL")
    today = date(2026, 12, 11)

    # 50 operators * 8h (480m) = 24,000 available_minutes
    # 1,000 pcs * 12.0 SMV = 12,000 produced_minutes
    # Logged NPT: 10 ops * 60 mins = 600 mins -> BDT loss = 600 * 4.5 = 2700 BDT
    # Unlogged idle = 24,000 - 12,000 - 600 = 11,400 mins -> triggers HIDDEN_IDLE_TIME
    db_session.add(
        DailyProduction(
            factory_id=f1.id,
            production_date=today,
            line_no="LINE-01",
            buyer="H&M",
            style_id="ST-1",
            smv=12.0,
            manpower=50,
            working_hours=8.0,
            sewing_output_qty=1000,
        )
    )
    db_session.add(
        DailyNPTLog(
            factory_id=f1.id,
            log_date=today,
            line_no="LINE-01",
            buyer="H&M",
            style_id="ST-1",
            responsible_department="MECHANIC",
            reason_category="Machine Breakdown",
            npt_minutes=60.0,
            operators_affected=10,
            lost_man_minutes=600.0,
        )
    )
    db_session.commit()

    res = run_module(db_session, "npt", ModuleQueryParams(factory_id=f1.id, as_of_date=today))
    assert res.status == "FULL"
    assert res.kpis["logged_npt_minutes"] == 600.0
    assert res.kpis["available_minutes"] == 24000.0
    assert res.kpis["npt_pct"] == 2.5
    assert res.kpis["unlogged_idle_minutes"] == 11400.0
    assert res.kpis["bdt_loss"] == 2700.0
    assert any(a["code"] == "HIDDEN_IDLE_TIME" for a in res.alerts)
    assert res.series["by_department"][0]["department"] == "MECHANIC"

    # Fallback mode: only monthly_npt_summary, no line_npt_logs or SMV
    f2 = _create_factory(db_session, "NPT-FALLBACK")
    db_session.add(
        MonthlyNPTSummary(
            factory_id=f2.id,
            year_month="2026-12",
            responsible_department="CUTTING",
            reason_category="Input Waiting",
            total_npt_minutes=400.0,
            total_lost_man_minutes=400.0,
            estimated_cost_bdt=1800.0,
        )
    )
    db_session.commit()

    fb = run_module(db_session, "npt", ModuleQueryParams(factory_id=f2.id, as_of_date=today))
    assert fb.status == "PARTIAL"
    assert "line_npt_logs" in fb.missing_fields
    assert "smv" in fb.missing_fields
    assert fb.kpis["bdt_loss"] == 1800.0


# =====================================================================
# 3. Module 2: samples (Full Math + PP Sample Alert + Fallback Mode)
# =====================================================================
def test_samples_full_and_fallback(db_session):
    f1 = _create_factory(db_session, "SMP-FULL")
    today = date(2026, 12, 11)

    db_session.add_all(
        [
            # On-time submitted & approved 1st attempt
            SampleTracker(
                factory_id=f1.id,
                request_date=today - timedelta(days=5),
                target_date=today,
                submission_date=today,
                buyer="ZARA",
                style_id="ST-10",
                sample_type="Fit",
                status="Approved",
                attempt_number=1,
            ),
            # PP Sample Materials Pending before bulk sewing start -> CRITICAL alert
            SampleTracker(
                factory_id=f1.id,
                request_date=today - timedelta(days=4),
                target_date=today - timedelta(days=1),
                bulk_sewing_start_date=today + timedelta(days=5),
                buyer="H&M",
                style_id="ST-20",
                sample_type="PP",
                status="Materials Pending",
                attempt_number=1,
            ),
        ]
    )
    db_session.commit()

    res = run_module(db_session, "samples", ModuleQueryParams(factory_id=f1.id, as_of_date=today))
    assert res.status == "FULL"
    assert res.kpis["due_today"] == 1
    assert res.kpis["submitted_today"] == 1
    assert res.kpis["overdue_backlog"] == 1
    assert res.kpis["on_time_submission_pct"] == 50.0
    assert res.kpis["first_time_approval_pct"] == 100.0
    assert any(a["code"] == "PP_SAMPLE_CRITICAL" for a in res.alerts)

    # Fallback mode: sample_tracker empty -> pulls SAMPLE/CAD attendance + gate_passes
    f2 = _create_factory(db_session, "SMP-FB")
    db_session.add(
        DailyAttendance(
            factory_id=f2.id,
            attendance_date=today,
            department="SAMPLE",
            section="CAD",
            total_enrolled=25,
            present_count=23,
            absent_count=2,
        )
    )
    db_session.add(
        GatePass(
            factory_id=f2.id,
            pass_no="GP-99",
            pass_date=today,
            direction="OUT",
            description="PP Sample dispatch to buyer",
            in_out_qty=6,
            goods_category="SAMPLE",
        )
    )
    db_session.commit()

    fb = run_module(db_session, "samples", ModuleQueryParams(factory_id=f2.id, as_of_date=today))
    assert fb.status == "PARTIAL"
    assert fb.missing_fields == ["sample_tracker"]
    assert fb.kpis["sample_cad_present_headcount"] == 23
    assert fb.kpis["gate_pass_sample_dispatches"] == 1


# =====================================================================
# 4. Module 3: attendance (Strength Validation, Man-to-Machine, Alert)
# =====================================================================
def test_attendance_math_and_alerts(db_session):
    f = _create_factory(db_session, "ATT-01")
    today = date(2026, 12, 11)

    db_session.add_all(
        [
            # Sewing line with 12% absenteeism (> 8% threshold) & 40 machines
            DailyAttendance(
                factory_id=f.id,
                attendance_date=today,
                category="SEWING_LINE",
                line_no="LINE-01",
                role_group="OP",
                total_enrolled=50,
                present_count=42,
                absent_count=6,
                leave_count=1,
                shifting_count=1,
                new_joiners=2,
                active_sewing_machines=40,
            ),
            # Staff section with strength mismatch (20 != 18+1+0+0)
            DailyAttendance(
                factory_id=f.id,
                attendance_date=today,
                category="STAFF",
                section="HR & ADMIN",
                total_enrolled=20,
                present_count=18,
                absent_count=1,
                leave_count=0,
                shifting_count=0,
            ),
        ]
    )
    db_session.commit()

    res = run_module(db_session, "attendance", ModuleQueryParams(factory_id=f.id, as_of_date=today))
    assert res.status == "FULL"
    assert res.kpis["total_strength"] == 70
    assert res.kpis["total_present"] == 60
    assert res.kpis["absenteeism_pct"] == 10.0
    assert res.kpis["man_to_machine_ratio"] == 1.5
    assert res.kpis["new_joiners"] == 2
    assert res.kpis["strength_mismatches"] == 1
    assert any(a["code"] == "HIGH_ABSENTEEISM" and a["entity"] == "LINE-01" for a in res.alerts)
    assert any(a["code"] == "STRENGTH_RECONCILIATION_MISMATCH" for a in res.alerts)


# =====================================================================
# 5. Module 4: production (Stage Math, IE/Quality, Fallback Drop Alert)
# =====================================================================
def test_production_full_and_fallback(db_session):
    f1 = _create_factory(db_session, "PROD-FULL")
    today = date(2026, 12, 11)

    db_session.add(
        DailyProduction(
            factory_id=f1.id,
            production_date=today,
            line_no="LINE-01",
            buyer="H&M",
            style_id="ST-1",
            po_number="PO-1",
            order_qty=1000,
            cutting_qty=1030,       # cut_pct = +3.0%
            sewing_input_qty=1000,  # sewing_input_bl = -30
            sewing_output_qty=900,  # sewing_output_bl = -100
            poly_qty=950,           # sr_ex_ship_pct = -5.0%
            smv=10.0,               # produced_mins = 9000
            manpower=30,            # attended_mins = 30 * 480 = 14400 -> eff = 62.5%
            working_hours=8.0,
            target_qty=1000,        # target_ach = 90.0%
            pieces_inspected=200,
            total_defects=10,       # DHU = 5.0%
        )
    )
    db_session.commit()

    res = run_module(db_session, "production", ModuleQueryParams(factory_id=f1.id, as_of_date=today))
    assert res.status == "FULL"
    assert res.kpis["cut_pct"] == 3.0
    assert res.kpis["sewing_input_bl"] == -30
    assert res.kpis["sewing_output_bl"] == -100
    assert res.kpis["sr_ex_ship_pct"] == -5.0
    assert res.kpis["line_efficiency_pct"] == 62.5
    assert res.kpis["target_achievement_pct"] == 90.0
    assert res.kpis["dhu"] == 5.0

    # Fallback mode without SMV/target/defects + >25% drop vs 30-day rolling avg
    f2 = _create_factory(db_session, "PROD-FB")
    db_session.add_all(
        [
            # Historical: 1000 pcs / 20 ops = 50 pcs/op
            DailyProduction(
                factory_id=f2.id,
                production_date=today - timedelta(days=5),
                line_no="LINE-02",
                manpower=20,
                sewing_output_qty=1000,
            ),
            # Today: 600 pcs / 20 ops = 30 pcs/op -> 40% drop (>25% threshold)
            DailyProduction(
                factory_id=f2.id,
                production_date=today,
                line_no="LINE-02",
                manpower=20,
                sewing_output_qty=600,
            ),
        ]
    )
    db_session.commit()

    fb = run_module(
        db_session,
        "production",
        ModuleQueryParams(factory_id=f2.id, date_from=today, date_to=today, as_of_date=today),
    )
    assert fb.status == "PARTIAL"
    assert set(["smv", "daily_target", "defects"]).issubset(set(fb.missing_fields))
    assert fb.kpis["output_per_present_operator"] == 30.0
    assert fb.kpis["rolling_30d_output_per_operator"] == 50.0
    assert any(a["code"] == "OUTPUT_PER_OPERATOR_DROP" for a in fb.alerts)


# =====================================================================
# 6. Module 5: monthly_summary (CRITICAL: Weighted Monthly Efficiency!)
# =====================================================================
def test_monthly_summary_weighted_efficiency_not_simple_average(db_session):
    f = _create_factory(db_session, "MSUM-01")
    # Day 1: small line: 10 ops * 480m = 4,800 attended; output 480 * SMV 10 = 4,800 produced (100% eff)
    # Day 2: large line: 90 ops * 480m = 43,200 attended; output 2,160 * SMV 10 = 21,600 produced (50% eff)
    # Simple average would be WRONG: (100% + 50%) / 2 = 75.0%
    # Weighted efficiency MUST be: (4,800 + 21,600) / (4,800 + 43,200) * 100 = 26,400 / 48,000 * 100 = 55.0%
    db_session.add_all(
        [
            DailyProduction(
                factory_id=f.id,
                production_date=date(2026, 11, 10),
                line_no="LINE-01",
                manpower=50,
                working_hours=8.0,
                smv=10.0,
                sewing_output_qty=1200,  # 50% eff in Nov
            ),
            DailyProduction(
                factory_id=f.id,
                production_date=date(2026, 12, 1),
                line_no="LINE-01",
                manpower=10,
                working_hours=8.0,
                smv=10.0,
                sewing_output_qty=480,   # 100% eff
            ),
            DailyProduction(
                factory_id=f.id,
                production_date=date(2026, 12, 2),
                line_no="LINE-02",
                manpower=90,
                working_hours=8.0,
                smv=10.0,
                sewing_output_qty=2160,  # 50% eff
            ),
            DailyNPTLog(
                factory_id=f.id,
                log_date=date(2026, 12, 2),
                line_no="LINE-02",
                reason_category="Power Cut",
                operators_affected=10,
                npt_minutes=20.0,  # 200 mins * 4.5 = 900 BDT
            ),
        ]
    )
    db_session.commit()

    res = run_module(db_session, "monthly_summary", ModuleQueryParams(factory_id=f.id))
    dec_row = next(r for r in res.series["monthly_rollup"] if r["year_month"] == "2026-12")
    assert dec_row["weighted_efficiency_pct"] == 55.0
    assert dec_row["weighted_efficiency_pct"] != 75.0
    assert dec_row["npt_financial_cost_bdt"] == 900.0
    # MoM efficiency delta: (55 - 50) / 50 * 100 = +10.0%
    assert dec_row["mom_deltas_pct"]["weighted_efficiency_pct"] == 10.0


# =====================================================================
# 7. Module 6: after_shipment (Cut-to-Ship Alert + RMKS Fallback)
# =====================================================================
def test_after_shipment_and_rmks_fallback(db_session):
    f = _create_factory(db_session, "ASHIP-01")
    db_session.add(
        AfterShipmentReconciliation(
            factory_id=f.id,
            recon_date=date(2026, 12, 10),
            buyer="ZARA",
            style_id="ST-50",
            po_number="PO-50",
            order_qty=1000,
            cut_qty=1000,
            shipped_qty=0,  # absent -> auto-fallback to extracted_shipped_qty
            extracted_shipped_qty=950,
            extracted_reject_qty=20,
            leftover_qty=10,  # unaccounted = 1000 - (950 + 20 + 10) = 20
            invoiced_fob_usd=9500.0,
            air_freight_or_penalty_usd=500.0,
        )
    )
    db_session.commit()

    res = run_module(db_session, "after_shipment", ModuleQueryParams(factory_id=f.id))
    assert res.kpis["shipped_qty"] == 950
    assert res.kpis["cut_to_ship_pct"] == 95.0  # < 97% -> triggers alert
    assert res.kpis["unaccounted_garments"] == 20
    assert res.kpis["net_realization_usd"] == 9000.0
    assert any(a["code"] == "LOW_CUT_TO_SHIP" for a in res.alerts)
    assert any(a["code"] == "UNACCOUNTED_GARMENTS" for a in res.alerts)


# =====================================================================
# 8. Module 7: monthly_shipment & Module 8: order_value
# =====================================================================
def test_monthly_shipment_and_order_value(db_session):
    f = _create_factory(db_session, "COMM-01")
    db_session.add_all(
        [
            CommercialShipment(
                factory_id=f.id,
                shipment_date=date(2026, 12, 5),
                planned_ex_factory_date=date(2026, 12, 6),  # on time
                buyer="H&M",
                style_id="ST-1",
                po_number="PO-1",
                shipped_qty=800,
                unit_fob_usd=10.0,
                unit_cm_usd=2.5,
                ship_mode="SEA",
            ),
            CommercialShipment(
                factory_id=f.id,
                shipment_date=date(2026, 12, 10),
                planned_ex_factory_date=date(2026, 12, 8),  # late
                buyer="H&M",
                style_id="ST-2",
                po_number="PO-2",
                shipped_qty=200,
                unit_fob_usd=12.0,
                unit_cm_usd=3.0,
                ship_mode="AIR",
            ),
            CommercialOrder(
                factory_id=f.id,
                order_date=date(2026, 11, 1),
                ex_factory_date=date(2026, 12, 20),
                buyer="H&M",
                style_id="ST-1",
                po_number="PO-CONF",
                order_qty=2000,
                fob_price_usd=10.0,
                smv=15.0,
                expected_efficiency_pct=50.0,
                order_status="Confirmed",
            ),
            CommercialOrder(
                factory_id=f.id,
                order_date=date(2026, 11, 1),
                ex_factory_date=date(2026, 12, 25),
                buyer="ZARA",
                style_id="ST-PROJ",
                po_number="PO-PROJ",
                order_qty=5000,
                fob_price_usd=20.0,
                order_status="Projected",  # MUST BE EXCLUDED
            ),
            CommercialOrder(
                factory_id=f.id,
                order_date=date(2026, 11, 1),
                ex_factory_date=date(2026, 12, 25),
                buyer="ZARA",
                style_id="ST-CANC",
                po_number="PO-CANC",
                order_qty=3000,
                fob_price_usd=20.0,
                order_status="Cancelled",  # MUST BE EXCLUDED
            ),
            DailyAttendance(
                factory_id=f.id,
                attendance_date=date(2026, 12, 10),
                total_enrolled=10,
                present_count=10,
            ),
        ]
    )
    db_session.commit()

    ms = run_module(db_session, "monthly_shipment", ModuleQueryParams(factory_id=f.id))
    assert ms.status == "FULL"
    assert ms.kpis["total_monthly_fob"] == 10400.0
    assert ms.kpis["total_monthly_cm"] == 2600.0
    assert ms.kpis["otd_pct"] == 50.0
    assert ms.kpis["air_shipment_ratio_pct"] == 20.0

    ov = run_module(db_session, "order_value", ModuleQueryParams(factory_id=f.id))
    assert ov.status == "FULL"
    assert ov.kpis["confirmed_order_qty"] == 2000
    assert ov.kpis["excluded_projected_or_cancelled_qty"] == 8000
    assert ov.kpis["confirmed_order_book_value"] == 20000.0
    # Capacity: 10 ops * 208h * 60m = 124,800 mins * 0.50 eff = 62,400 eff mins; booked = 30,000 mins -> 48.08%
    assert ov.kpis["capacity_booking_pct"] == 48.08


# =====================================================================
# 9. Modules 9-11: inventory, gate_pass, overtime
# =====================================================================
def test_inventory_gate_pass_and_overtime(db_session):
    f = _create_factory(db_session, "OPS-01")
    today = date(2026, 12, 11)

    db_session.add_all(
        [
            # Inventory: BOM + ledger + shortage + dead stock (>90 days)
            InventoryLedger(
                factory_id=f.id,
                txn_date=today - timedelta(days=120),
                last_movement_date=today - timedelta(days=120),
                item_code="FAB-001",
                item_name="Denim 12oz",
                booking_qty=1000.0,
                opening_stock=200.0,
                received_qty=900.0,
                issued_qty=500.0,
                floor_returns=50.0,  # closing = 200 + 900 - 500 + 50 = 650; val = 650 * 4 = 2600
                allocated_stock=400.0,
                production_requirement=500.0,  # SHORTAGE
                unit_cost_usd=4.0,
            ),
            # Gate Pass 1: Returnable & OVERDUE
            GatePass(
                factory_id=f.id,
                pass_no="GP-RET-1",
                pass_date=today - timedelta(days=15),
                expected_return_date=today - timedelta(days=5),
                direction="OUT",
                description="Wash send",
                in_out_qty=500,
                return_qty=300,  # pending = 200
                is_returnable=True,
                return_status="Partially Returned",
            ),
            # Gate Pass 2: Non-Returnable Finished Goods mismatched against commercial_shipments
            GatePass(
                factory_id=f.id,
                pass_no="GP-FG-1",
                pass_date=today,
                direction="OUT",
                description="Finished Goods Export Carton",
                goods_category="FINISHED_GOODS",
                po_number="PO-MATCH",
                in_out_qty=1000,
                is_returnable=False,
            ),
            CommercialShipment(
                factory_id=f.id,
                shipment_date=today,
                buyer="H&M",
                style_id="ST-1",
                po_number="PO-MATCH",
                shipped_qty=950,  # mismatch vs 1000!
            ),
            # Overtime: employee-level rate + below break-even ROI
            DailyOvertime(
                factory_id=f.id,
                ot_date=today,
                line_no="LINE-05",
                employee_count=10,
                approved_ot_hours=100.0,
                basic_monthly_salary_bdt=10400.0,  # hourly_ot_rate = (10400 / 208) * 2.0 = 100 BDT/hr -> cost = 10,000 BDT
                ot_extra_output_qty=50,
                unit_cm_bdt=120.0,  # extra CM = 6,000 BDT < 10,000 BDT -> OT_BELOW_BREAKEVEN
            ),
        ]
    )
    db_session.commit()

    inv = run_module(db_session, "inventory", ModuleQueryParams(factory_id=f.id, as_of_date=today))
    assert inv.status == "FULL"
    assert inv.kpis["total_closing_stock"] == 650.0
    assert inv.kpis["stock_valuation_usd"] == 2600.0
    assert inv.kpis["total_bom_balance"] == -100.0
    assert inv.kpis["total_inhand_qty"] == 400.0
    assert any(a["code"] == "SHORTAGE" for a in inv.alerts)
    assert any(a["code"] == "DEAD_STOCK" for a in inv.alerts)

    gp = run_module(db_session, "gate_pass", ModuleQueryParams(factory_id=f.id, as_of_date=today))
    assert gp.status == "FULL"
    assert gp.kpis["pending_return_balance"] == 200.0
    assert gp.kpis["overdue_returnables_count"] == 1
    assert gp.kpis["shipment_mismatch_count"] == 1
    assert any(a["code"] == "OVERDUE" for a in gp.alerts)
    assert any(a["code"] == "SHIPMENT_PACKING_MISMATCH" for a in gp.alerts)

    ot = run_module(db_session, "overtime", ModuleQueryParams(factory_id=f.id, as_of_date=today))
    assert ot.status == "FULL"
    assert ot.kpis["total_ot_amount_bdt"] == 10000.0
    assert ot.kpis["total_ot_cm_value_bdt"] == 6000.0
    assert ot.kpis["net_ot_roi_bdt"] == -4000.0
    assert any(a["code"] == "OT_BELOW_BREAKEVEN" for a in ot.alerts)


# =====================================================================
# 10. REST API Endpoints: /dashboard/overview & /modules/{module_slug}
# =====================================================================
def test_rest_endpoints_and_tenant_scoping(db_session):
    with TestClient(app) as client:
        fa = client.post(
            "/api/v1/auth/onboard",
            json={
                "factory_name": "API Factory A",
                "factory_code": "APIFA",
                "owner_name": "Owner A",
                "owner_email": "a@apifa.com",
                "owner_password": "Password123!",
            },
        ).json()
        fb = client.post(
            "/api/v1/auth/onboard",
            json={
                "factory_name": "API Factory B",
                "factory_code": "APIFB",
                "owner_name": "Owner B",
                "owner_email": "b@apifb.com",
                "owner_password": "Password123!",
            },
        ).json()

        ha = {"Authorization": f"Bearer {fa['access_token']}"}
        fid_a = fa["factory"]["id"]
        fid_b = fb["factory"]["id"]

        # Overview returns all 11 modules
        ov = client.get(f"/api/v1/dashboard/overview?factory_id={fid_a}", headers=ha)
        assert ov.status_code == 200
        body = ov.json()
        assert body["status"] == "MISSING_SOURCE"
        assert set(body["modules"].keys()) == set(ALL_MODULE_SLUGS)

        # Every individual module slug responds with standard envelope
        for slug in ALL_MODULE_SLUGS:
            r = client.get(
                f"/api/v1/modules/{slug}?factory_id={fid_a}&date_from=2026-01-01&date_to=2026-12-31&buyer=H%26M",
                headers=ha,
            )
            assert r.status_code == 200, r.text
            d = r.json()
            for key in ("status", "missing_fields", "kpis", "alerts", "series", "records"):
                assert key in d

        # Cross-tenant factory_id query MUST be rejected with 403
        cross = client.get(f"/api/v1/dashboard/overview?factory_id={fid_b}", headers=ha)
        assert cross.status_code == 403

        # Unknown module slug returns 404
        unknown = client.get("/api/v1/modules/nonexistent_module", headers=ha)
        assert unknown.status_code == 404
