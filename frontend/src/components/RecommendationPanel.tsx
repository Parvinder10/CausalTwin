import React, { useState } from 'react'
import {
  AlertOctagon,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Info,
  LineChart,
  Sparkles,
  Zap,
} from 'lucide-react'
import { InterventionRecommendation, ParetoFrontierResponse } from '../types'
import { ParetoFrontierChart } from './ParetoFrontierChart'

interface Props {
  recommendation: InterventionRecommendation
  pareto: ParetoFrontierResponse | null
  onFetchPareto: () => void
  onApplyRecommendation: (interventions: Record<string, number>) => void
  onSimulateRecommendation: (interventions: Record<string, number>) => void
  isApplying?: boolean
}

export const RecommendationPanel: React.FC<Props> = ({
  recommendation,
  pareto,
  onFetchPareto,
  onApplyRecommendation,
  onSimulateRecommendation,
  isApplying = false,
}) => {
  const [showConfidence, setShowConfidence] = useState(false)
  const [showPareto, setShowPareto] = useState(false)
  const rec = recommendation
  const isHealthy = rec.status === 'healthy_no_action'

  const actionMap = rec.actions.reduce<Record<string, number>>((acc, a) => {
    acc[a.variable] = a.recommended_value
    return acc
  }, {})

  return (
    <div
      className={`rounded-xl border shadow-lg overflow-hidden ${
        isHealthy
          ? 'bg-[#0F1623] border-emerald-500/30'
          : 'bg-gradient-to-br from-[#131C2E] to-[#0F1623] border-cyan-500/40'
      }`}
    >
      {/* Header */}
      <div className="px-4 py-3 border-b border-[#1E293B] flex flex-wrap items-center justify-between gap-2 bg-[#111927]">
        <div className="flex items-center gap-2.5">
          <div
            className={`p-1.5 rounded-lg border ${
              isHealthy
                ? 'bg-emerald-500/15 border-emerald-500/30 text-emerald-400'
                : 'bg-cyan-500/15 border-cyan-500/30 text-cyan-400'
            }`}
          >
            {isHealthy ? <CheckCircle2 className="w-4 h-4" /> : <Sparkles className="w-4 h-4" />}
          </div>
          <div>
            <h2 className="text-sm font-semibold text-slate-100">
              Minimum-Intervention Recommendation Engine
            </h2>
            <p className="text-[11px] text-slate-400">
              Smallest actionable <code className="text-cyan-300">do()</code> change to drop failure risk below{' '}
              {(rec.target_threshold * 100).toFixed(0)}%
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <span className="px-2 py-1 rounded-md text-[11px] font-mono font-semibold bg-slate-800/80 border border-slate-700 text-cyan-300">
            Conf {(rec.confidence.overall_confidence * 100).toFixed(0)}%
          </span>
        </div>
      </div>

      {/* Main Content */}
      <div className="p-4 space-y-3">
        {/* Headline Callout */}
        <div
          className={`p-3 rounded-lg border text-xs leading-relaxed ${
            isHealthy
              ? 'bg-emerald-500/10 border-emerald-500/25 text-emerald-100'
              : 'bg-cyan-500/10 border-cyan-500/30 text-slate-100'
          }`}
        >
          <p className="font-medium">{rec.headline}</p>
        </div>

        {/* Recommended Action Cards */}
        {rec.actions.length > 0 && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
            {rec.actions.map((act) => (
              <div
                key={act.variable}
                className="bg-[#0B101B] border border-cyan-500/30 rounded-lg p-3 flex items-center justify-between"
              >
                <div>
                  <div className="text-[11px] uppercase tracking-wider text-cyan-400 font-semibold">
                    {act.label}
                  </div>
                  <div className="mt-1 flex items-center gap-1.5 text-sm font-mono font-bold text-slate-100">
                    <span className="text-slate-400">{act.current_value.toFixed(1)}</span>
                    <ArrowRight className="w-3.5 h-3.5 text-cyan-400" />
                    <span className="text-emerald-300">
                      {act.recommended_value.toFixed(1)} {act.unit}
                    </span>
                  </div>
                </div>
                <div className="text-right">
                  <span
                    className={`inline-block px-2 py-0.5 rounded text-xs font-mono font-bold ${
                      act.delta_pct < 0
                        ? 'bg-amber-500/15 text-amber-300'
                        : 'bg-emerald-500/15 text-emerald-300'
                    }`}
                  >
                    {act.delta_pct >= 0 ? '+' : ''}
                    {act.delta_pct.toFixed(1)}%
                  </span>
                </div>
              </div>
            ))}
          </div>
        )}

        {/* Risk Reduction Summary + CTA */}
        {!isHealthy && rec.actions.length > 0 && (
          <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
            <div className="flex items-center gap-4 text-xs">
              <div>
                <span className="text-slate-400 block text-[10px]">Current Risk</span>
                <span className="font-mono font-bold text-rose-400 text-sm">
                  {(rec.current_failure_prob * 100).toFixed(1)}%
                </span>
              </div>
              <ArrowRight className="w-4 h-4 text-slate-500" />
              <div>
                <span className="text-slate-400 block text-[10px]">Predicted After do()</span>
                <span className="font-mono font-bold text-emerald-400 text-sm">
                  {(rec.predicted_failure_prob * 100).toFixed(1)}%
                </span>
              </div>
              <div className="px-2 py-1 rounded bg-emerald-500/15 border border-emerald-500/30 text-emerald-300 font-mono font-semibold text-xs">
                -{rec.relative_risk_reduction_pct.toFixed(1)}% Relative Risk
              </div>
            </div>

            <div className="flex items-center gap-2">
              <button
                onClick={() => onSimulateRecommendation(actionMap)}
                className="px-3 py-1.5 rounded-lg text-xs font-medium bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 transition cursor-pointer"
              >
                Load into What-If
              </button>
              <button
                onClick={() => onApplyRecommendation(actionMap)}
                disabled={isApplying}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded-lg text-xs font-semibold bg-cyan-500 hover:bg-cyan-400 text-slate-950 transition shadow-md shadow-cyan-500/20 cursor-pointer disabled:opacity-50"
              >
                <Zap className="w-3.5 h-3.5" />
                Actuate on Live Twin
              </button>
            </div>
          </div>
        )}

        {/* Spurious Correlation Contrast Box */}
        {rec.spurious_contrast && (
          <div className="bg-rose-500/8 border border-rose-500/25 rounded-lg p-2.5 flex items-start gap-2.5">
            <AlertOctagon className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
            <div className="text-[11px] text-rose-100/90 leading-relaxed">
              <span className="font-semibold text-rose-300">
                Why Not {rec.spurious_contrast.label}?{' '}
              </span>
              {rec.spurious_contrast.reason}
            </div>
          </div>
        )}

        {/* Expandable Pareto Frontier & Confidence / Refutation Suite */}
        <div className="border-t border-[#1E293B] pt-2 space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <button
              onClick={() => setShowConfidence((s) => !s)}
              className="inline-flex items-center gap-1.5 text-[11px] text-slate-400 hover:text-slate-200 transition cursor-pointer font-medium"
            >
              <Info className="w-3.5 h-3.5 text-cyan-400" />
              Confidence, Identifiability & 3-Test Refutation Suite
              {showConfidence ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
            </button>

            <button
              onClick={() => {
                const next = !showPareto
                setShowPareto(next)
                if (next) onFetchPareto()
              }}
              className="inline-flex items-center gap-1.5 text-[11px] text-cyan-300 hover:text-cyan-200 bg-cyan-500/10 border border-cyan-500/25 px-2.5 py-1 rounded-md transition cursor-pointer font-medium"
            >
              <LineChart className="w-3.5 h-3.5" />
              {showPareto ? 'Hide Pareto Trade-Off Curve' : 'View Pareto Trade-Off Frontier'}
            </button>
          </div>

          {showPareto && (
            <ParetoFrontierChart
              pareto={pareto}
              onSelectPoint={(iv) => onSimulateRecommendation(iv)}
            />
          )}

          {showConfidence && (
            <div className="mt-2 bg-[#0A0F1A] border border-[#1E293B] rounded-lg p-3 space-y-2.5 text-[11px]">
              <p className="text-slate-300">{rec.detailed_explanation}</p>
              <p className="text-slate-400">{rec.confidence.backdoor_adjustment_note}</p>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 pt-1 font-mono">
                <div className="bg-[#111927] px-2.5 py-1.5 rounded border border-[#1E293B]">
                  <span className="text-slate-400 block text-[10px]">Min Edge Stability</span>
                  <span className="text-cyan-300 font-semibold">
                    {(rec.confidence.edge_stability_min * 100).toFixed(0)}%
                  </span>
                </div>
                <div className="bg-[#111927] px-2.5 py-1.5 rounded border border-[#1E293B]">
                  <span className="text-slate-400 block text-[10px]">Path Structural R²</span>
                  <span className="text-cyan-300 font-semibold">
                    {rec.confidence.structural_r2_along_path.toFixed(2)}
                  </span>
                </div>
                <div className="bg-[#111927] px-2.5 py-1.5 rounded border border-[#1E293B]">
                  <span className="text-slate-400 block text-[10px]">Placebo Refutation</span>
                  <span
                    className={`font-semibold ${
                      rec.confidence.placebo_refutation_passed ? 'text-emerald-400' : 'text-amber-400'
                    }`}
                  >
                    {rec.confidence.placebo_refutation_passed ? 'PASSED' : 'WARN'} (
                    {rec.confidence.placebo_effect_residual.toFixed(2)})
                  </span>
                </div>
                <div className="bg-[#111927] px-2.5 py-1.5 rounded border border-[#1E293B]">
                  <span className="text-slate-400 block text-[10px]">Causal Paths</span>
                  <span className="text-slate-200 font-semibold">{rec.causal_paths.length}</span>
                </div>
              </div>

              {rec.confidence.refutation_suite && rec.confidence.refutation_suite.length > 0 && (
                <div className="grid grid-cols-1 md:grid-cols-3 gap-2 pt-1">
                  {rec.confidence.refutation_suite.map((ref) => (
                    <div
                      key={ref.name}
                      className="bg-[#111927] border border-[#1E293B] rounded px-2.5 py-2 flex flex-col justify-between"
                    >
                      <div className="flex items-center justify-between gap-1">
                        <span className="font-semibold text-slate-200 text-[10.5px]">{ref.name}</span>
                        <span
                          className={`px-1.5 py-0.5 rounded text-[9.5px] font-mono font-bold ${
                            ref.passed
                              ? 'bg-emerald-500/15 text-emerald-300'
                              : 'bg-amber-500/15 text-amber-300'
                          }`}
                        >
                          {ref.passed ? 'PASS' : 'WARN'}
                        </span>
                      </div>
                      <span className="text-[10px] text-slate-400 mt-0.5">{ref.method}</span>
                      <span className="text-[10px] font-mono text-cyan-300 mt-1">
                        val={ref.metric_value.toFixed(3)} ({ref.threshold_note})
                      </span>
                    </div>
                  ))}
                </div>
              )}

              {rec.causal_paths.length > 0 && (
                <div className="pt-1 flex flex-wrap gap-1.5">
                  {rec.causal_paths.map((p, idx) => (
                    <span
                      key={idx}
                      className="px-2 py-0.5 rounded bg-slate-800 text-slate-300 font-mono text-[10px] border border-slate-700"
                    >
                      {p.join(' → ')}
                    </span>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  )
}
