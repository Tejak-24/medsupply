"""Invariant and workflow tests for the MedSupply engines and API."""

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.data.generator import generate
from app.engines import montecarlo as mc
from app.engines import simulator
from app.main import app
from app.state import AppState


@pytest.fixture(scope="module")
def state():
    return AppState(seed=42)


def test_generator_is_deterministic():
    a, b = generate(42), generate(42)
    assert a.batches.equals(b.batches)
    assert a.consumption.qty.sum() == b.consumption.qty.sum()


def test_no_negative_inventory(state):
    assert (state.ds.batches.quantity >= 0).all()
    assert (state.ds.consumption.qty >= 0).all()


def test_demo_stockout_detected(state):
    r = state.run["risk"]
    fac = state.ds.facilities.set_index("code")
    med = state.ds.medicines.set_index("code")
    row = r[(r.facility_id == fac.loc["PHC-3"].id) & (r.medicine_id == med.loc["AMX500"].id)].iloc[0]
    assert row.p_stockout_7 > 0.8
    assert any(d["factor"] == "supplier_delay" for d in row.drivers)


def test_probabilities_are_monotonic(state):
    r = state.run["risk"]
    assert ((r.p_stockout_7 <= r.p_stockout_14 + 1e-9) & (r.p_stockout_14 <= r.p_stockout_30 + 1e-9)).all()


def test_transfers_respect_reserve_and_expiry(state):
    run = state.run
    assert run["transfers"], "expected at least one transfer"
    for t in run["transfers"]:
        assert t["donor_stock_after"] >= t["donor_reserve"] - 1, "donor pushed below its reserve"
        assert t["quantity"] > 0
        for b in t["batches"]:
            assert b["expiry_day"] > t["eta_hours"] / 24.0, "expired stock moved"
        assert t["recipient_p7_after"] <= t["recipient_p7_before"]


def test_cold_chain_blocks_transfer_and_triggers_emergency_order(state):
    ids = [r["id"] for r in state.run["recommendations"]]
    assert "P-INSR-PHC-2" in ids
    assert not any(
        t["id"].startswith("T-INSR") and t["to_id"] in list(state.ds.facilities[state.ds.facilities.type == "PHC"].id)
        for t in state.run["transfers"]
    )


def test_fefo_expiry_projection(state):
    exp = state.run["expiry"]
    assert (exp.projected_use + exp.projected_waste <= exp.quantity + 1).all()
    assert exp.projected_waste.sum() > 0


def test_montecarlo_common_random_numbers():
    inp = mc.SeriesInput(key=(1, 1), mu=np.full(30, 10.0), k=8, batches=[(50, 100)], seed=7)
    a, b = mc.run(inp), mc.run(inp)
    assert np.array_equal(a.first_stockout, b.first_stockout)
    more = mc.SeriesInput(
        key=(1, 1), mu=np.full(30, 10.0), k=8, batches=[(50, 100)], arrivals=[(200, 3, 0, 300)], seed=7
    )
    assert mc.run(more).p_stockout(14) <= a.p_stockout(14)


def test_api_approve_flow_updates_risk_and_audit():
    c = TestClient(app)
    c.post("/api/reset")
    recs = c.get("/api/recommendations").json()["data"]["rows"]
    t = next(r for r in recs if r["type"] == "TRANSFER")
    before = c.get("/api/overview").json()["data"]["kpis"]["at_risk_7d"]
    res = c.post(f"/api/recommendations/{t['id']}/decision", json={"decision": "approve"})
    assert res.status_code == 200
    after = c.get("/api/overview").json()["data"]["kpis"]["at_risk_7d"]
    assert after <= before
    events = [e["event"] for e in c.get("/api/audit").json()["data"]["rows"] if e["recommendation_id"] == t["id"]]
    assert "APPROVED" in events
    assert "OUTCOME" in events
    again = c.post(f"/api/recommendations/{t['id']}/decision", json={"decision": "approve"})
    assert again.status_code in (404, 409)


def test_simulator_policies_differ():
    c = TestClient(app)
    res = c.post("/api/simulate", json={"transforms": [{"type": "demand", "multiplier": 2.0}]})
    pol = res.json()["data"]["policies"]
    assert len(pol) == 4
    assert pol[0]["expected_stockout_days"] > pol[3]["expected_stockout_days"]


def test_forecast_near_noise_floor_and_probabilities_calibrated(state):
    a = state.audit_accuracy
    assert a["gap_to_floor"] < 0.15, "champion forecast should be within 15% of the irreducible noise floor"
    assert 0.72 <= a["interval_coverage"] <= 0.88, "80% intervals should cover roughly 80% of held-out days"
    cal = a["stockout_calibration"]
    assert cal["brier_skill_score"] > 0.3
    for b in cal["bins"]:
        assert abs(b["predicted"] - b["observed"]) < 0.1, f"miscalibrated bin {b}"


def test_different_seeds_give_different_districts():
    assert not generate(7).consumption.qty.equals(generate(8).consumption.qty)


def test_monte_carlo_without_any_stock_runs_out_on_the_first_demand_day():
    inp = mc.SeriesInput(key=(1, 1), mu=np.full(mc.HORIZON, 5.0), k=5.0, batches=[], seed=3)
    res = mc.run(inp)
    assert res.p_stockout(1) > 0.95
    assert res.waste.sum() == 0
    assert (res.unmet >= res.unmet_14).all()
    assert (res.stockout_days >= res.stockout_days_14).all()


@pytest.mark.parametrize("preset_id", ["closure", "stock_loss", "multi"])
def test_every_policy_is_consistent_under_disruption(state, preset_id):
    preset = next(p for p in simulator.PRESETS if p["id"] == preset_id)
    out = simulator.simulate(state.ds, state.champion, state.evaluation["per_series"], preset["transforms"])
    nothing, *_, combined = out["policies"]
    assert combined["expected_stockout_days"] <= nothing["expected_stockout_days"]
    for p in out["policies"]:
        assert p["projected_waste_units"] >= 0
        assert p["projected_waste_value"] >= 0
        assert p["cost"] >= 0
