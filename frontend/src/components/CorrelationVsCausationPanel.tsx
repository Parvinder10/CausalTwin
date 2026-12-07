import React from 'react'
import { AlertTriangle, CheckCircle2, Compass, EyeOff, Sliders } from 'lucide-react'
import { CorrelationVsCausationItem } from '../types'

interface Props {
  items: CorrelationVsCausationItem[]
  selectedNode: string | null
  onSelectNode: (name: string | null) => void
}

const ROLE_BADGE: Record<
  CorrelationVsCausationItem['classification'],
  { label: string; cls: string; icon: React.ReactNode }
> = {
  true_root_lever: {
    label: 'Root Causal Lever',
    cls: 'bg-cyan-500/15 text-cyan-300 border-cyan-500/30',
    icon: <Sliders className="w-3 h-3" />,
  },
  causal_mediator: {
    label: 'Causal Mediator',
    cls: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
    icon: <CheckCircle2 className="w-3 h-3" />,
  },
  exogenous_driver: {
    label: 'External Driver',
    cls: 'bg-violet-500/15 text-violet-300 border-violet-500/30',
    icon: <Compass className="w-3 h-3" />,
  },
  downstream_symptom: {
    label: 'Correlated Symptom (Non-Causal)',
    cls: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
    icon: <EyeOff className="w-3 h-3" />,
  },
  spurious_confounded: {
    label: 'Spurious / Negligible Effect',
    cls: 'bg-slate-700/40 text-slate-300 border-slate-600/40',
    icon: <AlertTriangle className="w-3 h-3" />,
  },
  target: {
    label: 'Target',
    cls: 'bg-rose-500/20 text-rose-200 border-rose-500/40',
    icon: null,
  },
}

export const CorrelationVsCausationPanel: React.FC<Props> = ({
  items,
  selectedNode,
  onSelectNode,
}) => {
  return (
    <div className="bg-[#0F1623] border border-[#1E293B] rounded-xl flex flex-col overflow-hidden shadow-lg">
      <div className="px-4 py-3 border-b border-[#1E293B] bg-[#111927] flex items-center justify-between gap-2">
        <div>
          <h2 className="text-sm font-semibold text-slate-100">
            Correlation vs. Intervention Causality
          </h2>
          <p className="text-[11px] text-slate-400">
            Separating observational ML correlation (Pearson r & RF importance) from true{' '}
            <code className="text-cyan-300">do(X)</code> causal effect (1σ ATE)
          </p>
        </div>
      </div>

      <div className="divide-y divide-[#182234] max-h-[380px] overflow-y-auto">
        {items.map((item) => {
          const badge = ROLE_BADGE[item.classification]
          const corrPct = Math.min(100, Math.abs(item.pearson_corr) * 100)
          const atePct = Math.min(100, Math.abs(item.causal_ate_1sd) * 320)
          const isSelected = selectedNode === item.variable
          const isTrap =
            item.classification === 'downstream_symptom' && Math.abs(item.pearson_corr) > 0.35

          return (
            <div
              key={item.variable}
              onClick={() => onSelectNode(isSelected ? null : item.variable)}
              className={`px-4 py-3 transition cursor-pointer ${
                isSelected ? 'bg-cyan-500/10' : 'hover:bg-[#141D2E]'
              }`}
            >
              <div className="flex flex-wrap items-center justify-between gap-2 mb-1.5">
                <div className="flex items-center gap-2">
                  <span className="text-xs font-semibold text-slate-100">{item.label}</span>
                  <span
                    className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10px] font-medium border ${badge.cls}`}
                  >
                    {badge.icon}
                    {badge.label}
                  </span>
                </div>
                <div className="flex items-center gap-3 text-[11px] font-mono">
                  <span className="text-slate-400">
                    ML Imp: <strong className="text-slate-200">{(item.ml_importance * 100).toFixed(0)}%</strong>
                  </span>
                </div>
              </div>

              {/* Dual comparison bars */}
              <div className="grid grid-cols-2 gap-3 my-1.5">
                <div>
                  <div className="flex justify-between text-[10px] text-slate-400 mb-0.5">
                    <span>Observational Corr (r)</span>
                    <span className="font-mono text-slate-200">
                      {item.pearson_corr >= 0 ? '+' : ''}
                      {item.pearson_corr.toFixed(2)}
                    </span>
                  </div>
                  <div className="h-1.5 bg-slate-800 rounded-full overflow-hidden">
                    <div
                      className={`h-full rounded-full ${isTrap ? 'bg-rose-500' : 'bg-slate-400'}`}
                      style={{ width: `${corrPct}%` }}
                    />
                  </div>
                </div>

                <div>
                  <div className="flex justify-between text-[10px] text-slate-400 mb-0.5">
                    <span>True Causal Effect (do-ATE)</span>
                    <span
                      className={`font-mono font-semibold ${
                        Math.abs(item.causal_ate_1sd) >= 0.02 ? 'text-cyan-300' : 'text-slate-500'
                      }`}
                    >
                      {item.causal_ate_1sd >= 0 ? '+' : ''}
                      {(item.causal_ate_1sd * 100).toFixed(1)}%
                    </span>
                  </div>
                  <div className="h-1.5 bg-slate-800 rounded-full overflow-hidden">
                    <div
                      className={`h-full rounded-full ${
                        item.causal_ate_1sd < 0 ? 'bg-emerald-400' : 'bg-cyan-400'
                      }`}
                      style={{ width: `${atePct}%` }}
                    />
                  </div>
                </div>
              </div>

              <p className="text-[11px] text-slate-400 leading-relaxed">{item.explanation}</p>
            </div>
          )
        })}
      </div>
    </div>
  )
}
