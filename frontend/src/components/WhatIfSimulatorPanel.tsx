import React, { useEffect, useMemo, useState } from 'react'
import { ArrowRight, FlaskConical, History, Play, RotateCcw, Sliders, Zap } from 'lucide-react'
import { CounterfactualTimelineResponse, VariableSpec, WhatIfResponse } from '../types'

interface Props {
  specs: VariableSpec[]
  currentValues: Record<string, number>
  targetNode: string
  whatIfResult: WhatIfResponse | null
  timelineResult: CounterfactualTimelineResponse | null
  presetInterventions: Record<string, number> | null
  onRunWhatIf: (interventions: Record<string, number>) => void
  onApplyLive: (interventions: Record<string, number>) => void
  isSimulating?: boolean
}

export const WhatIfSimulatorPanel: React.FC<Props> = ({
  specs,
  currentValues,
  targetNode,
  whatIfResult,
  timelineResult,
  presetInterventions,
  onRunWhatIf,
  onApplyLive,
  isSimulating = false,
}) => {
  const [selectedVar, setSelectedVar] = useState<string>('')
  const [sliderVal, setSliderVal] = useState<number>(0)
  const [showAllVariables, setShowAllVariables] = useState(false)

  const candidates = specs.filter((s) =>
    showAllVariables ? s.name !== targetNode : s.controllable && s.name !== targetNode
  )

  useEffect(() => {
    if (presetInterventions && Object.keys(presetInterventions).length > 0) {
      const [v, val] = Object.entries(presetInterventions)[0]
      setSelectedVar(v)
      setSliderVal(val)
      return
    }
    if (!selectedVar || !specs.some((s) => s.name === selectedVar)) {
      const firstCtrl = specs.find((s) => s.controllable) ?? specs[0]
      if (firstCtrl) {
        setSelectedVar(firstCtrl.name)
        setSliderVal(currentValues[firstCtrl.name] ?? firstCtrl.nominal_val)
      }
    }
  }, [specs, presetInterventions])

  const activeSpec = specs.find((s) => s.name === selectedVar) ?? specs[0]
  const currVal = activeSpec ? currentValues[activeSpec.name] ?? activeSpec.nominal_val : 0
  const deltaPct =
    activeSpec && Math.abs(currVal) > 1e-5 ? ((sliderVal - currVal) / Math.abs(currVal)) * 100 : 0

  const handleSelectVar = (name: string) => {
    setSelectedVar(name)
    const sp = specs.find((s) => s.name === name)
    if (sp) {
      const base = currentValues[name] ?? sp.nominal_val
      // Default preview to a -10% or +10% exploration step
      const init = sp.category === 'control' ? base : base
      setSliderVal(init)
    }
  }

  const timelineSvg = useMemo(() => {
    if (!timelineResult || timelineResult.points.length < 2) return null
    const pts = timelineResult.points
    const W = 540
    const H = 140
    const padL = 36
    const padR = 10
    const padT = 12
    const padB = 18
    const plotW = W - padL - padR
    const plotH = H - padT - padB
    const toX = (i: number) => padL + (i / (pts.length - 1)) * plotW
    const toY = (p: number) => padT + (1 - Math.min(1, Math.max(0, p))) * plotH

    const actualLine = pts.map((p, i) => `${toX(i).toFixed(1)},${toY(p.actual_prob).toFixed(1)}`).join(' ')
    const cfLine = pts.map((p, i) => `${toX(i).toFixed(1)},${toY(p.counterfactual_prob).toFixed(1)}`).join(' ')
    const ciPoly = [
      ...pts.map((p, i) => `${toX(i).toFixed(1)},${toY(p.ci_high).toFixed(1)}`),
      ...pts
        .slice()
        .reverse()
        .map((p, i) => `${toX(pts.length - 1 - i).toFixed(1)},${toY(p.ci_low).toFixed(1)}`),
    ].join(' ')

    return { W, H, padL, padT, plotW, plotH, actualLine, cfLine, ciPoly, toY }
  }, [timelineResult])

  return (
    <div className="bg-[#0F1623] border border-[#1E293B] rounded-xl flex flex-col overflow-hidden shadow-lg">
      <div className="px-4 py-3 border-b border-[#1E293B] bg-[#111927] flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2.5">
          <div className="p-1.5 rounded-lg bg-violet-500/15 border border-violet-500/30 text-violet-400">
            <FlaskConical className="w-4 h-4" />
          </div>
          <div>
            <h2 className="text-sm font-semibold text-slate-100">
              What-If Counterfactual Simulator
            </h2>
            <p className="text-[11px] text-slate-400">
              Pearl <code className="text-violet-300">do(X = x)</code> graph mutilation & downstream
              cascade prediction
            </p>
          </div>
        </div>

        <label className="inline-flex items-center gap-1.5 text-[11px] text-slate-400 cursor-pointer">
          <input
            type="checkbox"
            checked={showAllVariables}
            onChange={(e) => setShowAllVariables(e.target.checked)}
            className="rounded border-slate-600 bg-slate-800 text-cyan-500"
          />
          Include non-controllable sensors (test spurious trap)
        </label>
      </div>

      <div className="p-4 space-y-4">
        {/* Variable Picker Pills */}
        <div className="flex flex-wrap gap-1.5">
          {candidates.map((c) => {
            const active = c.name === activeSpec?.name
            return (
              <button
                key={c.name}
                onClick={() => handleSelectVar(c.name)}
                className={`px-2.5 py-1 rounded-md text-xs font-medium border transition cursor-pointer ${
                  active
                    ? 'bg-violet-500/20 border-violet-400 text-violet-200'
                    : 'bg-[#0B101B] border-[#1E293B] text-slate-400 hover:text-slate-200'
                }`}
              >
                {c.label}
                {!c.controllable && (
                  <span className="ml-1 text-[9px] text-rose-400 uppercase">(non-ctrl)</span>
                )}
              </button>
            )
          })}
        </div>

        {/* Slider Control */}
        {activeSpec && (
          <div className="bg-[#0A0F1A] border border-[#1E293B] rounded-lg p-3 space-y-2.5">
            <div className="flex items-center justify-between text-xs">
              <div className="flex items-center gap-2">
                <Sliders className="w-3.5 h-3.5 text-violet-400" />
                <span className="font-semibold text-slate-200">
                  do({activeSpec.label} ={' '}
                  <span className="text-cyan-300 font-mono">
                    {sliderVal.toFixed(activeSpec.max_val > 50 ? 1 : 2)} {activeSpec.unit}
                  </span>
                  )
                </span>
              </div>
              <div className="flex items-center gap-2 font-mono text-[11px]">
                <span className="text-slate-400">
                  Current: {currVal.toFixed(activeSpec.max_val > 50 ? 1 : 2)}
                </span>
                <span
                  className={`px-1.5 py-0.5 rounded font-semibold ${
                    Math.abs(deltaPct) < 0.5
                      ? 'bg-slate-800 text-slate-400'
                      : deltaPct < 0
                      ? 'bg-amber-500/15 text-amber-300'
                      : 'bg-cyan-500/15 text-cyan-300'
                  }`}
                >
                  {deltaPct >= 0 ? '+' : ''}
                  {deltaPct.toFixed(1)}%
                </span>
              </div>
            </div>

            <input
              type="range"
              min={activeSpec.min_val}
              max={activeSpec.max_val}
              step={(activeSpec.max_val - activeSpec.min_val) / 100}
              value={sliderVal}
              onChange={(e) => setSliderVal(parseFloat(e.target.value))}
              className="w-full accent-violet-400 cursor-pointer"
            />

            <div className="flex items-center justify-between text-[10px] text-slate-500 font-mono">
              <span>
                Min {activeSpec.min_val} {activeSpec.unit}
              </span>
              <span>
                Nominal {activeSpec.nominal_val} {activeSpec.unit}
              </span>
              <span>
                Max {activeSpec.max_val} {activeSpec.unit}
              </span>
            </div>

            <div className="flex flex-wrap items-center justify-end gap-2 pt-1">
              <button
                onClick={() => setSliderVal(currVal)}
                className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-md text-xs text-slate-300 bg-slate-800 hover:bg-slate-700 border border-slate-700 cursor-pointer"
              >
                <RotateCcw className="w-3 h-3" /> Reset
              </button>
              <button
                onClick={() => onRunWhatIf({ [activeSpec.name]: sliderVal })}
                disabled={isSimulating}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold bg-violet-500 hover:bg-violet-400 text-slate-950 transition cursor-pointer disabled:opacity-50"
              >
                <Play className="w-3.5 h-3.5" />
                Simulate Counterfactual
              </button>
              {activeSpec.controllable && (
                <button
                  onClick={() => onApplyLive({ [activeSpec.name]: sliderVal })}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md text-xs font-semibold bg-emerald-500/20 hover:bg-emerald-500/30 text-emerald-300 border border-emerald-500/35 transition cursor-pointer"
                >
                  <Zap className="w-3.5 h-3.5" />
                  Apply Live
                </button>
              )}
            </div>
          </div>
        )}

        {/* Simulation Output */}
        {whatIfResult && (
          <div className="bg-[#0B101B] border border-[#253248] rounded-lg p-3.5 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-3 text-xs">
                <div>
                  <span className="text-[10px] text-slate-400 block">Baseline Failure Prob</span>
                  <span className="font-mono font-bold text-slate-200 text-sm">
                    {(whatIfResult.baseline_failure_prob * 100).toFixed(1)}%
                  </span>
                </div>
                <ArrowRight className="w-4 h-4 text-slate-500" />
                <div>
                  <span className="text-[10px] text-slate-400 block">Counterfactual Prob</span>
                  <span
                    className={`font-mono font-bold text-sm ${
                      whatIfResult.failure_prob_delta < -0.02
                        ? 'text-emerald-400'
                        : whatIfResult.failure_prob_delta > 0.02
                        ? 'text-rose-400'
                        : 'text-slate-300'
                    }`}
                  >
                    {(whatIfResult.predicted_failure_prob * 100).toFixed(1)}%
                  </span>
                </div>
                <div className="text-[11px] font-mono text-slate-400">
                  90% CI [{(whatIfResult.ci_low * 100).toFixed(1)}%,{' '}
                  {(whatIfResult.ci_high * 100).toFixed(1)}%]
                </div>
              </div>

              <span
                className={`px-2 py-0.5 rounded text-xs font-mono font-bold ${
                  whatIfResult.relative_risk_reduction_pct > 5
                    ? 'bg-emerald-500/15 text-emerald-300 border border-emerald-500/30'
                    : whatIfResult.relative_risk_reduction_pct < -5
                    ? 'bg-rose-500/15 text-rose-300 border border-rose-500/30'
                    : 'bg-slate-800 text-slate-300'
                }`}
              >
                {whatIfResult.relative_risk_reduction_pct >= 0 ? '-' : '+'}
                {Math.abs(whatIfResult.relative_risk_reduction_pct).toFixed(1)}% Risk Change
              </span>
            </div>

            <p className="text-[11px] text-slate-300 leading-relaxed">{whatIfResult.explanation}</p>

            {/* Counterfactual Timeline Replay ("What Would Have Happened") */}
            {timelineResult && timelineSvg && (
              <div className="bg-[#090D16] border border-[#1E293B] rounded-lg p-3 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5 text-[11px] font-semibold text-emerald-300">
                    <History className="w-3.5 h-3.5" />
                    Counterfactual Timeline Diff (If <code className="text-violet-300">do()</code> Was Active Over Last {timelineResult.points.length} Ticks)
                  </div>
                  <div className="flex items-center gap-2 text-[10px] font-mono">
                    <span className="text-rose-300">● Actual</span>
                    <span className="text-emerald-300">--- Counterfactual (90% CI)</span>
                  </div>
                </div>

                <svg viewBox={`0 0 ${timelineSvg.W} ${timelineSvg.H}`} className="w-full h-32">
                  {[0, 0.5, 1.0].map((v) => (
                    <g key={v}>
                      <line
                        x1={timelineSvg.padL}
                        y1={timelineSvg.toY(v)}
                        x2={timelineSvg.padL + timelineSvg.plotW}
                        y2={timelineSvg.toY(v)}
                        stroke="#162032"
                      />
                      <text
                        x={timelineSvg.padL - 5}
                        y={timelineSvg.toY(v) + 3}
                        textAnchor="end"
                        fontSize="8.5"
                        fill="#64748B"
                        fontFamily="ui-monospace, monospace"
                      >
                        {(v * 100).toFixed(0)}%
                      </text>
                    </g>
                  ))}
                  <polygon points={timelineSvg.ciPoly} fill="#10B981" fillOpacity="0.16" />
                  <polyline
                    fill="none"
                    stroke="#F43F5E"
                    strokeWidth="1.9"
                    points={timelineSvg.actualLine}
                  />
                  <polyline
                    fill="none"
                    stroke="#10B981"
                    strokeWidth="2.0"
                    strokeDasharray="5 3"
                    points={timelineSvg.cfLine}
                  />
                </svg>

                <div className="flex flex-wrap items-center justify-between gap-2 text-[10.5px] font-mono text-slate-300 pt-0.5">
                  <span>
                    Avg Risk Reduction:{' '}
                    <strong className="text-emerald-400">
                      {timelineResult.avg_risk_reduction_pct.toFixed(1)}%
                    </strong>
                  </span>
                  <span>
                    Peak Risk Avoided:{' '}
                    <strong className="text-cyan-300">
                      {timelineResult.peak_risk_avoided_pct.toFixed(1)}%
                    </strong>
                  </span>
                  <span>
                    Critical Ticks Prevented:{' '}
                    <strong className="text-emerald-300">
                      {timelineResult.ticks_saved_from_critical}
                    </strong>
                  </span>
                </div>
              </div>
            )}

            {/* Downstream Cascade Table */}
            <div className="max-h-[160px] overflow-y-auto border border-[#1A2436] rounded-md">
              <table className="w-full text-[11px] text-left">
                <thead className="bg-[#111927] text-slate-400 sticky top-0">
                  <tr>
                    <th className="px-2.5 py-1.5 font-medium">Downstream Node</th>
                    <th className="px-2.5 py-1.5 font-medium text-right">Baseline</th>
                    <th className="px-2.5 py-1.5 font-medium text-right">Predicted</th>
                    <th className="px-2.5 py-1.5 font-medium text-right">Delta</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#162032] font-mono">
                  {whatIfResult.downstream_impacts.map((imp) => {
                    const isTarget = imp.variable === targetNode
                    return (
                      <tr
                        key={imp.variable}
                        className={imp.intervened ? 'bg-violet-500/10' : isTarget ? 'bg-rose-500/5' : ''}
                      >
                        <td className="px-2.5 py-1.5 font-sans text-slate-200">
                          {imp.label}
                          {imp.intervened && (
                            <span className="ml-1.5 text-[9px] px-1 py-0.5 rounded bg-violet-500/20 text-violet-300 font-mono">
                              DO
                            </span>
                          )}
                        </td>
                        <td className="px-2.5 py-1.5 text-right text-slate-400">
                          {isTarget
                            ? `${(imp.baseline_value * 100).toFixed(1)}%`
                            : imp.baseline_value.toFixed(1)}
                        </td>
                        <td className="px-2.5 py-1.5 text-right text-slate-200">
                          {isTarget
                            ? `${(imp.predicted_value * 100).toFixed(1)}%`
                            : imp.predicted_value.toFixed(1)}
                        </td>
                        <td
                          className={`px-2.5 py-1.5 text-right font-semibold ${
                            Math.abs(imp.delta_pct) < 0.5
                              ? 'text-slate-500'
                              : imp.delta < 0
                              ? 'text-emerald-400'
                              : 'text-amber-300'
                          }`}
                        >
                          {imp.delta_pct >= 0 ? '+' : ''}
                          {imp.delta_pct.toFixed(1)}%
                        </td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
