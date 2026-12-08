from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import Dict, Optional, Set

from fastapi import Body, FastAPI, File, Form, HTTPException, Query, UploadFile, WebSocket, WebSocketDisconnect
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
    ScenarioOptionalRequest,
    ScenarioSummary,
    ScenarioSwitchRequest,
    TwinStatePayload,
    WhatIfRequest,
    WhatIfResponse,
)
from backend.twin.ingestion import ingest_heterogeneous_csv
from backend.twin.scenarios import SCENARIOS, generate_initial_history, list_scenarios
from backend.twin.stream import CausalTwinEngine


engines: Dict[str, CausalTwinEngine] = {
    "manufacturing_cnc": CausalTwinEngine("manufacturing_cnc")
}
active_scenario_id: str = "manufacturing_cnc"
ws_clients: Set[WebSocket] = set()
_bg_task: Optional[asyncio.Task] = None


def get_engine(scenario_id: Optional[str] = None) -> CausalTwinEngine:
    global active_scenario_id
    sid = scenario_id or active_scenario_id
    if sid in engines:
        return engines[sid]
    if sid in SCENARIOS:
        engines[sid] = CausalTwinEngine(sid)
        return engines[sid]
    return engines[active_scenario_id]


async def broadcast_payload(payload: TwinStatePayload) -> None:
    if not ws_clients:
        return
    data = payload.model_dump_json()
    dead = []
    for ws in list(ws_clients):
        try:
            await asyncio.wait_for(ws.send_text(data), timeout=1.0)
        except Exception:
            dead.append(ws)
    for ws in dead:
        ws_clients.discard(ws)


async def _shared_stream_loop() -> None:
    while True:
        try:
            await asyncio.sleep(settings.tick_interval_seconds)
            eng = get_engine()
            if eng.streaming and not eng.is_custom_dataset:
                payload = await eng.step_once()
                await broadcast_payload(payload)
        except asyncio.CancelledError:
            break
        except Exception:
            await asyncio.sleep(1.0)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    global _bg_task
    _bg_task = asyncio.create_task(_shared_stream_loop())
    try:
        yield
    finally:
        if _bg_task is not None and not _bg_task.done():
            _bg_task.cancel()
            try:
                await _bg_task
            except asyncio.CancelledError:
                pass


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
async def health(scenario_id: Optional[str] = Query(default=None)) -> dict:
    eng = get_engine(scenario_id)
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": settings.app_version,
        "scenario": eng.scenario_id,
        "tick": eng.tick,
    }


@app.get("/api/scenarios", response_model=list[ScenarioSummary])
async def get_scenarios() -> list[ScenarioSummary]:
    return list_scenarios()


@app.get("/api/twin/state", response_model=TwinStatePayload)
async def get_twin_state(scenario_id: Optional[str] = Query(default=None)) -> TwinStatePayload:
    eng = get_engine(scenario_id)
    return await eng.get_payload()


@app.post("/api/twin/step", response_model=TwinStatePayload)
async def step_twin_once(
    req: Optional[ScenarioOptionalRequest] = Body(default=None),
) -> TwinStatePayload:
    eng = get_engine(req.scenario_id if req else None)
    if not eng.streaming or eng.is_custom_dataset:
        return await eng.get_payload()
    payload = await eng.step_once()
    await broadcast_payload(payload)
    return payload


@app.post("/api/twin/scenario", response_model=TwinStatePayload)
async def switch_scenario(req: ScenarioSwitchRequest) -> TwinStatePayload:
    global active_scenario_id
    if req.scenario_id not in SCENARIOS:
        raise HTTPException(status_code=404, detail=f"Unknown scenario: {req.scenario_id}")
    active_scenario_id = req.scenario_id
    eng = get_engine(req.scenario_id)
    payload = await eng.get_payload()
    await broadcast_payload(payload)
    return payload


@app.post("/api/twin/fault", response_model=TwinStatePayload)
async def inject_fault(req: FaultInjectionRequest) -> TwinStatePayload:
    eng = get_engine(req.scenario_id)
    payload = await eng.inject_fault(req.fault_type, req.magnitude)
    await broadcast_payload(payload)
    return payload


@app.post("/api/twin/reset", response_model=TwinStatePayload)
async def reset_twin(
    req: Optional[ScenarioOptionalRequest] = Body(default=None),
) -> TwinStatePayload:
    eng = get_engine(req.scenario_id if req else None)
    payload = await eng.clear_fault_and_interventions()
    await broadcast_payload(payload)
    return payload


@app.post("/api/twin/intervene", response_model=TwinStatePayload)
async def apply_intervention(req: ApplyInterventionRequest) -> TwinStatePayload:
    if not req.interventions:
        raise HTTPException(status_code=400, detail="Provide at least one controllable variable intervention.")
    eng = get_engine(req.scenario_id)
    payload = await eng.apply_interventions(req.interventions)
    await broadcast_payload(payload)
    return payload


@app.post("/api/twin/what-if", response_model=WhatIfResponse)
async def what_if_simulate(req: WhatIfRequest) -> WhatIfResponse:
    if not req.interventions:
        raise HTTPException(status_code=400, detail="Interventions map cannot be empty.")
    eng = get_engine(req.scenario_id)
    return await eng.simulate_what_if(
        interventions=req.interventions,
        use_current_state=req.use_current_state,
        reference_state=req.reference_state,
    )


@app.get("/api/twin/pareto", response_model=ParetoFrontierResponse)
async def get_pareto_frontier(
    scenario_id: Optional[str] = Query(default=None),
) -> ParetoFrontierResponse:
    eng = get_engine(scenario_id)
    return await eng.get_pareto_frontier()


@app.post("/api/twin/counterfactual-timeline", response_model=CounterfactualTimelineResponse)
async def counterfactual_timeline(
    req: CounterfactualTimelineRequest,
) -> CounterfactualTimelineResponse:
    if not req.interventions:
        raise HTTPException(status_code=400, detail="Interventions map cannot be empty.")
    eng = get_engine(req.scenario_id)
    return await eng.get_counterfactual_timeline(
        interventions=req.interventions,
        lookback_ticks=req.lookback_ticks,
    )


@app.get("/api/twin/rca-report")
async def download_rca_report(
    scenario_id: Optional[str] = Query(default=None),
) -> PlainTextResponse:
    eng = get_engine(scenario_id)
    report_md = await eng.get_rca_report()
    return PlainTextResponse(
        content=report_md,
        media_type="text/markdown",
        headers={
            "Content-Disposition": f"attachment; filename=causaltwin_rca_{eng.scenario_id}_t{eng.tick}.md"
        },
    )


@app.post("/api/twin/rediscover", response_model=TwinStatePayload)
async def force_rediscover(
    req: Optional[ScenarioOptionalRequest] = Body(default=None),
) -> TwinStatePayload:
    eng = get_engine(req.scenario_id if req else None)
    async with eng.lock:
        eng._rebuild_causal_model(force_rediscover=True)
        payload = eng.get_payload_unlocked()
    await broadcast_payload(payload)
    return payload


@app.post("/api/twin/stream/{action}", response_model=TwinStatePayload)
async def control_stream(
    action: str,
    req: Optional[ScenarioOptionalRequest] = Body(default=None),
) -> TwinStatePayload:
    if action not in ("pause", "resume"):
        raise HTTPException(status_code=400, detail="Action must be 'pause' or 'resume'.")
    eng = get_engine(req.scenario_id if req else None)
    payload = await eng.set_streaming(enabled=(action == "resume"))
    await broadcast_payload(payload)
    return payload


@app.post("/api/twin/upload-csv", response_model=CsvUploadResponse)
async def upload_csv(
    file: UploadFile = File(...),
    target_column: Optional[str] = Form(default=None),
    controllable_columns: Optional[str] = Form(default=None),
) -> CsvUploadResponse:
    global active_scenario_id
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

    custom_eng = CausalTwinEngine("manufacturing_cnc")
    custom_eng.load_custom_dataset(
        dataset_name=file.filename or "Uploaded Dataset",
        df=df,
        specs=specs,
        target_node=target,
    )
    payload = custom_eng.get_payload_unlocked()
    engines[payload.scenario_id] = custom_eng
    active_scenario_id = payload.scenario_id

    await broadcast_payload(payload)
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
    ws_clients.add(websocket)
    try:
        eng = get_engine()
        initial = await eng.get_payload()
        await websocket.send_text(initial.model_dump_json())
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_clients.discard(websocket)
    except Exception:
        ws_clients.discard(websocket)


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
            return FileResponse(
                str(index_file),
                headers={"Cache-Control": "no-cache, no-store, must-revalidate"},
            )
        raise HTTPException(status_code=404, detail="Frontend not built")
