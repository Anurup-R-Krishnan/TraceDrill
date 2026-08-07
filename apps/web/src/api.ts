import type { CertificationReport, Comparison, DemoStory, FaultType, IncidentReport, LiveCertificationReport, RunRecord, SigNozIntegration } from './types'

const API_URL = import.meta.env.VITE_API_URL ?? 'http://localhost:8001'

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${API_URL}${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...(init?.headers ?? {}) },
  })
  if (!response.ok) {
    const body = await response.text()
    throw new Error(`${response.status}: ${body}`)
  }
  return response.json() as Promise<T>
}

export async function listRuns(): Promise<RunRecord[]> {
  return request<RunRecord[]>('/api/runs?limit=30')
}

export async function getRun(runId: string): Promise<RunRecord> {
  return request<RunRecord>(`/api/runs/${runId}`)
}

export async function createRun(fault: FaultType | 'none', policyVersion: string): Promise<string> {
  const accepted = await request<{ run_id: string }>('/api/runs', {
    method: 'POST',
    body: JSON.stringify({
      scenario_id: 'support_refund_01',
      seed: 42,
      faults: fault === 'none' ? [] : [{ type: fault }],
      policy_version: policyVersion,
      provider_mode: 'scripted',
      idempotency_key: crypto.randomUUID(),
    }),
  })
  return accepted.run_id
}

export async function replayRun(runId: string, policyVersion = 'v3'): Promise<string> {
  const accepted = await request<{ run_id: string }>(`/api/runs/${runId}/replay`, {
    method: 'POST',
    body: JSON.stringify({ policy_version: policyVersion, idempotency_key: crypto.randomUUID() }),
  })
  return accepted.run_id
}

export async function compareRuns(left: string, right: string): Promise<Comparison> {
  return request<Comparison>(`/api/comparisons?left=${encodeURIComponent(left)}&right=${encodeURIComponent(right)}`)
}

export async function investigateRun(runId: string): Promise<IncidentReport> {
  return request<IncidentReport>(`/api/runs/${runId}/investigate`, { method: 'POST' })
}

export async function resetDemo(): Promise<void> {
  await request('/api/demo/reset', { method: 'POST' })
}

export async function getSigNozIntegration(): Promise<SigNozIntegration> {
  return request<SigNozIntegration>('/api/integrations/signoz')
}

export function runExportUrl(runId: string, format: 'json' | 'junit' | 'sarif'): string {
  return `${API_URL}/api/runs/${encodeURIComponent(runId)}/export?format=${format}`
}


export async function runDemoStory(fault: FaultType, investigate: boolean): Promise<DemoStory> {
  return request<DemoStory>('/api/demo/story', {
    method: 'POST',
    body: JSON.stringify({
      fault,
      seed: 42,
      fault_policy: 'v1',
      fixed_policy: 'v3',
      investigate,
    }),
  })
}


export async function runCertification(): Promise<CertificationReport> {
  return request<CertificationReport>('/api/certification', {
    method: 'POST',
    body: JSON.stringify({ seed: 42, fault_policy: 'v1', hardened_policy: 'v3' }),
  })
}


export async function runLiveCertification(): Promise<LiveCertificationReport> {
  return request<LiveCertificationReport>('/api/certification/live', {
    method: 'POST',
    body: JSON.stringify({
      seed: 42,
      fault_policy: 'v1',
      hardened_policy: 'v3',
      require_alert_history: false,
      ingestion_wait_seconds: 5,
    }),
  })
}
