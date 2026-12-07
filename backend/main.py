from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Optional

from fastapi import FastAPI, File, Form, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from backend.config import settings
from backend.models.schemas import (
    ApplyInterventionRequest,
    CounterfactualTimelineRequest,
    CounterfactualTimelineResponse,
    CsvUploadResponse,
    FaultInjectionRequest,
    ParetoFrontierResponse,
    ScenarioSummary,
    ScenarioSwitchRequest,
    TwinStatePayload,
    WhatIfRequest,
    WhatIfResponse,
)
from backend.twin.ingestion import ingest_heterogeneous_csv
from backend.twin.scenarios import SCENARIOS, generate_initial_history, list_scenarios
from backend.twin.stream import CausalTwinEngine


engine = CausalTwinEngine("manufacturing_cnc")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    engine.start_background_loop()
    try:
        yield
    finally:
        await engine.stop_background_loop()


app = FastAPI(
    title=settings.app_name,
    version=settings.app_version,
    description="Real-Time Causal Digital Twin AI System",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
async def health() -> dict:
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": settings.app_version,
        "scenario": engine.scenario_id,
        "tick": engine.tick,
    }


@app.get("/api/scenarios", response_model=list[ScenarioSummary])
async def get_scenarios() -> list[ScenarioSummary]:
    return list_scenarios()


@app.get("/api/twin/state", response_model=TwinStatePayload)
async def get_twin_state() -> TwinStatePayload:
    return await engine.get_payload()


@app.post("/api/twin/step", response_model=TwinStatePayload)
async def step_twin_once() -> TwinStatePayload:
    if not engine.streaming or engine.is_custom_dataset:
        return await engine.get_payload()
    payload = await engine.step_once()
    await engine.broadcast(payload)
    return payload


@app.post("/api/twin/scenario", response_model=TwinStatePayload)
async def switch_scenario(req: ScenarioSwitchRequest) -> TwinStatePayload:
    if req.scenario_id not in SCENARIOS:
        raise HTTPException(status_code=404, detail=f"Unknown scenario: {req.scenario_id}")
    payload = await engine.switch_scenario(req.scenario_id)
    await engine.broadcast(payload)
    return payload


@app.post("/api/twin/fault", response_model=TwinStatePayload)
async def inject_fault(req: FaultInjectionRequest) -> TwinStatePayload:
    payload = await engine.inject_fault(req.fault_type, req.magnitude)
    await engine.broadcast(payload)
    return payload


@app.post("/api/twin/reset", response_model=TwinStatePayload)
async def reset_twin() -> TwinStatePayload:
    payload = await engine.clear_fault_and_interventions()
    await engine.broadcast(payload)
    return payload


@app.post("/api/twin/intervene", response_model=TwinStatePayload)
async def apply_intervention(req: ApplyInterventionRequest) -> TwinStatePayload:
    if not req.interventions:
        raise HTTPException(status_code=400, detail="Provide at least one controllable variable intervention.")
    payload = await engine.apply_interventions(req.interventions)
    await engine.broadcast(payload)
    return payload


@app.post("/api/twin/what-if", response_model=WhatIfResponse)
async def what_if_simulate(req: WhatIfRequest) -> WhatIfResponse:
    if not req.interventions:
        raise HTTPException(status_code=400, detail="Interventions map cannot be empty.")
    return await engine.simulate_what_if(
        interventions=req.interventions,
        use_current_state=req.use_current_state,
        reference_state=req.reference_state,
    )


@app.get("/api/twin/pareto", response_model=ParetoFrontierResponse)
async def get_pareto_frontier() -> ParetoFrontierResponse:
    return await engine.get_pareto_frontier()


@app.post("/api/twin/counterfactual-timeline", response_model=CounterfactualTimelineResponse)
async def counterfactual_timeline(
    req: CounterfactualTimelineRequest,
) -> CounterfactualTimelineResponse:
    if not req.interventions:
        raise HTTPException(status_code=400, detail="Interventions map cannot be empty.")
    return await engine.get_counterfactual_timeline(
        interventions=req.interventions,
        lookback_ticks=req.lookback_ticks,
    )


@app.get("/api/twin/rca-report")
async def download_rca_report() -> PlainTextResponse:
    report_md = await engine.get_rca_report()
    return PlainTextResponse(
        content=report_md,
        media_type="text/markdown",
        headers={
            "Content-Disposition": f"attachment; filename=causaltwin_rca_{engine.scenario_id}_t{engine.tick}.md"
        },
    )


@app.post("/api/twin/rediscover", response_model=TwinStatePayload)
async def force_rediscover() -> TwinStatePayload:
    async with engine.lock:
        engine._rebuild_causal_model(force_rediscover=True)
        payload = engine.get_payload_unlocked()
    await engine.broadcast(payload)
    return payload


@app.post("/api/twin/stream/{action}", response_model=TwinStatePayload)
async def control_stream(action: str) -> TwinStatePayload:
    if action not in ("pause", "resume"):
        raise HTTPException(status_code=400, detail="Action must be 'pause' or 'resume'.")
    payload = await engine.set_streaming(enabled=(action == "resume"))
    await engine.broadcast(payload)
    return payload


@app.post("/api/twin/upload-csv", response_model=CsvUploadResponse)
async def upload_csv(
    file: UploadFile = File(...),
    target_column: Optional[str] = Form(default=None),
    controllable_columns: Optional[str] = Form(default=None),
) -> CsvUploadResponse:
    raw = await file.read()
    ctrl_list = (
        [c.strip() for c in controllable_columns.split(",") if c.strip()]
        if controllable_columns
        else None
    )
    try:
        df, specs, target = ingest_heterogeneous_csv(
            raw_bytes=raw,
            target_column=target_column or None,
            controllable_columns=ctrl_list,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"CSV ingestion failed: {exc}") from exc

    async with engine.lock:
        engine.load_custom_dataset(
            dataset_name=file.filename or "Uploaded Dataset",
            df=df,
            specs=specs,
            target_node=target,
        )
        payload = engine.get_payload_unlocked()

    await engine.broadcast(payload)
    return CsvUploadResponse(
        scenario_id=payload.scenario_id,
        scenario_name=payload.scenario_name,
        rows_ingested=len(df),
        variables=specs,
        causal_graph=payload.causal_graph,
        correlation_vs_causation=payload.correlation_vs_causation,
        recommendation=payload.recommendation,
    )


@app.get("/api/twin/sample-csv")
async def download_sample_csv(scenario_id: str = "manufacturing_cnc") -> PlainTextResponse:
    sc = SCENARIOS.get(scenario_id, SCENARIOS["manufacturing_cnc"])
    df = generate_initial_history(sc, n_rows=200, seed=99)
    return PlainTextResponse(
        content=df.to_csv(index=False),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={sc.id}_telemetry.csv"},
    )


@app.websocket("/ws/telemetry")
async def websocket_telemetry(websocket: WebSocket) -> None:
    await websocket.accept()
    engine.clients.add(websocket)
    try:
        initial = await engine.get_payload()
        await websocket.send_text(initial.model_dump_json())
        while True:
            # Keep connection open; ignore client ping/keepalive text
            await websocket.receive_text()
    except WebSocketDisconnect:
        engine.clients.discard(websocket)
    except Exception:
        engine.clients.discard(websocket)


# Serve built React SPA when frontend/dist exists
if settings.frontend_dist_dir.exists():
    assets_dir = settings.frontend_dist_dir / "assets"
    if assets_dir.exists():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    async def serve_spa(full_path: str):
        if full_path.startswith("api/") or full_path.startswith("ws/"):
            raise HTTPException(status_code=404, detail="Not found")
        index_file = settings.frontend_dist_dir / "index.html"
        if index_file.exists():
            return FileResponse(str(index_file))
        raise HTTPException(status_code=404, detail="Frontend not built")
