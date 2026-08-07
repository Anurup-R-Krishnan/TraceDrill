export type FaultType =
  | 'tool_timeout'
  | 'malformed_tool_result'
  | 'retrieval_corruption'
  | 'retry_storm'
  | 'token_budget_breach'
  | 'downstream_500'

export interface ContractResult {
  name: string
  passed: boolean
  observed: string | number | boolean
  threshold: string | number | boolean
  explanation: string
}

export interface OperationResult {
  name: string
  result: string
  attempts: number
  duration_ms: number
  error_type?: string | null
  recovered: boolean
  details: Record<string, unknown>
}

export interface RunRecord {
  run_id: string
  scenario_id: string
  seed: number
  faults: Array<{ type: FaultType; target?: string; parameters: Record<string, unknown> }>
  policy_version: string
  provider_mode: string
  status: 'queued' | 'running' | 'completed' | 'failed'
  outcome?: 'completed' | 'failed' | null
  created_at: string
  duration_ms?: number | null
  trace_id?: string | null
  baseline_run_id?: string | null
  replay_of_run_id?: string | null
  operations: OperationResult[]
  contracts: ContractResult[]
  total_tokens: number
  evidence_score: number
  max_tool_attempts: number
  recovery_count: number
  summary: string
  signoz_trace_url?: string | null
  error?: string | null
}

export interface Comparison {
  left_run_id: string
  right_run_id: string
  duration_delta_ms: number | null
  token_delta: number
  attempt_delta: number
  violation_delta: number
  outcome_changed: boolean
  recovery_delta: number
  contract_changes: Array<{
    contract: string
    left_passed: boolean | null
    right_passed: boolean | null
    left_observed: unknown
    right_observed: unknown
  }>
}

export interface IncidentReport {
  run_id: string
  status: string
  probable_root_cause?: string | null
  summary: string
  evidence: Array<{
    signal: string
    query: string
    result_summary: string
    verified: boolean
    matched_identifiers: string[]
    web_url?: string | null
  }>
  limitations: string[]
  verified_signals: string[]
  created_at: string
}

export interface SigNozIntegration {
  status: 'ready' | 'degraded' | 'unavailable'
  mcp_liveness: boolean
  mcp_readiness: boolean
  protocol_version?: string | null
  server_info: Record<string, unknown>
  tools: string[]
  resources: string[]
  missing_core_tools: string[]
  missing_asset_tools: string[]
  message: string
}


export interface DemoStory {
  status: 'passed' | 'failed'
  checks: Record<string, boolean>
  baseline: RunRecord
  fault: RunRecord
  replay: RunRecord
  comparison: Comparison
  incident?: IncidentReport | null
  generated_at: string
}

export interface CertificationCase {
  fault: FaultType
  status: 'passed' | 'failed'
  detected: boolean
  recovered: boolean
  checks: Record<string, boolean>
  fault_run: RunRecord
  hardened_run: RunRecord
  comparison: Comparison
}

export interface CertificationReport {
  status: 'passed' | 'failed'
  baseline_passed: boolean
  baseline: RunRecord
  fault_policy: string
  hardened_policy: string
  cases: CertificationCase[]
  totals: {
    faults_tested: number
    faults_detected: number
    faults_recovered: number
    detection_rate: number
    recovery_rate: number
    average_duration_delta_ms: number
    total_contract_violations_before: number
    total_contract_violations_after: number
  }
  generated_at: string
}


export interface LiveSignalCheck {
  signal: string
  passed: boolean
  summary: string
  matched_identifiers: string[]
  query?: string | null
  web_url?: string | null
}

export interface LiveCertificationCase {
  fault: FaultType
  status: 'passed' | 'failed'
  fault_run_id: string
  hardened_run_id: string
  fault_trace_id?: string | null
  hardened_trace_id?: string | null
  checks: Record<string, boolean>
  signals: LiveSignalCheck[]
  limitations: string[]
}

export interface LiveCertificationReport {
  status: 'passed' | 'failed'
  local_certification_status: string
  protocol_version?: string | null
  server_version?: string | null
  checks: Record<string, boolean>
  metric_checks: Record<string, unknown>
  asset_checks: Record<string, unknown>
  cases: LiveCertificationCase[]
  totals: {
    faults_tested: number
    faults_grounded: number
    grounding_rate: number
    metrics_present: number
    dashboards_present: number
    alerts_present: number
  }
  limitations: string[]
  generated_at: string
}
