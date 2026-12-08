from fastapi.testclient import TestClient

from backend.main import app


def test_all_scenarios_switch_fault_mitigation_and_step():
    expected_faults = {
        "manufacturing_cnc": ("thermal_cascade", "acoustic_db"),
        "cloud_k8s": ("traffic_spike", "error_log_rate"),
        "energy_grid": ("peak_harmonic", "bus_hum_db"),
    }

    with TestClient(app) as client:
        for sid, (fault_id, expected_symptom) in expected_faults.items():
            # Switch scenario
            r_sw = client.post("/api/twin/scenario", json={"scenario_id": sid})
            assert r_sw.status_code == 200
            assert r_sw.json()["scenario_id"] == sid

            # Explicit scenario step stays locked to sid
            r_step = client.post("/api/twin/step", json={"scenario_id": sid})
            assert r_step.status_code == 200
            assert r_step.json()["scenario_id"] == sid

            # Inject domain fault
            r_fault = client.post(
                "/api/twin/fault",
                json={"fault_type": fault_id, "magnitude": 1.25, "scenario_id": sid},
            )
            assert r_fault.status_code == 200
            st = r_fault.json()
            assert st["scenario_id"] == sid
            assert st["failure_prob"] > 0.45

            rec = st["recommendation"]
            assert rec["status"] in ("optimal_found", "partial_mitigation")
            assert len(rec["actions"]) >= 1
            assert rec["relative_risk_reduction_pct"] > 45.0
            assert rec["spurious_contrast"] is not None
            assert rec["spurious_contrast"]["variable"] == expected_symptom
            assert abs(rec["spurious_contrast"]["predicted_failure_reduction_pct"]) < 5.0
            assert len(rec["confidence"]["refutation_suite"]) == 3

            # Pareto & What-If on recommended lever
            iv_map = {a["variable"]: a["recommended_value"] for a in rec["actions"]}
            r_wi = client.post(
                "/api/twin/what-if",
                json={"interventions": iv_map, "scenario_id": sid},
            )
            assert r_wi.status_code == 200
            assert r_wi.json()["predicted_failure_prob"] < r_wi.json()["baseline_failure_prob"]

            r_par = client.get(f"/api/twin/pareto?scenario_id={sid}")
            assert r_par.status_code == 200
            assert len(r_par.json()["curves"]) >= 1

            # Reset scenario clean
            r_rst = client.post("/api/twin/reset", json={"scenario_id": sid})
            assert r_rst.status_code == 200
            assert r_rst.json()["scenario_id"] == sid

        # Leave default scenario active for subsequent tests
        r_def = client.post("/api/twin/scenario", json={"scenario_id": "manufacturing_cnc"})
        assert r_def.status_code == 200
