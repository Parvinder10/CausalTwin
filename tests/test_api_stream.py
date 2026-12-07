from fastapi.testclient import TestClient

from backend.main import app


def test_rest_and_websocket_endpoints():
    with TestClient(app) as client:
        r = client.get("/api/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

        r_sc = client.get("/api/scenarios")
        assert r_sc.status_code == 200
        assert len(r_sc.json()) == 3

        # Inject fault
        r_fault = client.post("/api/twin/fault", json={"fault_type": "thermal_cascade", "magnitude": 1.2})
        assert r_fault.status_code == 200
        state = r_fault.json()
        assert state["failure_prob"] > 0.30
        assert len(state["causal_graph"]["edges"]) >= 3

        # Run What-If on coolant_flow
        r_wi = client.post("/api/twin/what-if", json={"interventions": {"coolant_flow": 27.0}})
        assert r_wi.status_code == 200
        wi = r_wi.json()
        assert wi["predicted_failure_prob"] <= wi["baseline_failure_prob"]

        # Pareto frontier & counterfactual timeline & RCA report
        r_par = client.get("/api/twin/pareto")
        assert r_par.status_code == 200
        assert len(r_par.json()["curves"]) >= 1

        r_tl = client.post(
            "/api/twin/counterfactual-timeline",
            json={"interventions": {"coolant_flow": 27.0}, "lookback_ticks": 20},
        )
        assert r_tl.status_code == 200
        assert len(r_tl.json()["points"]) == 20

        r_rca = client.get("/api/twin/rca-report")
        assert r_rca.status_code == 200
        assert "CausalTwin Root-Cause Analysis" in r_rca.text

        # Apply recommended intervention
        rec_actions = state["recommendation"]["actions"]
        if rec_actions:
            iv_map = {a["variable"]: a["recommended_value"] for a in rec_actions}
            r_iv = client.post("/api/twin/intervene", json={"interventions": iv_map})
            assert r_iv.status_code == 200
            assert len(r_iv.json()["active_interventions"]) >= 1

        # WebSocket streams live frame immediately on connect
        with client.websocket_connect("/ws/telemetry") as ws:
            msg = ws.receive_json()
            assert "causal_graph" in msg
            assert "recommendation" in msg

        # Download sample CSV and re-upload it via heterogeneous ingestion
        r_csv = client.get("/api/twin/sample-csv?scenario_id=cloud_k8s")
        assert r_csv.status_code == 200
        r_up = client.post(
            "/api/twin/upload-csv",
            files={"file": ("cloud_test.csv", r_csv.content, "text/csv")},
            data={"target_column": "failure_prob", "controllable_columns": "worker_replicas,rate_limit_pct,cache_ttl_sec"},
        )
        assert r_up.status_code == 200
        up_json = r_up.json()
        assert up_json["rows_ingested"] == 200
        assert len(up_json["causal_graph"]["edges"]) >= 3

        # Reset back to manufacturing_cnc for clean state
        r_sw = client.post("/api/twin/scenario", json={"scenario_id": "manufacturing_cnc"})
        assert r_sw.status_code == 200
