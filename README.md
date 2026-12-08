# CausalTwin

**Live demo:** [https://causaltwin-nine.vercel.app](https://causaltwin-nine.vercel.app)

CausalTwin is a digital twin built to answer a practical question during system incidents: *what actually caused this failure, and what is the smallest change that will fix it?*

Most monitoring dashboards flag correlations: metrics that spike alongside an outage because they are downstream symptoms, not root causes. Acting on a symptom wastes effort while the underlying issue keeps compounding. CausalTwin learns a directed causal graph directly from streaming telemetry, estimates interventional effects using Pearl's `do()` operator, lets you preview counterfactual outcomes before acting, and recommends the smallest effective fix.

## What you can try on the live site

- **Switch between three system twins**:
  - *Precision CNC & Thermal Assembly* (spindle thermal drift, vibration, tool wear, coolant flow)
  - *Cloud Microservices & DB Mesh* (RPS, pod CPU, DB connection pool exhaustion, GC pause, p99 latency)
  - *HV Substation & BESS Microgrid* (grid frequency, inverter IGBT temperature, HVAC failure, state of charge)
- **Inject faults and watch propagation**: Trigger realistic failures and see how alerts ripple through the causal graph in real time.
- **Separate symptoms from root causes**: Compare standard correlation and Random Forest importance against true interventional `do`-ATE to see which metric is just a bystander and which lever actually lowers risk.
- **Test what-if interventions first**: Adjust any controllable lever to simulate a counterfactual trajectory before clicking to apply it live, or inspect the cost-vs-risk Pareto chart.
- **Upload your own CSV**: Drop in a numeric telemetry CSV (`/api/twin/upload-csv`) and run the same causal discovery and counterfactual simulator on your own dataset.

## How it works

- `backend/causal/discovery.py`: Constraint-based Conservative PC-Stable skeleton discovery using Fisher-Z partial correlations, temporal lag ordering, Meek R1 orientation, bootstrap edge stability, and rolling edge tracking.
- `backend/causal/scm.py`: Fits degree-2 polynomial Ridge structural equations per node (with logit-space failure risk) and runs `do()` graph mutilation alongside Abduction-Action-Prediction counterfactual rollouts.
- `backend/causal/correlation.py`: Computes Pearson correlation and ML feature importance side-by-side with `do`-ATE so confounded or downstream metrics are flagged clearly.
- `backend/causal/optimizer.py`: Searches over actionable levers via bounded optimization to find the smallest intervention that brings failure risk under the 15% target, with stability and placebo refutation checks.
- `backend/twin/`: Domain simulators (`scenarios.py`), CSV ingestion (`ingestion.py`), and telemetry streaming (`stream.py`).
- `frontend/src/`: React and TypeScript interface with the interactive causal graph, live telemetry strip, counterfactual timeline, Pareto frontier chart, and CSV upload modal.

## Running locally

### Backend + built frontend

```powershell
pip install -r requirements.txt
cd frontend
npm.cmd install
npm.cmd run build
cd ..
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Then open `http://127.0.0.1:8000`.

### Development mode (hot reload)

Run the backend server and Vite dev server in separate terminals:

```powershell
python -m uvicorn backend.main:app --reload --port 8000
```

```powershell
cd frontend
npm.cmd run dev
```

### Tests

```powershell
python -m pytest -v
```

Built by **Parvinder Kaur** for SNH'26 (Track 01: AI, Project ID `SNH-AI-01`).
