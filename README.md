# CausalTwin — Real-Time Causal Digital Twin AI

**CausalTwin** is a real-time Causal Digital Twin AI system that continuously constructs and updates a Structural Causal Model (SCM) of a dynamic system from streaming telemetry and discrete events, separates **observational correlation** from **intervention-based causality**, simulates **what-if `do(X = x)` counterfactuals**, and recommends the **smallest actionable intervention** capable of preventing or mitigating failure.

---

## Core Capabilities

1. **Dynamic Causal Graph Discovery (`backend/causal/discovery.py`)**
   - Constraint-based **Conservative PC-Stable** skeleton discovery + Fisher-Z partial correlation independence testing + **logit-space target transform** for bounded failure probabilities.
   - **Temporal lag asymmetry** + **Meek R1 d-separation orientation** + strict DAG enforcement.
   - **Bootstrap edge stability** and rolling-window incremental re-discovery (`new`, `strengthened`, `weakened`, `stable` edge tracking).

2. **Structural Causal Model & What-If Counterfactual Simulator (`backend/causal/scm.py`)**
   - Learns degree-2 polynomial Ridge structural equations $X_i = f_i(\text{Pa}(X_i), \epsilon_i)$ per node (and logit-space failure risk model).
   - Implements Pearl's **`do()` graph mutilation** and **Abduction → Action → Prediction** counterfactual inference with 90% Monte Carlo confidence intervals.

3. **Correlation vs. Intervention Causality (`backend/causal/correlation.py`)**
   - Contrasts conventional ML feature importance (Random Forest) and Pearson $r$ against true interventional **`do`-ATE (1σ)** to expose **correlated downstream symptoms** and **confounded traps** vs. **true root levers**.

4. **Minimum-Intervention Recommendation & Confidence Layer (`backend/causal/optimizer.py`)**
   - Uses bounded scalar and L-BFGS-B optimization to find the **minimal-magnitude intervention** over actionable levers that drops failure risk below target threshold (15%), explicitly contrasting against changing a correlated non-causal symptom.
   - Computes identifiability notes, bootstrap stability, structural $R^2$ along active paths, and **placebo refutation checks**.

5. **Real-Time Streaming & Multi-Domain Digital Twins (`backend/twin/`)**
   - Live 1Hz WebSocket telemetry hub (`/ws/telemetry`) with 3 interactive twins:
     - **Smart Manufacturing**: Precision CNC & Thermal Assembly Twin
     - **Cloud Infrastructure**: Cloud Microservices & DB Mesh Twin
     - **Energy Systems**: HV Substation & BESS Microgrid Twin
   - Supports **fault injection**, **live intervention actuation**, and **heterogeneous CSV dataset ingestion** (`/api/twin/upload-csv`).

---

## Quick Start

### 1. Run Backend & Built UI (Single Server)

```powershell
# Install Python dependencies (if not already installed)
pip install -r requirements.txt

# Build production frontend (already built in frontend/dist)
cd frontend
npm.cmd install
npm.cmd run build
cd ..

# Start CausalTwin server
python -m uvicorn backend.main:app --host 127.0.0.1 --port 8000
```

Open **http://127.0.0.1:8000** in your browser.

### 2. Development Mode (Hot Reload)

Terminal 1 (Backend):
```powershell
python -m uvicorn backend.main:app --reload --port 8000
```

Terminal 2 (Frontend Vite dev server with `/api` and `/ws` proxy):
```powershell
cd frontend
npm.cmd run dev
```

### 3. Run Automated Verification Tests

```powershell
python -m pytest -v
```
