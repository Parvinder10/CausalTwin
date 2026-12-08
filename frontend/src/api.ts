import {
  CounterfactualTimelineResponse,
  ParetoFrontierResponse,
  ScenarioSummary,
  TwinStatePayload,
  WhatIfResponse,
} from './types'

async function jsonRequest<T>(url: string, options?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    headers: { 'Content-Type': 'application/json', ...(options?.headers || {}) },
    ...options,
  })
  if (!res.ok) {
    const errText = await res.text()
    throw new Error(errText || `HTTP ${res.status}`)
  }
  return res.json() as Promise<T>
}

export const api = {
  getScenarios: () => jsonRequest<ScenarioSummary[]>('/api/scenarios'),
  getState: (scenario_id?: string) =>
    jsonRequest<TwinStatePayload>(
      scenario_id ? `/api/twin/state?scenario_id=${encodeURIComponent(scenario_id)}` : '/api/twin/state'
    ),
  stepTwin: (scenario_id?: string) =>
    jsonRequest<TwinStatePayload>('/api/twin/step', {
      method: 'POST',
      body: JSON.stringify({ scenario_id }),
    }),
  switchScenario: (scenario_id: string) =>
    jsonRequest<TwinStatePayload>('/api/twin/scenario', {
      method: 'POST',
      body: JSON.stringify({ scenario_id }),
    }),
  injectFault: (fault_type: string, magnitude = 1.2, scenario_id?: string) =>
    jsonRequest<TwinStatePayload>('/api/twin/fault', {
      method: 'POST',
      body: JSON.stringify({ fault_type, magnitude, scenario_id }),
    }),
  resetTwin: (scenario_id?: string) =>
    jsonRequest<TwinStatePayload>('/api/twin/reset', {
      method: 'POST',
      body: JSON.stringify({ scenario_id }),
    }),
  applyIntervention: (interventions: Record<string, number>, scenario_id?: string) =>
    jsonRequest<TwinStatePayload>('/api/twin/intervene', {
      method: 'POST',
      body: JSON.stringify({ interventions, scenario_id }),
    }),
  runWhatIf: (interventions: Record<string, number>, scenario_id?: string) =>
    jsonRequest<WhatIfResponse>('/api/twin/what-if', {
      method: 'POST',
      body: JSON.stringify({ interventions, use_current_state: true, scenario_id }),
    }),
  getPareto: (scenario_id?: string) =>
    jsonRequest<ParetoFrontierResponse>(
      scenario_id ? `/api/twin/pareto?scenario_id=${encodeURIComponent(scenario_id)}` : '/api/twin/pareto'
    ),
  getCounterfactualTimeline: (
    interventions: Record<string, number>,
    lookback_ticks = 35,
    scenario_id?: string
  ) =>
    jsonRequest<CounterfactualTimelineResponse>('/api/twin/counterfactual-timeline', {
      method: 'POST',
      body: JSON.stringify({ interventions, lookback_ticks, scenario_id }),
    }),
  rediscover: (scenario_id?: string) =>
    jsonRequest<TwinStatePayload>('/api/twin/rediscover', {
      method: 'POST',
      body: JSON.stringify({ scenario_id }),
    }),
  toggleStream: (action: 'pause' | 'resume', scenario_id?: string) =>
    jsonRequest<TwinStatePayload>(`/api/twin/stream/${action}`, {
      method: 'POST',
      body: JSON.stringify({ scenario_id }),
    }),
  uploadCsv: async (file: File, targetColumn?: string, controllableColumns?: string) => {
    const form = new FormData()
    form.append('file', file)
    if (targetColumn) form.append('target_column', targetColumn)
    if (controllableColumns) form.append('controllable_columns', controllableColumns)
    const res = await fetch('/api/twin/upload-csv', { method: 'POST', body: form })
    if (!res.ok) {
      throw new Error(await res.text())
    }
    return res.json()
  },
}
