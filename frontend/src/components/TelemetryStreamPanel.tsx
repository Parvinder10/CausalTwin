import React, { useMemo } from 'react'
import { Activity, Radio } from 'lucide-react'
import { TelemetryEvent, VariableSpec } from '../types'

interface Props {
  history: Array<Record<string, number | string>>
  events: TelemetryEvent[]
  specs: VariableSpec[]
  targetNode: string
  observationalMlRisk: number
}

export const TelemetryStreamPanel: React.FC<Props> = ({
  history,
  events,
  specs,
  targetNode,
  observationalMlRisk,
}) => {
  const chartData = useMemo(() => {
    const slice = history.slice(-60)
    const W = 680
    const H = 195
    const padL = 38
    const padR = 14
    const padT = 16
    const padB = 22
    const plotW = W - padL - padR
    const plotH = H - padT - padB

    const primarySensor = specs.find((s) => s.category === 'sensor') ?? specs[0]
    const sMin = primarySensor?.min_val ?? 0
    const sMax = primarySensor?.max_val ?? 100
    const sSpan = Math.max(sMax - sMin, 1e-4)

    const toX = (idx: number) =>
      slice.length <= 1 ? padL : padL + (idx / (slice.length - 1)) * plotW

    const riskPoints = slice.map((row, idx) => {
      const p = Number(row[targetNode] ?? 0)
      return `${toX(idx).toFixed(1)},${(padT + (1 - Math.min(1, Math.max(0, p))) * plotH).toFixed(1)}`
    })

    const sensorPoints = primarySensor
      ? slice.map((row, idx) => {
          const val = Number(row[primarySensor.name] ?? primarySensor.nominal_val)
          const norm = Math.min(1, Math.max(0, (val - sMin) / sSpan))
          return `${toX(idx).toFixed(1)},${(padT + (1 - norm) * plotH).toFixed(1)}`
        })
      : []

    const riskArea =
      riskPoints.length > 1
        ? `M ${padL},${padT + plotH} L ${riskPoints.join(' L ')} L ${toX(slice.length - 1).toFixed(
            1
          )},${padT + plotH} Z`
        : ''

    return {
      W,
      H,
      padL,
      padT,
      plotW,
      plotH,
      riskPoints: riskPoints.join(' '),
      sensorPoints: sensorPoints.join(' '),
      riskArea,
      primarySensor,
      slice,
    }
  }, [history, specs, targetNode])

  const sevColor: Record<TelemetryEvent['severity'], string> = {
    info: 'bg-slate-800 text-slate-300 border-slate-700',
    warning: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
    critical: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
    intervention: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
  }

  return (
    <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
      {/* Live Time-Series Chart */}
      <div className="lg:col-span-7 bg-[#0F1623] border border-[#1E293B] rounded-xl overflow-hidden shadow-lg">
        <div className="px-4 py-3 border-b border-[#1E293B] bg-[#111927] flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <Activity className="w-4 h-4 text-cyan-400" />
            <h2 className="text-sm font-semibold text-slate-100">
              Real-Time Telemetry & Failure Risk Trajectory
            </h2>
          </div>
          <div className="flex items-center gap-3 text-[11px] font-mono">
            <span className="inline-flex items-center gap-1.5 text-rose-300">
              <span className="w-2.5 h-0.5 bg-rose-400" /> Causal Failure Prob
            </span>
            {chartData.primarySensor && (
              <span className="inline-flex items-center gap-1.5 text-amber-300">
                <span className="w-2.5 h-0.5 bg-amber-400" /> {chartData.primarySensor.label}
              </span>
            )}
            <span className="text-slate-400">
              Obs ML: {(observationalMlRisk * 100).toFixed(1)}%
            </span>
          </div>
        </div>

        <div className="p-3 bg-[#090D16]">
          <svg viewBox={`0 0 ${chartData.W} ${chartData.H}`} className="w-full h-48">
            <defs>
              <linearGradient id="riskFill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#F43F5E" stopOpacity="0.35" />
                <stop offset="100%" stopColor="#F43F5E" stopOpacity="0.02" />
              </linearGradient>
            </defs>

            {/* Y-axis guides */}
            {[0, 0.25, 0.5, 0.75, 1.0].map((v) => {
              const y = chartData.padT + (1 - v) * chartData.plotH
              return (
                <g key={v}>
                  <line
                    x1={chartData.padL}
                    y1={y}
                    x2={chartData.padL + chartData.plotW}
                    y2={y}
                    stroke="#172033"
                    strokeDasharray={v === 0.15 ? '4 4' : undefined}
                  />
                  <text
                    x={chartData.padL - 6}
                    y={y + 3}
                    textAnchor="end"
                    fontSize="9.5"
                    fill="#64748B"
                    fontFamily="ui-monospace, monospace"
                  >
                    {(v * 100).toFixed(0)}%
                  </text>
                </g>
              )
            })}

            {/* Safe threshold line (15%) */}
            <line
              x1={chartData.padL}
              y1={chartData.padT + (1 - 0.15) * chartData.plotH}
              x2={chartData.padL + chartData.plotW}
              y2={chartData.padT + (1 - 0.15) * chartData.plotH}
              stroke="#10B981"
              strokeWidth="1"
              strokeDasharray="4 4"
              strokeOpacity="0.7"
            />

            {chartData.riskArea && <path d={chartData.riskArea} fill="url(#riskFill)" />}

            {chartData.sensorPoints && (
              <polyline
                fill="none"
                stroke="#F59E0B"
                strokeWidth="1.6"
                strokeOpacity="0.75"
                points={chartData.sensorPoints}
              />
            )}

            {chartData.riskPoints && (
              <polyline
                fill="none"
                stroke="#F43F5E"
                strokeWidth="2.2"
                points={chartData.riskPoints}
              />
            )}
          </svg>
        </div>
      </div>

      {/* Heterogeneous Event Stream */}
      <div className="lg:col-span-5 bg-[#0F1623] border border-[#1E293B] rounded-xl overflow-hidden shadow-lg flex flex-col">
        <div className="px-4 py-3 border-b border-[#1E293B] bg-[#111927] flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Radio className="w-4 h-4 text-emerald-400" />
            <h2 className="text-sm font-semibold text-slate-100">
              Heterogeneous Event & Intervention Log
            </h2>
          </div>
          <span className="text-[11px] font-mono text-slate-400">{events.length} events</span>
        </div>

        <div className="p-2.5 space-y-2 max-h-[215px] overflow-y-auto flex-1">
          {events.map((ev) => (
            <div
              key={ev.id}
              className="bg-[#0B101B] border border-[#1A2436] rounded-lg px-3 py-2 text-xs"
            >
              <div className="flex items-center justify-between gap-2 mb-1">
                <span
                  className={`px-1.5 py-0.5 rounded text-[10px] font-mono font-semibold border ${
                    sevColor[ev.severity]
                  }`}
                >
                  {ev.event_type}
                </span>
                <span className="text-[10px] font-mono text-slate-500">
                  tick #{ev.tick} · {ev.timestamp}
                </span>
              </div>
              <p className="text-[11px] text-slate-300 leading-snug">{ev.message}</p>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
