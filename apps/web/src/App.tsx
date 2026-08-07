import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  compareRuns,
  createRun,
  getRun,
  getSigNozIntegration,
  investigateRun,
  listRuns,
  replayRun,
  resetDemo,
  runCertification,
  runLiveCertification,
  runDemoStory,
  runExportUrl,
} from './api'
import type { CertificationReport, Comparison, DemoStory, FaultType, IncidentReport, LiveCertificationReport, RunRecord, SigNozIntegration } from './types'

const signozUrl = import.meta.env.VITE_SIGNOZ_URL ?? 'http://localhost:8080'

const FAULTS: Array<{ value: FaultType | 'none'; label: string; description: string }> = [
  { value: 'none', label: 'Healthy baseline', description: 'Normal deterministic workflow' },
  { value: 'tool_timeout', label: 'Tool timeout', description: 'Customer lookup exceeds 200 ms' },
  { value: 'retry_storm', label: 'Retry storm', description: 'Customer tool fails repeatedly' },
  { value: 'malformed_tool_result', label: 'Malformed result', description: 'Refund tool violates its schema' },
  { value: 'retrieval_corruption', label: 'Retrieval corruption', description: 'Irrelevant policy evidence is returned' },
  { value: 'token_budget_breach', label: 'Token budget breach', description: 'Scripted usage exceeds the contract' },
  { value: 'downstream_500', label: 'Downstream 500', description: 'Notification service fails' },
]

function isTerminal(run: RunRecord): boolean {
  return run.status === 'completed' || run.status === 'failed'
}

async function waitForRun(runId: string): Promise<RunRecord> {
  for (let attempt = 0; attempt < 80; attempt += 1) {
    const run = await getRun(runId)
    if (isTerminal(run)) return run
    await new Promise((resolve) => window.setTimeout(resolve, 250))
  }
  throw new Error('Run did not finish inside the UI polling window.')
}

function formatDuration(value?: number | null): string {
  if (value == null) return '—'
  return `${Math.round(value)} ms`
}

function formatDelta(value: number | null, suffix = ''): string {
  if (value == null) return '—'
  const sign = value > 0 ? '+' : ''
  return `${sign}${Math.round(value)}${suffix}`
}

function StatusPill({ run }: { run: RunRecord }) {
  const status = run.outcome ?? run.status
  return <span className={`pill pill-${status}`}>{status}</span>
}

function MetricCard({ label, value, detail }: { label: string; value: string; detail: string }) {
  return (
    <article className="metric-card">
      <span>{label}</span>
      <strong>{value}</strong>
      <small>{detail}</small>
    </article>
  )
}

export default function App() {
  const [fault, setFault] = useState<FaultType | 'none'>('tool_timeout')
  const [policy, setPolicy] = useState('v1')
  const [runs, setRuns] = useState<RunRecord[]>([])
  const [selected, setSelected] = useState<RunRecord | null>(null)
  const [comparison, setComparison] = useState<Comparison | null>(null)
  const [report, setReport] = useState<IncidentReport | null>(null)
  const [busy, setBusy] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [integration, setIntegration] = useState<SigNozIntegration | null>(null)
  const [judgeStory, setJudgeStory] = useState<DemoStory | null>(null)
  const [certification, setCertification] = useState<CertificationReport | null>(null)
  const [liveCertification, setLiveCertification] = useState<LiveCertificationReport | null>(null)

  const refresh = useCallback(async () => {
    const latest = await listRuns()
    setRuns(latest)
    if (selected) {
      const refreshed = latest.find((run) => run.run_id === selected.run_id)
      if (refreshed) setSelected(refreshed)
    }
  }, [selected])

  useEffect(() => {
    listRuns().then(setRuns).catch(() => undefined)
    getSigNozIntegration().then(setIntegration).catch(() => undefined)
  }, [])

  const violatedContracts = useMemo(
    () => selected?.contracts.filter((contract) => !contract.passed).length ?? 0,
    [selected],
  )

  async function handleJudgeStory() {
    setBusy('Running complete judge story')
    setError(null)
    setReport(null)
    setComparison(null)
    try {
      const storyFault = fault === 'none' ? 'tool_timeout' : fault
      const story = await runDemoStory(storyFault, Boolean(integration?.mcp_readiness))
      setJudgeStory(story)
      setSelected(story.replay)
      setComparison(story.comparison)
      setReport(story.incident ?? null)
      await refresh()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to run judge story')
    } finally {
      setBusy(null)
    }
  }

  async function handleRun() {
    setBusy('Running drill')
    setError(null)
    setComparison(null)
    setReport(null)
    try {
      const runId = await createRun(fault, policy)
      const run = await waitForRun(runId)
      setSelected(run)
      await refresh()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to run drill')
    } finally {
      setBusy(null)
    }
  }

  async function handleReplay() {
    if (!selected) return
    setBusy('Replaying with hardened policy v3')
    setError(null)
    try {
      const original = selected
      const replayId = await replayRun(original.run_id, 'v3')
      const replay = await waitForRun(replayId)
      const result = await compareRuns(original.run_id, replay.run_id)
      setSelected(replay)
      setComparison(result)
      await refresh()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Unable to replay run')
    } finally {
      setBusy(null)
    }
  }

  async function handleInvestigate() {
    if (!selected) return
    setBusy('Querying SigNoz MCP')
    setError(null)
    try {
      setReport(await investigateRun(selected.run_id))
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Investigation failed')
    } finally {
      setBusy(null)
    }
  }

  async function handleCertification() {
    setBusy('Running six-fault certification')
    setError(null)
    try {
      const result = await runCertification()
      setCertification(result)
      await refresh()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Certification failed')
    } finally {
      setBusy(null)
    }
  }


  async function handleLiveCertification() {
    setBusy('Certifying live SigNoz evidence')
    setError(null)
    try {
      const result = await runLiveCertification()
      setLiveCertification(result)
      await refresh()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Live SigNoz certification failed')
    } finally {
      setBusy(null)
    }
  }

  async function handleReset() {
    setBusy('Resetting demo')
    setError(null)
    try {
      await resetDemo()
      setRuns([])
      setSelected(null)
      setComparison(null)
      setReport(null)
      setJudgeStory(null)
      setCertification(null)
      setLiveCertification(null)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Reset failed')
    } finally {
      setBusy(null)
    }
  }

  return (
    <div className="shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark">TD</div>
          <div>
            <strong>TraceDrill</strong>
            <span>Agent reliability workbench</span>
          </div>
        </div>
        <nav>
          <a href={`${signozUrl}`} target="_blank" rel="noreferrer">Open SigNoz</a>
          <a href="http://localhost:8001/docs" target="_blank" rel="noreferrer">API</a>
          <button className="text-button" onClick={handleReset} disabled={Boolean(busy)}>Reset demo</button>
        </nav>
      </header>

      <main>
        <section className="hero">
          <div>
            <span className="eyebrow">AI & Agent Observability</span>
            <h1>Break the agent on purpose.<br />Prove the fix with telemetry.</h1>
            <p>
              Run a healthy baseline, inject a deterministic failure, inspect correlated OpenTelemetry
              evidence in SigNoz, then replay the same seed under a safer policy.
            </p>
          </div>
          <div className="hero-flow" aria-label="TraceDrill workflow">
            <span>Baseline</span><i>→</i><span>Fault</span><i>→</i><span>Alert</span><i>→</i><span>Replay</span>
          </div>
        </section>

        {error && <div className="error-banner"><strong>Action failed.</strong> {error}</div>}

        <section className={`integration-strip integration-${integration?.status ?? 'unavailable'}`}>
          <div>
            <strong>SigNoz integration</strong>
            <span>{integration?.message ?? 'Checking MCP readiness and tool catalog…'}</span>
          </div>
          <div className="integration-meta">
            <span>MCP {integration?.mcp_readiness ? 'ready' : 'not ready'}</span>
            <span>Protocol {integration?.protocol_version ?? 'unknown'}</span>
            <span>{integration?.tools.length ?? 0} tools discovered</span>
          </div>
        </section>

        <section className="judge-launch card">
          <div>
            <span className="eyebrow">One-click judge path</span>
            <h2>Healthy baseline → timeout incident → recovered replay</h2>
            <p>Runs all three stages with seed 42. MCP investigation is included only when the live SigNoz server reports ready.</p>
          </div>
          <button className="primary-button" onClick={handleJudgeStory} disabled={Boolean(busy)}>
            {busy === 'Running complete judge story' ? busy : 'Run complete judge story'}
          </button>
        </section>

        {judgeStory && (
          <section className="story-strip card">
            <div className="story-stage"><span>Baseline</span><strong>{judgeStory.baseline.outcome}</strong><small>{formatDuration(judgeStory.baseline.duration_ms)} · 0 expected violations</small></div>
            <i>→</i>
            <div className="story-stage story-fault"><span>Injected fault</span><strong>{judgeStory.fault.outcome}</strong><small>{judgeStory.fault.max_tool_attempts} attempts · {judgeStory.fault.contracts.filter((item) => !item.passed).length} violations</small></div>
            <i>→</i>
            <div className="story-stage story-replay"><span>Hardened v3 replay</span><strong>{judgeStory.replay.outcome}</strong><small>{judgeStory.replay.recovery_count} fallback · {judgeStory.replay.contracts.filter((item) => !item.passed).length} violations</small></div>
            <div className={`story-verification ${judgeStory.incident?.status === 'completed' ? 'verified' : 'pending'}`}>
              SigNoz {judgeStory.incident?.status === 'completed' ? 'evidence verified' : 'verification pending'}
            </div>
          </section>
        )}


        <section className="certification-launch card">
          <div>
            <span className="eyebrow">Release-readiness certification</span>
            <h2>Run all six deterministic fault profiles</h2>
            <p>Policy v1 must detect each injected fault. Hardened policy v3 must replay the identical seed with no remaining contract violations.</p>
          </div>
          <button className="secondary-button" onClick={handleCertification} disabled={Boolean(busy)}>
            {busy === 'Running six-fault certification' ? busy : 'Run full certification'}
          </button>
        </section>

        {certification && (
          <section className="certification card">
            <div className="section-heading">
              <div><span className="step">C</span><h2>Fault certification matrix</h2></div>
              <span className={`pill pill-${certification.status === 'passed' ? 'completed' : 'failed'}`}>{certification.status}</span>
            </div>
            <div className="comparison-grid">
              <MetricCard label="Detection rate" value={`${Math.round(certification.totals.detection_rate * 100)}%`} detail={`${certification.totals.faults_detected}/${certification.totals.faults_tested} faults`} />
              <MetricCard label="Recovery rate" value={`${Math.round(certification.totals.recovery_rate * 100)}%`} detail={`Policy ${certification.hardened_policy}`} />
              <MetricCard label="Violations before" value={String(certification.totals.total_contract_violations_before)} detail={`Policy ${certification.fault_policy}`} />
              <MetricCard label="Violations after" value={String(certification.totals.total_contract_violations_after)} detail="Must remain zero" />
            </div>
            <div className="certification-table">
              <div className="certification-header"><span>Fault</span><span>Detected</span><span>Recovered</span><span>Fallback</span><span>Violation delta</span></div>
              {certification.cases.map((item) => (
                <div className="certification-row" key={item.fault}>
                  <strong>{item.fault.replaceAll('_', ' ')}</strong>
                  <span className={item.detected ? 'good' : 'bad'}>{item.detected ? 'PASS' : 'FAIL'}</span>
                  <span className={item.recovered ? 'good' : 'bad'}>{item.recovered ? 'PASS' : 'FAIL'}</span>
                  <span>{item.hardened_run.operations.find((operation) => operation.recovered)?.details.recovery?.toString() ?? '—'}</span>
                  <span>{formatDelta(item.comparison.violation_delta)}</span>
                </div>
              ))}
            </div>
          </section>
        )}


        <section className="certification-launch card">
          <div>
            <span className="eyebrow">Live release evidence</span>
            <h2>Prove every fault and recovery inside SigNoz</h2>
            <p>Exports the six-fault suite through OTLP, verifies matching traces and logs, audits metric labels, and confirms the required dashboards and alerts.</p>
          </div>
          <button className="primary-button" onClick={handleLiveCertification} disabled={Boolean(busy) || !integration?.mcp_readiness}>
            {busy === 'Certifying live SigNoz evidence' ? busy : 'Run live SigNoz certification'}
          </button>
        </section>

        {liveCertification && (
          <section className="certification card">
            <div className="section-heading">
              <div><span className="step">L</span><h2>Live observability certification</h2></div>
              <span className={`pill pill-${liveCertification.status === 'passed' ? 'completed' : 'failed'}`}>{liveCertification.status}</span>
            </div>
            <div className="comparison-grid">
              <MetricCard label="Grounding rate" value={`${Math.round(liveCertification.totals.grounding_rate * 100)}%`} detail={`${liveCertification.totals.faults_grounded}/${liveCertification.totals.faults_tested} faults`} />
              <MetricCard label="Metrics" value={String(liveCertification.totals.metrics_present)} detail="Cardinality audited" />
              <MetricCard label="Dashboards" value={String(liveCertification.totals.dashboards_present)} detail="Required assets" />
              <MetricCard label="Alerts" value={String(liveCertification.totals.alerts_present)} detail={`MCP ${liveCertification.protocol_version ?? 'unknown'}`} />
            </div>
            <div className="certification-table">
              <div className="certification-header"><span>Fault</span><span>Fault trace</span><span>Fault logs</span><span>Recovery trace</span><span>Recovery logs</span></div>
              {liveCertification.cases.map((item) => (
                <div className="certification-row" key={item.fault}>
                  <strong>{item.fault.replaceAll('_', ' ')}</strong>
                  <span className={item.checks.fault_trace_verified ? 'good' : 'bad'}>{item.checks.fault_trace_verified ? 'PASS' : 'FAIL'}</span>
                  <span className={item.checks.fault_logs_verified ? 'good' : 'bad'}>{item.checks.fault_logs_verified ? 'PASS' : 'FAIL'}</span>
                  <span className={item.checks.hardened_trace_verified ? 'good' : 'bad'}>{item.checks.hardened_trace_verified ? 'PASS' : 'FAIL'}</span>
                  <span className={item.checks.hardened_logs_verified ? 'good' : 'bad'}>{item.checks.hardened_logs_verified ? 'PASS' : 'FAIL'}</span>
                </div>
              ))}
            </div>
          </section>
        )}

        <section className="workspace-grid">
          <aside className="control-panel card">
            <div className="section-heading">
              <div><span className="step">01</span><h2>Configure drill</h2></div>
              <span className="fixed-seed">Seed 42</span>
            </div>

            <label>
              Failure profile
              <select value={fault} onChange={(event) => setFault(event.target.value as FaultType | 'none')}>
                {FAULTS.map((item) => <option key={item.value} value={item.value}>{item.label}</option>)}
              </select>
            </label>
            <p className="field-help">{FAULTS.find((item) => item.value === fault)?.description}</p>

            <label>
              Reliability policy
              <select value={policy} onChange={(event) => setPolicy(event.target.value)}>
                <option value="v1">v1 · 3 retries, no fallback</option>
                <option value="v2">v2 · 1 attempt, customer fallback</option>
                <option value="v3">v3 · hardened recovery controls</option>
              </select>
            </label>

            <div className="contract-preview">
              <strong>Contracts evaluated</strong>
              <span>Completion</span><span>Attempts ≤ 2</span><span>Latency ≤ 450 ms</span>
              <span>Tokens ≤ 1,500</span><span>Evidence ≥ 0.70</span><span>No unhandled errors</span>
            </div>

            <button className="secondary-button full-width" onClick={handleRun} disabled={Boolean(busy)}>
              {busy ?? 'Run only this drill'}
            </button>
            <small className="safe-note">Synthetic data only. No prompt or customer content is exported.</small>
          </aside>

          <section className="results card">
            <div className="section-heading">
              <div><span className="step">02</span><h2>Run evidence</h2></div>
              {selected && <StatusPill run={selected} />}
            </div>

            {!selected ? (
              <div className="empty-state">
                <div className="trace-glyph"><span /><span /><span /><span /></div>
                <h3>No drill selected</h3>
                <p>Run the timeout profile first. It creates the strongest break → detect → replay story.</p>
              </div>
            ) : (
              <>
                <div className="run-heading">
                  <div>
                    <span className="mono">{selected.run_id}</span>
                    <h3>{selected.summary}</h3>
                  </div>
                  <div className="run-actions">
                    {selected.signoz_trace_url && (
                      <a className="secondary-button" href={selected.signoz_trace_url} target="_blank" rel="noreferrer">View trace</a>
                    )}
                    <a className="secondary-button" href={runExportUrl(selected.run_id, 'json')}>Export JSON</a>
                    <a className="secondary-button" href={runExportUrl(selected.run_id, 'junit')}>JUnit</a>
                    <a className="secondary-button" href={runExportUrl(selected.run_id, 'sarif')}>SARIF</a>
                    <button className="secondary-button" onClick={handleInvestigate} disabled={Boolean(busy)}>Investigate via MCP</button>
                    <button className="primary-button compact" onClick={handleReplay} disabled={Boolean(busy)}>Replay with v3</button>
                  </div>
                </div>

                <div className="metrics-grid">
                  <MetricCard label="Duration" value={formatDuration(selected.duration_ms)} detail="End-to-end workflow" />
                  <MetricCard label="Max attempts" value={String(selected.max_tool_attempts)} detail={`Policy ${selected.policy_version}`} />
                  <MetricCard label="Violations" value={String(violatedContracts)} detail={`${selected.contracts.length} contracts`} />
                  <MetricCard label="Evidence" value={selected.evidence_score.toFixed(2)} detail="Synthetic retrieval score" />
                  <MetricCard label="Tokens" value={selected.total_tokens.toLocaleString()} detail="Scripted model usage" />
                  <MetricCard label="Recoveries" value={String(selected.recovery_count)} detail="Fallback actions" />
                </div>

                <div className="split-table">
                  <div>
                    <h3>Reliability contracts</h3>
                    <div className="table-list">
                      {selected.contracts.map((contract) => (
                        <div className="table-row" key={contract.name}>
                          <span className={contract.passed ? 'check pass' : 'check fail'}>{contract.passed ? '✓' : '!'}</span>
                          <div><strong>{contract.name.replaceAll('_', ' ')}</strong><small>{String(contract.observed)} / {String(contract.threshold)}</small></div>
                        </div>
                      ))}
                    </div>
                  </div>
                  <div>
                    <h3>Operation timeline</h3>
                    <div className="table-list timeline">
                      {selected.operations.map((operation) => (
                        <div className="table-row" key={`${operation.name}-${operation.attempts}`}>
                          <span className={`dot ${operation.result === 'failed' ? 'dot-fail' : operation.recovered ? 'dot-recover' : ''}`} />
                          <div><strong>{operation.name.replaceAll('_', ' ')}</strong><small>{operation.result} · {operation.attempts} attempt(s) · {formatDuration(operation.duration_ms)}</small></div>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              </>
            )}
          </section>
        </section>

        {comparison && (
          <section className="comparison card">
            <div className="section-heading"><div><span className="step">03</span><h2>Replay proof</h2></div><span className="pill pill-completed">before → after</span></div>
            <div className="comparison-grid">
              <MetricCard label="Latency change" value={formatDelta(comparison.duration_delta_ms, ' ms')} detail="Negative is better" />
              <MetricCard label="Attempt change" value={formatDelta(comparison.attempt_delta)} detail="Retry amplification" />
              <MetricCard label="Violation change" value={formatDelta(comparison.violation_delta)} detail="Contracts recovered" />
              <MetricCard label="Recovery change" value={formatDelta(comparison.recovery_delta)} detail="Fallback applied" />
            </div>
            <div className="contract-diff">
              {comparison.contract_changes.map((change) => (
                <div key={change.contract}>
                  <span>{change.contract.replaceAll('_', ' ')}</span>
                  <strong className={change.left_passed ? 'good' : 'bad'}>{change.left_passed ? 'PASS' : 'FAIL'}</strong>
                  <i>→</i>
                  <strong className={change.right_passed ? 'good' : 'bad'}>{change.right_passed ? 'PASS' : 'FAIL'}</strong>
                </div>
              ))}
            </div>
          </section>
        )}

        {report && (
          <section className="report card">
            <div className="section-heading"><div><span className="step">04</span><h2>SigNoz MCP investigation</h2></div><span className={`pill pill-${report.status === 'completed' ? 'completed' : 'failed'}`}>{report.status}</span></div>
            <h3>{report.probable_root_cause ?? 'No root cause proven'}</h3>
            <p>{report.summary}</p>
            <div className="evidence-grid">
              {report.evidence.map((item) => (
                <article key={`${item.signal}-${item.query}`} className={item.verified ? 'evidence-verified' : 'evidence-unverified'}>
                  <span>{item.signal} · {item.verified ? 'verified' : 'unverified'}</span>
                  <strong>{item.result_summary}</strong>
                  <code>{item.query}</code>
                  {item.web_url && <a href={item.web_url} target="_blank" rel="noreferrer">Open evidence in SigNoz</a>}
                </article>
              ))}
            </div>
            {report.limitations.length > 0 && <small>Limitations: {report.limitations.join(' · ')}</small>}
          </section>
        )}

        <section className="history card">
          <div className="section-heading"><div><span className="step">05</span><h2>Recent drills</h2></div><button className="text-button" onClick={() => refresh()} disabled={Boolean(busy)}>Refresh</button></div>
          {runs.length === 0 ? <p className="muted">No persisted runs yet.</p> : (
            <div className="history-table">
              <div className="history-header"><span>Run</span><span>Fault</span><span>Policy</span><span>Outcome</span><span>Duration</span><span>Violations</span></div>
              {runs.map((run) => (
                <button key={run.run_id} className="history-row" onClick={() => { setSelected(run); setComparison(null); setReport(null) }}>
                  <span className="mono">{run.run_id.slice(0, 12)}…</span>
                  <span>{run.faults[0]?.type ?? 'healthy'}</span>
                  <span>{run.policy_version}</span>
                  <span><StatusPill run={run} /></span>
                  <span>{formatDuration(run.duration_ms)}</span>
                  <span>{run.contracts.filter((item) => !item.passed).length}</span>
                </button>
              ))}
            </div>
          )}
        </section>
      </main>

      <footer>
        <span>TraceDrill 0.6.0</span>
        <span>OpenTelemetry · SigNoz · deterministic synthetic workload</span>
      </footer>
    </div>
  )
}
