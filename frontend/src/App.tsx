import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Activity,
  AlertTriangle,
  Cpu,
  FileText,
  Flame,
  Pause,
  Play,
  RotateCcw,
  ShieldCheck,
  Sparkles,
  Upload,
  Wifi,
  WifiOff,
} from 'lucide-react'
import { api } from './api'
import { CausalGraphPanel } from './components/CausalGraphPanel'
import { CorrelationVsCausationPanel } from './components/CorrelationVsCausationPanel'
import { CsvUploadModal } from './components/CsvUploadModal'
import { RecommendationPanel } from './components/RecommendationPanel'
import { TelemetryStreamPanel } from './components/TelemetryStreamPanel'
import { WhatIfSimulatorPanel } from './components/WhatIfSimulatorPanel'
import {
  CounterfactualTimelineResponse,
  ParetoFrontierResponse,
  ScenarioSummary,
  TwinStatePayload,
  WhatIfResponse,
} from './types'

const SCENARIO_FAULTS: Record<string, Array<{ id: string; label: string }>> = {
  manufacturing_cnc: [
    { id: 'thermal_cascade', label: 'Inject Thermal Cascade' },
    { id: 'coolant_drop', label: 'Inject Coolant Drop' },
    { id: 'load_surge', label: 'Inject Load Surge' },
  ],
  cloud_k8s: [
    { id: 'traffic_spike', label: 'Inject Traffic Spike' },
    { id: 'retry_storm', label: 'Inject Retry Storm' },
  ],
  energy_grid: [
    { id: 'peak_harmonic', label: 'Inject Peak Harmonic' },
    { id: 'cooling_stall', label: 'Inject Cooling Stall' },
  ],
}

export function App() {
  const [scenarios, setScenarios] = useState<ScenarioSummary[]>([])
  const [twin, setTwin] = useState<TwinStatePayload | null>(null)
  const [wsConnected, setWsConnected] = useState(false)
  const [selectedNode, setSelectedNode] = useState<string | null>(null)
  const [whatIfResult, setWhatIfResult] = useState<WhatIfResponse | null>(null)
  const [timelineResult, setTimelineResult] = useState<CounterfactualTimelineResponse | null>(null)
  const [pareto, setPareto] = useState<ParetoFrontierResponse | null>(null)
  const [whatIfPreset, setWhatIfPreset] = useState<Record<string, number> | null>(null)
  const [busyAction, setBusyAction] = useState(false)
  const [csvModalOpen, setCsvModalOpen] = useState(false)
  const [demoStep, setDemoStep] = useState<{ step: number; label: string } | null>(null)
  const [errorBanner, setErrorBanner] = useState<string | null>(null)
  const demoCancelRef = useRef(false)
  const wsRef = useRef<WebSocket | null>(null)
  const selectedScenarioRef = useRef<string>('manufacturing_cnc')
  const epochRef = useRef<number>(0)
  const busyRef = useRef<boolean>(false)

  const refreshState = useCallback(async (explicitScenarioId?: string) => {
    try {
      const [sc, st] = await Promise.all([
        api.getScenarios(),
        api.getState(explicitScenarioId),
      ])
      setScenarios(sc)
      selectedScenarioRef.current = st.scenario_id
      setTwin(st)
      setErrorBanner(null)
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : 'Failed to connect to CausalTwin backend')
    }
  }, [])

  useEffect(() => {
    refreshState()
  }, [refreshState])

  // Real-time WebSocket stream with automatic HTTP step fallback (for serverless hosts like Vercel)
  useEffect(() => {
    let active = true
    let reconnectTimer: number | undefined
    let pollTimer: number | undefined
    let wsFailures = 0

    const startPolling = () => {
      if (!active || pollTimer) return
      pollTimer = window.setInterval(async () => {
        if (!active || busyRef.current) return
        const reqEpoch = epochRef.current
        const reqSid = selectedScenarioRef.current
        try {
          const next = await api.stepTwin(reqSid)
          if (
            active &&
            reqEpoch === epochRef.current &&
            next.scenario_id === selectedScenarioRef.current
          ) {
            setTwin(next)
            setWsConnected(true)
          }
        } catch {
          if (active) setWsConnected(false)
        }
      }, 1800)
    }

    const connect = () => {
      if (!active) return
      const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      const ws = new WebSocket(`${proto}//${window.location.host}/ws/telemetry`)
      wsRef.current = ws

      ws.onopen = () => {
        if (active) {
          wsFailures = 0
          setWsConnected(true)
        }
      }
      ws.onmessage = (evt) => {
        if (!active || busyRef.current) return
        try {
          const payload = JSON.parse(evt.data) as TwinStatePayload
          if (payload.scenario_id === selectedScenarioRef.current) {
            setTwin(payload)
          }
        } catch {
          // ignore malformed frame
        }
      }
      ws.onclose = () => {
        if (!active) return
        wsFailures += 1
        if (wsFailures >= 2) {
          // Fall back seamlessly to HTTP telemetry stepping on serverless deployments
          startPolling()
          return
        }
        setWsConnected(false)
        reconnectTimer = window.setTimeout(connect, 1500)
      }
      ws.onerror = () => {
        ws.close()
      }
    }

    connect()
    return () => {
      active = false
      if (reconnectTimer) window.clearTimeout(reconnectTimer)
      if (pollTimer) window.clearInterval(pollTimer)
      wsRef.current?.close()
    }
  }, [])

  const handleAction = async (
    fn: () => Promise<TwinStatePayload>,
    targetScenarioId?: string
  ) => {
    epochRef.current += 1
    if (targetScenarioId) {
      selectedScenarioRef.current = targetScenarioId
    }
    busyRef.current = true
    setBusyAction(true)
    setErrorBanner(null)
    try {
      const next = await fn()
      selectedScenarioRef.current = next.scenario_id
      setTwin(next)
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : 'Operation failed')
    } finally {
      busyRef.current = false
      setBusyAction(false)
    }
  }

  const handleRunWhatIf = async (interventions: Record<string, number>) => {
    setBusyAction(true)
    try {
      const sid = selectedScenarioRef.current
      const [res, tl] = await Promise.all([
        api.runWhatIf(interventions, sid),
        api.getCounterfactualTimeline(interventions, 35, sid),
      ])
      setWhatIfResult(res)
      setTimelineResult(tl)
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : 'Simulation failed')
    } finally {
      setBusyAction(false)
    }
  }

  const handleFetchPareto = async () => {
    try {
      const res = await api.getPareto(selectedScenarioRef.current)
      setPareto(res)
    } catch {
      // ignore transient fetch failure
    }
  }

  const handleLoadIntoWhatIf = async (interventions: Record<string, number>) => {
    setWhatIfPreset({ ...interventions })
    await handleRunWhatIf(interventions)
  }

  const runLiveDemo = async () => {
    demoCancelRef.current = false
    const sleep = (ms: number) => new Promise((r) => window.setTimeout(r, ms))
    const sid = selectedScenarioRef.current
    try {
      setDemoStep({ step: 1, label: 'Step 1/4: Injecting live fault cascade to stress the Digital Twin...' })
      const faultId = (SCENARIO_FAULTS[sid] ?? [])[0]?.id ?? 'thermal_cascade'
      const faulted = await api.injectFault(faultId, 1.25, sid)
      setTwin(faulted)
      await handleFetchPareto()
      if (demoCancelRef.current) return
      await sleep(2200)

      // Step 2: Test the spurious correlated symptom trap
      const trap = faulted.recommendation.spurious_contrast
      if (trap) {
        const spec = faulted.causal_graph.nodes.find((n) => n.name === trap.variable)
        const curr = faulted.current_values[trap.variable] ?? spec?.nominal_val ?? 0
        const fakeVal = spec
          ? Math.max(spec.min_val, Math.min(spec.max_val, curr * (1 + trap.attempted_delta_pct / 100)))
          : curr * 0.85
        setDemoStep({
          step: 2,
          label: `Step 2/4: Testing naive fix do(${trap.label}) — correlated r=${trap.pearson_corr.toFixed(2)}, checking if it prevents failure...`,
        })
        await handleLoadIntoWhatIf({ [trap.variable]: fakeVal })
        if (demoCancelRef.current) return
        await sleep(2600)
      }

      // Step 3: Simulate the causal minimum intervention + counterfactual timeline
      const recIv = faulted.recommendation.actions.reduce<Record<string, number>>((acc, a) => {
        acc[a.variable] = a.recommended_value
        return acc
      }, {})
      if (Object.keys(recIv).length > 0) {
        setDemoStep({
          step: 3,
          label: 'Step 3/4: Simulating Causal Minimum Intervention & Counterfactual Timeline Diff...',
        })
        await handleLoadIntoWhatIf(recIv)
        if (demoCancelRef.current) return
        await sleep(2600)

        setDemoStep({
          step: 4,
          label: 'Step 4/4: Actuating root-cause intervention on live Digital Twin & recovering safely!',
        })
        const recovered = await api.applyIntervention(recIv, sid)
        setTwin(recovered)
        await sleep(2200)
      }
    } finally {
      setDemoStep(null)
    }
  }

  const highlightedPaths = useMemo(() => {
    if (whatIfResult && whatIfResult.causal_paths_activated.length > 0) {
      return whatIfResult.causal_paths_activated
    }
    return twin?.recommendation.causal_paths ?? []
  }, [whatIfResult, twin])

  if (!twin) {
    return (
      <div className="min-h-screen bg-[#080C14] flex items-center justify-center p-6">
        <div className="bg-[#0F1623] border border-[#1E293B] rounded-xl p-6 max-w-md w-full text-center space-y-3">
          <Cpu className="w-8 h-8 text-cyan-400 mx-auto animate-pulse" />
          <h1 className="text-lg font-semibold text-slate-100">Initializing CausalTwin Engine</h1>
          <p className="text-xs text-slate-400">
            Connecting to real-time telemetry stream and discovering Structural Causal Model...
          </p>
          {errorBanner && (
            <div className="p-2 rounded bg-rose-500/15 border border-rose-500/30 text-rose-300 text-xs">
              {errorBanner}
            </div>
          )}
        </div>
      </div>
    )
  }

  const targetNode =
    twin.causal_graph.nodes.find((n) => n.category === 'target')?.name ?? 'failure_prob'
  const faults = SCENARIO_FAULTS[twin.scenario_id] ?? []
  const statusStyles =
    twin.failure_status === 'critical'
      ? 'bg-rose-500/15 text-rose-300 border-rose-500/40'
      : twin.failure_status === 'elevated'
      ? 'bg-amber-500/15 text-amber-300 border-amber-500/40'
      : 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40'

  return (
    <div className="min-h-screen bg-[#080C14] text-slate-100 flex flex-col">
      {/* Top Command Bar */}
      <header className="sticky top-0 z-30 bg-[#0B101B]/95 backdrop-blur border-b border-[#1E293B] px-4 lg:px-6 py-3">
        <div className="max-w-[1600px] mx-auto flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 rounded-lg bg-gradient-to-br from-cyan-500/25 to-violet-500/25 border border-cyan-500/40 flex items-center justify-center text-cyan-300 shadow">
              <Cpu className="w-5 h-5" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-base font-bold tracking-tight text-white">CausalTwin</h1>
                <span className="text-[10px] font-mono uppercase px-1.5 py-0.5 rounded bg-cyan-500/15 text-cyan-300 border border-cyan-500/30">
                  Causal Digital Twin AI
                </span>
                <span
                  className={`inline-flex items-center gap-1 text-[10px] font-mono px-1.5 py-0.5 rounded border ${
                    wsConnected
                      ? 'bg-emerald-500/10 text-emerald-300 border-emerald-500/30'
                      : 'bg-rose-500/10 text-rose-300 border-rose-500/30'
                  }`}
                >
                  {wsConnected ? <Wifi className="w-3 h-3" /> : <WifiOff className="w-3 h-3" />}
                  {wsConnected ? `LIVE · T#${twin.tick}` : 'RECONNECTING'}
                </span>
              </div>
              <p className="text-[11px] text-slate-400">
                {twin.scenario_name} · {twin.domain}
              </p>
            </div>
          </div>

          {/* Controls & Scenario Switcher */}
          <div className="flex flex-wrap items-center gap-2">
            <select
              value={scenarios.some((s) => s.id === twin.scenario_id) ? twin.scenario_id : ''}
              disabled={busyAction}
              onChange={(e) => {
                const nextId = e.target.value
                if (nextId) {
                  setSelectedNode(null)
                  setWhatIfResult(null)
                  setTimelineResult(null)
                  setPareto(null)
                  setWhatIfPreset(null)
                  handleAction(() => api.switchScenario(nextId), nextId)
                }
              }}
              className="bg-[#111927] border border-[#253248] rounded-lg px-2.5 py-1.5 text-xs text-slate-200 focus:outline-none focus:border-cyan-500 cursor-pointer disabled:opacity-60"
            >
              {scenarios.map((sc) => (
                <option key={sc.id} value={sc.id}>
                  {sc.domain}: {sc.name}
                </option>
              ))}
              {!scenarios.some((s) => s.id === twin.scenario_id) && (
                <option value="">Custom CSV: {twin.scenario_name}</option>
              )}
            </select>

            <button
              onClick={runLiveDemo}
              disabled={busyAction || demoStep !== null}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-gradient-to-r from-cyan-500 to-violet-500 hover:from-cyan-400 hover:to-violet-400 text-slate-950 transition shadow-md shadow-cyan-500/20 cursor-pointer disabled:opacity-50"
            >
              <Sparkles className="w-3.5 h-3.5" />
              {demoStep ? `Demo ${demoStep.step}/4` : 'Run Live Demo'}
            </button>

            <a
              href={`/api/twin/rca-report?scenario_id=${encodeURIComponent(twin.scenario_id)}`}
              download
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium bg-[#111927] hover:bg-slate-800 border border-[#253248] text-slate-200 transition"
            >
              <FileText className="w-3.5 h-3.5 text-emerald-400" />
              RCA Report
            </a>

            <button
              onClick={() => setCsvModalOpen(true)}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium bg-[#111927] hover:bg-slate-800 border border-[#253248] text-slate-200 transition cursor-pointer"
            >
              <Upload className="w-3.5 h-3.5 text-cyan-400" />
              Ingest CSV
            </button>

            {faults.length > 0 && (
              <button
                onClick={() =>
                  handleAction(() => api.injectFault(faults[0].id, 1.25, twin.scenario_id))
                }
                disabled={busyAction}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-semibold bg-rose-500/20 hover:bg-rose-500/30 text-rose-200 border border-rose-500/40 transition cursor-pointer disabled:opacity-50"
              >
                <Flame className="w-3.5 h-3.5 text-rose-400" />
                {faults[0].label}
              </button>
            )}

            <button
              onClick={() => {
                setWhatIfResult(null)
                setTimelineResult(null)
                setPareto(null)
                handleAction(() => api.resetTwin(twin.scenario_id))
              }}
              disabled={busyAction}
              className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 transition cursor-pointer"
            >
              <RotateCcw className="w-3.5 h-3.5" />
              Reset Twin
            </button>

            <button
              onClick={() =>
                handleAction(() =>
                  api.toggleStream(twin.streaming ? 'pause' : 'resume', twin.scenario_id)
                )
              }
              className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium bg-[#111927] hover:bg-slate-800 border border-[#253248] text-slate-300 cursor-pointer"
            >
              {twin.streaming ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
              {twin.streaming ? 'Pause' : 'Resume'}
            </button>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="flex-1 max-w-[1600px] w-full mx-auto p-4 lg:p-6 space-y-5">
        {demoStep && (
          <div className="p-3 rounded-xl bg-gradient-to-r from-cyan-500/15 via-violet-500/15 to-emerald-500/15 border border-cyan-400/40 text-cyan-100 text-xs flex items-center justify-between gap-3 shadow-lg">
            <div className="flex items-center gap-2.5 font-medium">
              <Sparkles className="w-4 h-4 text-cyan-300 animate-pulse shrink-0" />
              <span>{demoStep.label}</span>
            </div>
            <button
              onClick={() => {
                demoCancelRef.current = true
                setDemoStep(null)
              }}
              className="px-2 py-0.5 rounded bg-slate-800/80 hover:bg-slate-700 text-slate-200 text-[11px] cursor-pointer"
            >
              Stop Tour
            </button>
          </div>
        )}

        {errorBanner && (
          <div className="p-3 rounded-lg bg-rose-500/15 border border-rose-500/35 text-rose-200 text-xs flex items-center justify-between">
            <span>{errorBanner}</span>
            <button onClick={() => setErrorBanner(null)} className="underline cursor-pointer">
              Dismiss
            </button>
          </div>
        )}

        {/* Top KPI Strip */}
        <section className="grid grid-cols-2 lg:grid-cols-5 gap-3">
          <div className={`rounded-xl border p-3.5 ${statusStyles}`}>
            <div className="flex items-center justify-between text-[11px] uppercase tracking-wider font-semibold opacity-90">
              <span>Causal Failure Risk</span>
              {twin.failure_status === 'nominal' ? (
                <ShieldCheck className="w-4 h-4" />
              ) : (
                <AlertTriangle className="w-4 h-4" />
              )}
            </div>
            <div className="mt-1 text-2xl font-bold font-mono">
              {(twin.failure_prob * 100).toFixed(1)}%
            </div>
            <div className="mt-0.5 text-[11px] opacity-80">
              Status: <span className="uppercase font-semibold">{twin.failure_status}</span>
            </div>
          </div>

          <div className="bg-[#0F1623] border border-[#1E293B] rounded-xl p-3.5">
            <div className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold">
              Conventional ML Risk
            </div>
            <div className="mt-1 text-2xl font-bold font-mono text-slate-200">
              {(twin.observational_ml_risk * 100).toFixed(1)}%
            </div>
            <div className="mt-0.5 text-[11px] text-slate-400">
              Observational RF (no <code className="text-cyan-300">do()</code>)
            </div>
          </div>

          <div className="bg-[#0F1623] border border-[#1E293B] rounded-xl p-3.5">
            <div className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold">
              Best Causal Mitigation
            </div>
            <div className="mt-1 text-2xl font-bold font-mono text-emerald-400">
              -{twin.recommendation.relative_risk_reduction_pct.toFixed(1)}%
            </div>
            <div className="mt-0.5 text-[11px] text-slate-400">
              Target Risk → {(twin.recommendation.predicted_failure_prob * 100).toFixed(1)}%
            </div>
          </div>

          <div className="bg-[#0F1623] border border-[#1E293B] rounded-xl p-3.5">
            <div className="text-[11px] uppercase tracking-wider text-slate-400 font-semibold">
              Discovered Causal Edges
            </div>
            <div className="mt-1 text-2xl font-bold font-mono text-cyan-300">
              {twin.causal_graph.edges.length}
            </div>
            <div className="mt-0.5 text-[11px] text-slate-400">
              Avg Stability {(twin.causal_graph.avg_edge_stability * 100).toFixed(0)}% · v
              {twin.causal_graph.graph_version}
            </div>
          </div>

          <div className="bg-[#0F1623] border border-[#1E293B] rounded-xl p-3.5 col-span-2 lg:col-span-1">
            <div className="flex items-center justify-between text-[11px] uppercase tracking-wider text-slate-400 font-semibold">
              <span>Live Overrides</span>
              <Activity className="w-3.5 h-3.5 text-cyan-400" />
            </div>
            <div className="mt-1 text-2xl font-bold font-mono text-slate-100">
              {Object.keys(twin.active_interventions).length}
            </div>
            <div className="mt-0.5 text-[11px] text-slate-400 truncate">
              {Object.keys(twin.active_interventions).length > 0
                ? Object.entries(twin.active_interventions)
                    .map(([k, v]) => `${k}=${v}`)
                    .join(', ')
                : 'Autonomous nominal setpoint'}
            </div>
          </div>
        </section>

        {/* Minimum Intervention Recommendation Banner */}
        <RecommendationPanel
          recommendation={twin.recommendation}
          pareto={pareto}
          onFetchPareto={handleFetchPareto}
          onApplyRecommendation={(iv) =>
            handleAction(() => api.applyIntervention(iv, twin.scenario_id))
          }
          onSimulateRecommendation={handleLoadIntoWhatIf}
          isApplying={busyAction}
        />

        {/* Core Twin Row: Dynamic Causal Graph + Correlation vs Causation */}
        <section className="grid grid-cols-1 xl:grid-cols-12 gap-4">
          <div className="xl:col-span-7">
            <CausalGraphPanel
              graph={twin.causal_graph}
              currentValues={twin.current_values}
              activeInterventions={twin.active_interventions}
              highlightedPaths={highlightedPaths}
              selectedNode={selectedNode}
              onSelectNode={setSelectedNode}
              onRediscover={() => handleAction(() => api.rediscover(twin.scenario_id))}
              isRediscovering={busyAction}
            />
          </div>
          <div className="xl:col-span-5">
            <CorrelationVsCausationPanel
              items={twin.correlation_vs_causation}
              selectedNode={selectedNode}
              onSelectNode={setSelectedNode}
            />
          </div>
        </section>

        {/* What-If Simulator + Additional Fault Controls */}
        <section className="grid grid-cols-1 xl:grid-cols-12 gap-4">
          <div className="xl:col-span-7">
            <WhatIfSimulatorPanel
              specs={twin.causal_graph.nodes}
              currentValues={twin.current_values}
              targetNode={targetNode}
              whatIfResult={whatIfResult}
              timelineResult={timelineResult}
              presetInterventions={whatIfPreset}
              onRunWhatIf={handleRunWhatIf}
              onApplyLive={(iv) =>
                handleAction(() => api.applyIntervention(iv, twin.scenario_id))
              }
              isSimulating={busyAction}
            />
          </div>

          {/* Live Sensor & Control Readout Matrix + Fault Presets */}
          <div className="xl:col-span-5 bg-[#0F1623] border border-[#1E293B] rounded-xl flex flex-col overflow-hidden shadow-lg">
            <div className="px-4 py-3 border-b border-[#1E293B] bg-[#111927] flex items-center justify-between">
              <div>
                <h2 className="text-sm font-semibold text-slate-100">
                  Live Digital Twin State & Stress Testing
                </h2>
                <p className="text-[11px] text-slate-400">
                  Real-time telemetry readings across all discovered nodes
                </p>
              </div>
              <span className="text-[11px] font-mono text-slate-400">{twin.timestamp} UTC</span>
            </div>

            <div className="p-4 space-y-4 flex-1">
              {faults.length > 0 && (
                <div className="flex flex-wrap gap-2">
                  {faults.map((f) => (
                    <button
                      key={f.id}
                      onClick={() =>
                        handleAction(() => api.injectFault(f.id, 1.25, twin.scenario_id))
                      }
                      disabled={busyAction}
                      className="px-2.5 py-1 rounded-md text-[11px] font-medium bg-rose-500/10 hover:bg-rose-500/20 text-rose-300 border border-rose-500/30 transition cursor-pointer"
                    >
                      {f.label}
                    </button>
                  ))}
                </div>
              )}

              <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
                {twin.causal_graph.nodes.map((n) => {
                  const v = twin.current_values[n.name] ?? n.nominal_val
                  const isTarget = n.category === 'target'
                  const pctRange = Math.min(
                    100,
                    Math.max(0, ((v - n.min_val) / Math.max(n.max_val - n.min_val, 1e-5)) * 100)
                  )
                  return (
                    <div
                      key={n.name}
                      onClick={() => setSelectedNode(selectedNode === n.name ? null : n.name)}
                      className={`p-2.5 rounded-lg border cursor-pointer transition ${
                        selectedNode === n.name
                          ? 'bg-cyan-500/10 border-cyan-400'
                          : 'bg-[#0A0F1A] border-[#1A2436] hover:border-[#2C3E5C]'
                      }`}
                    >
                      <div className="flex items-center justify-between text-[10px] text-slate-400">
                        <span className="truncate">{n.label}</span>
                        {n.controllable && (
                          <span className="text-cyan-400 font-mono">CTRL</span>
                        )}
                      </div>
                      <div className="mt-1 text-sm font-mono font-bold text-slate-100">
                        {isTarget
                          ? `${(v * 100).toFixed(1)}%`
                          : `${v.toFixed(n.max_val > 50 ? 1 : 2)} ${n.unit}`}
                      </div>
                      <div className="mt-1.5 h-1 bg-slate-800 rounded-full overflow-hidden">
                        <div
                          className={`h-full rounded-full ${
                            isTarget
                              ? v > 0.5
                                ? 'bg-rose-500'
                                : 'bg-emerald-400'
                              : n.controllable
                              ? 'bg-cyan-400'
                              : 'bg-amber-400'
                          }`}
                          style={{ width: `${pctRange}%` }}
                        />
                      </div>
                    </div>
                  )
                })}
              </div>
            </div>
          </div>
        </section>

        {/* Bottom Row: Time-Series Telemetry + Heterogeneous Event Stream */}
        <TelemetryStreamPanel
          history={twin.history}
          events={twin.events}
          specs={twin.causal_graph.nodes}
          targetNode={targetNode}
          observationalMlRisk={twin.observational_ml_risk}
        />
      </main>

      <CsvUploadModal
        open={csvModalOpen}
        onClose={() => setCsvModalOpen(false)}
        onUploaded={() => {
          epochRef.current += 1
          refreshState()
        }}
        currentScenarioId={twin.scenario_id}
      />
    </div>
  )
}

export default App
