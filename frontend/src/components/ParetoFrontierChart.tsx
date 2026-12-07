import React, { useMemo, useState } from 'react'
import { ParetoFrontierResponse, ParetoPoint } from '../types'

interface Props {
  pareto: ParetoFrontierResponse | null
  onSelectPoint: (interventions: Record<string, number>) => void
}

const COLORS = ['#22D3EE', '#A78BFA', '#10B981', '#F59E0B']

export const ParetoFrontierChart: React.FC<Props> = ({ pareto, onSelectPoint }) => {
  const [hovered, setHovered] = useState<ParetoPoint | null>(null)

  const chart = useMemo(() => {
    if (!pareto || Object.keys(pareto.curves).length === 0) return null
    const W = 540
    const H = 190
    const padL = 42
    const padR = 16
    const padT = 16
    const padB = 28
    const plotW = W - padL - padR
    const plotH = H - padT - padB

    const entries = Object.entries(pareto.curves)
    const maxEffort = Math.max(
      25,
      ...entries.flatMap(([, pts]) => pts.map((p) => p.effort_pct))
    )

    const toX = (effort: number) => padL + (effort / maxEffort) * plotW
    const toY = (prob: number) => padT + (1 - Math.min(1, Math.max(0, prob))) * plotH

    return { W, H, padL, padT, plotW, plotH, entries, maxEffort, toX, toY }
  }, [pareto])

  if (!chart || !pareto) {
    return (
      <div className="text-[11px] text-slate-400 p-3 bg-[#0A0F1A] border border-[#1E293B] rounded-lg">
        No controllable causal levers discovered yet for Pareto trade-off frontier.
      </div>
    )
  }

  const threshY = chart.toY(pareto.target_threshold)

  return (
    <div className="bg-[#0A0F1A] border border-[#1E293B] rounded-lg p-3 space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <span className="text-xs font-semibold text-slate-200">
            Intervention Pareto Frontier (Effort % vs. Failure Risk %)
          </span>
          <p className="text-[10px] text-slate-400">
            Click any point along a lever curve to load & simulate that exact intervention
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-3 text-[10px] font-mono">
          {chart.entries.map(([varName, pts], idx) => (
            <span key={varName} className="inline-flex items-center gap-1 text-slate-300">
              <span
                className="w-2.5 h-2.5 rounded-full"
                style={{ backgroundColor: COLORS[idx % COLORS.length] }}
              />
              {pts[0]?.label ?? varName}
            </span>
          ))}
        </div>
      </div>

      <svg viewBox={`0 0 ${chart.W} ${chart.H}`} className="w-full h-44 select-none">
        {/* Y-axis ticks */}
        {[0, 0.25, 0.5, 0.75, 1.0].map((v) => {
          const y = chart.toY(v)
          return (
            <g key={v}>
              <line
                x1={chart.padL}
                y1={y}
                x2={chart.padL + chart.plotW}
                y2={y}
                stroke="#182235"
              />
              <text
                x={chart.padL - 6}
                y={y + 3}
                textAnchor="end"
                fontSize="9"
                fill="#64748B"
                fontFamily="ui-monospace, monospace"
              >
                {(v * 100).toFixed(0)}%
              </text>
            </g>
          )
        })}

        {/* Safe Threshold 15% */}
        <line
          x1={chart.padL}
          y1={threshY}
          x2={chart.padL + chart.plotW}
          y2={threshY}
          stroke="#10B981"
          strokeDasharray="4 4"
          strokeWidth={1.2}
        />
        <text
          x={chart.padL + chart.plotW - 4}
          y={threshY - 4}
          textAnchor="end"
          fontSize="8.5"
          fill="#34D399"
          fontFamily="ui-monospace, monospace"
        >
          Safe Envelope ≤ {(pareto.target_threshold * 100).toFixed(0)}%
        </text>

        {/* X-axis label */}
        <text
          x={chart.padL + chart.plotW / 2}
          y={chart.H - 4}
          textAnchor="middle"
          fontSize="9"
          fill="#64748B"
        >
          Normalized Intervention Effort (% change) →
        </text>

        {/* Curves & Interactive Dots */}
        {chart.entries.map(([varName, pts], idx) => {
          const color = COLORS[idx % COLORS.length]
          const polyPts = pts
            .map((p) => `${chart.toX(p.effort_pct).toFixed(1)},${chart.toY(p.predicted_failure_prob).toFixed(1)}`)
            .join(' ')
          return (
            <g key={varName}>
              <polyline fill="none" stroke={color} strokeWidth={2} points={polyPts} />
              {pts.map((p, pIdx) => {
                const cx = chart.toX(p.effort_pct)
                const cy = chart.toY(p.predicted_failure_prob)
                const isHov =
                  hovered?.variable === p.variable && hovered?.target_value === p.target_value
                return (
                  <circle
                    key={pIdx}
                    cx={cx}
                    cy={cy}
                    r={isHov ? 5.5 : p.meets_threshold ? 4 : 3}
                    fill={p.meets_threshold ? '#10B981' : color}
                    stroke="#090D16"
                    strokeWidth={1.4}
                    className="cursor-pointer transition-all"
                    onMouseEnter={() => setHovered(p)}
                    onMouseLeave={() => setHovered(null)}
                    onClick={() => onSelectPoint({ [p.variable]: p.target_value })}
                  />
                )
              })}
            </g>
          )
        })}
      </svg>

      {hovered && (
        <div className="text-[11px] font-mono text-cyan-200 bg-[#111927] border border-cyan-500/30 rounded px-2.5 py-1 flex flex-wrap items-center justify-between gap-2">
          <span>
            do({hovered.label} = {hovered.target_value} {hovered.unit})
          </span>
          <span>
            Effort: {hovered.effort_pct.toFixed(1)}% · Predicted Risk:{' '}
            {(hovered.predicted_failure_prob * 100).toFixed(1)}% (-{hovered.risk_reduction_pct.toFixed(1)}%)
          </span>
        </div>
      )}
    </div>
  )
}
