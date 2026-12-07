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
  getState: () => jsonRequest<TwinStatePayload>('/api/twin/state'),
  stepTwin: () =>
    jsonRequest<TwinStatePayload>('/api/twin/step', {
      method: 'POST',
    }),
  switchScenario: (scenario_id: string) =>
    jsonRequest<TwinStatePayload>('/api/twin/scenario', {
      method: 'POST',
      body: JSON.stringify({ scenario_id }),
    }),
  injectFault: (fault_type: string, magnitude = 1.2) =>
    jsonRequest<TwinStatePayload>('/api/twin/fault', {
      method: 'POST',
      body: JSON.stringify({ fault_type, magnitude }),
    }),
  resetTwin: () =>
    jsonRequest<TwinStatePayload>('/api/twin/reset', {
      method: 'POST',
    }),
  applyIntervention: (interventions: Record<string, number>) =>
    jsonRequest<TwinStatePayload>('/api/twin/intervene', {
      method: 'POST',
      body: JSON.stringify({ interventions }),
    }),
  runWhatIf: (interventions: Record<string, number>) =>
    jsonRequest<WhatIfResponse>('/api/twin/what-if', {
      method: 'POST',
      body: JSON.stringify({ interventions, use_current_state: true }),
    }),
  getPareto: () => jsonRequest<ParetoFrontierResponse>('/api/twin/pareto'),
  getCounterfactualTimeline: (interventions: Record<string, number>, lookback_ticks = 35) =>
    jsonRequest<CounterfactualTimelineResponse>('/api/twin/counterfactual-timeline', {
      method: 'POST',
      body: JSON.stringify({ interventions, lookback_ticks }),
    }),
  rediscover: () =>
    jsonRequest<TwinStatePayload>('/api/twin/rediscover', { method: 'POST' }),
  toggleStream: (action: 'pause' | 'resume') =>
    jsonRequest<TwinStatePayload>(`/api/twin/stream/${action}`, { method: 'POST' }),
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
