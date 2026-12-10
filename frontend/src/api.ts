export type Coverage = {
  discovered: string[]; visited: string[]; completed: number; attempted: number
  steps: number; failed_actions: number; recoveries: number; replay_steps: number
  scenarios: {title: string; status: string; viewport: string}[]
}

export type Finding = {
  id: string; title: string; status: string; severity: string; category: string; page: string
  actual: string; expected: string; oracle: string; steps: string[]; confidence: number
  screenshot?: string; viewport: string; browser: string; timestamp: string
  console: unknown[]; network: unknown[]; attempts: {result: string; screenshot?: string}[]
  regression?: {source: string; validation: string}
}

export type Report = {
  status: string; reason: string; summary?: string; duration_ms?: number
  coverage?: Coverage; findings?: Finding[]
}

export type Run = {
  id: string; status: string; created_at: string; finished_at?: string; report?: Report
  config: {url: string; objective: string; max_steps: number; mode: string; viewports: string[]}
}

export type QAEvent = {
  id: number; kind: string; timestamp: string
  detail: {
    status?: string; reason?: string; url?: string; goal?: string; viewport?: string
    screenshot?: string; title?: string; label?: string; tool?: string; model?: string
    step?: number; duration_ms?: number; wait_seconds?: number; ok?: boolean; error?: string; total_tokens?: number
    form_submission?: boolean; approval_id?: string; discovered?: string[]; visited?: string[]
  }
}

export type Metrics = {
  runs: Record<string, number>; bugs: Record<string, number>; severity: Record<string, number>
  avg_seconds: number | null
  model_usage: Record<string, {requests: number; tokens: number; errors: number}>
}

export type Evaluation = {
  available: boolean; generated_at?: string; scenario_count?: number
  approaches?: {name: string; status: string; inference: string; reason?: string
    metrics?: Record<string, number | null>}[]
}

async function request<T>(url: string, options?: RequestInit): Promise<T> {
  const response = await fetch(url, options)
  if (!response.ok) {
    const body = await response.json().catch(() => ({}))
    const fields = body.fields as { path: string }[] | undefined
    throw new Error((body.error || `Request failed (${response.status})`) +
      (fields?.length ? ` (${fields.map(field => field.path).join(', ')})` : ''))
  }
  return response.json() as Promise<T>
}

export const api = {
  runs: () => request<Run[]>('/api/runs?limit=100'),
  run: (id: string) => request<Run>(`/api/runs/${id}`),
  metrics: () => request<Metrics>('/api/metrics'),
  evaluation: () => request<Evaluation>('/api/evaluation'),
  health: () => request<{status: string}>('/health'),
  submit: (body: unknown) => request<Run>('/api/runs', {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body),
  }),
  cancel: (id: string) => request(`/api/runs/${id}/cancel`, {method: 'POST'}),
  approve: (id: string, approval_id: string, approved: boolean) =>
    request(`/api/runs/${id}/approval`, {
      method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({approval_id, approved}),
    }),
}

export const artifact = (id: string, image?: string) => `/api/runs/${id}/artifacts/${image}`
export const terminal = new Set(['completed', 'limited', 'cancelled', 'failed'])
export const pretty = (value: string) => value.replaceAll('_', ' ')
export const time = (value: string) => new Date(value).toLocaleTimeString([], {
  hour: '2-digit', minute: '2-digit', second: '2-digit',
})
export const date = (value: string) => new Date(value).toLocaleString([], {
  month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit',
})
export const duration = (ms?: number) => ms === undefined ? '—' : `${(ms / 1000).toFixed(1)}s`
