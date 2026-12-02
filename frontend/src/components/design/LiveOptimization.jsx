import { useEffect, useState } from 'react'
import { api } from '../../api/client'
import { ACTIVE, LIMITS, VARIABLES, RUN_STORAGE_KEY, restoreRun, validateOptimizationResult, optimizationReport } from '../../api/optimization.mjs'
import { SF } from './tokens'
import { PanelDivider } from './HolographicPanel'
import { qualificationLabel, OPTIMIZATION_CLOSED_REASON } from '../../api/qualification.mjs'
import { WorkflowStatus } from './WorkflowControls'

const labels = { camber_pct: 'Camber (%)', camber_pos_pct: 'Camber position (%)', thickness_pct: 'Thickness (%)', aoa_deg: 'Incidence (°)' }
const inputStyle = { minWidth: 0, width: '100%', boxSizing: 'border-box', background: SF.bg, border: `1px solid ${SF.border}`, borderRadius: 4, padding: '5px', color: SF.textPrimary, font: 'inherit' }
const buttonStyle = { padding: '7px 10px', borderRadius: 999, background: SF.cyanGhost, border: `1px solid ${SF.border}`, color: SF.cyan, font: 'inherit', cursor: 'pointer' }
function download(name, text, type) {
  const url = URL.createObjectURL(new Blob([text], { type }))
  const link = document.createElement('a'); link.href = url; link.download = name; link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export default function LiveOptimization({ caseDefinition, params, workflow, workflowState, onVerify }) {
  const [bounds, setBounds] = useState(() => Object.fromEntries(VARIABLES.map(key => [key, [...LIMITS[key]]])))
  const [budget, setBudget] = useState(80)
  const [seed, setSeed] = useState(17)
  const [runId, setRunId] = useState(() => { try { return restoreRun(localStorage) } catch { return null } })
  const [savedJob, setJob] = useState(null)
  const [historicalResult, setResult] = useState(null)
  const slot = workflowState.optimization
  const job = slot.job || savedJob
  const result = slot.data || historicalResult
  const [selectedId, setSelectedId] = useState('')
  const [error, setError] = useState('')
  const [cancelling, setCancelling] = useState(false)
  const [notice, setNotice] = useState('')
  const [now, setNow] = useState(Date.now())
  const [retry, setRetry] = useState(0)
  const busy = slot.status === 'running'
  useEffect(() => {
    if (slot.data) setSelectedId(slot.data.candidates[0]?.id ?? '')
    if (slot.job?.run_id) {
      try { localStorage.setItem(RUN_STORAGE_KEY, JSON.stringify({ run_id: slot.job.run_id })) } catch { /* Optional storage. */ }
    }
  }, [slot.data, slot.job?.run_id])

  useEffect(() => {
    if (!runId) return
    let stopped = false, timer
    async function poll() {
      try {
        const next = await api.getJob(runId)
        if (stopped) return
        if (next.run_id !== runId) throw new Error('Job identity mismatch.')
        setJob(next)
        if (next.status === 'succeeded') {
          const checked = validateOptimizationResult(next)
          setResult(checked); setSelectedId(checked.candidates[0]?.id ?? ''); setError('')
        } else {
          setResult(null); setSelectedId(''); setNotice('')
          if (ACTIVE.includes(next.status)) {
            setError(''); timer = setTimeout(poll, 1500)
          } else setError(next.error || `Run ${next.status}.`)
        }
      } catch (e) {
        if (stopped) return
        setResult(null); setSelectedId(''); setNotice('')
        if (e.status === 404) {
          setRunId(null); setJob(null)
          try { localStorage.removeItem(RUN_STORAGE_KEY) } catch { /* Storage is optional. */ }
          setError('Saved run is no longer available. You can start a new optimization.')
        } else setError(`${e.message} Use Refresh run to retry.`)
      }
    }
    poll()
    return () => { stopped = true; clearTimeout(timer) }
  }, [runId, retry])
  useEffect(() => {
    if (!busy) return
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [busy])

  function submit(event) {
    event.preventDefault()
    setError('')
    setResult(null)
    setRunId(null)
    workflow.optimize(bounds, Number(budget), Number(seed))
  }
  async function cancel() {
    setCancelling(true)
    try { await workflow.cancel() } catch (e) { setError(e.message) }
    finally { setCancelling(false) }
  }
  async function exportRun() {
    try {
      validateOptimizationResult(job)
      const evidence = JSON.stringify(job, null, 2)
      const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(evidence))
      const sha256 = [...new Uint8Array(digest)].map(value => value.toString(16).padStart(2, '0')).join('')
      download(`wingopt-${job.run_id}.json`, JSON.stringify({ format: 'wingopt-optimization-export-v1', sha256, hash_scope: 'UTF-8 evidence_json string', evidence_json: evidence, run: job }, null, 2), 'application/json')
    } catch (e) { setError(e.message) }
  }
  const candidate = result?.candidates.find(item => item.id === selectedId)
  const baseline = result?.baseline
  const elapsed = job?.created_at ? Math.max(0, ((ACTIVE.includes(job.status) ? now / 1000 : job.updated_at) - job.created_at)) : 0
  return <section style={{ fontFamily: SF.fontMono, fontSize: 9, color: SF.textSub, lineHeight: 1.6 }} aria-label="Live optimization">
    <div style={{ color: SF.cyan, letterSpacing: '0.1em' }}>FIND IMPROVEMENTS · L0 ESTIMATE</div>
    <p>Compare incidence from −6° to −4° for your current section and seven NACA sections within your bounds. Find lower drag while retaining nominal downforce, then check all nine conditions.</p>
    <p>Fixed: chord 0.25 m · span 1.60 m · area 0.40 m² · speed 41.67 m/s. No flap, ground effect or vehicle coupling. Unvalidated model; predicted gains are not proven physical improvements.</p>
    <p role="status" style={{ color: SF.amber }}>Exploratory model-relative search only. Trusted aerodynamic optimization remains unavailable.</p>
    <WorkflowStatus slot={slot} />
    <form onSubmit={submit}>
      <fieldset disabled={busy || !caseDefinition} style={{ padding: 0, margin: 0, border: 0 }}>
        <div style={{ display: 'grid', gridTemplateColumns: '1.5fr 1fr 1fr', gap: 5, alignItems: 'center' }}>
          <span>SEARCH BOUNDS</span><span>MIN</span><span>MAX</span>
          {VARIABLES.map(key => <div key={key} style={{ display: 'contents' }}>
            <span>{labels[key]}</span>
            {[0, 1].map(index => <input key={index} aria-label={`${labels[key]} ${index ? 'maximum' : 'minimum'}`} type="number" required step="any" min={caseDefinition?.bounds?.[key]?.min ?? LIMITS[key][0]} max={caseDefinition?.bounds?.[key]?.max ?? LIMITS[key][1]} value={bounds[key][index]} style={inputStyle} onChange={e => setBounds(current => ({ ...current, [key]: current[key].map((value, i) => i === index ? (e.target.value === '' ? '' : Number(e.target.value)) : value) }))} />)}
          </div>)}
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8, marginTop: 8 }}>
          <label>Evaluation budget (80–400)<input type="number" min="80" max="400" step="1" required value={budget} onChange={e => setBudget(e.target.value)} style={inputStyle} /></label>
          <label>Random seed<input type="number" min="0" max="2147483647" step="1" required value={seed} onChange={e => setSeed(e.target.value)} style={inputStyle} /></label>
        </div>
        <p>Current baseline: {VARIABLES.map(key => `${labels[key]} ${params?.[key] ?? '—'}`).join(' · ')}. Saved run results keep their original baseline.</p>
        <button type="submit" disabled={busy || workflowState.analysis.status !== 'ready'} style={{ ...buttonStyle, width: '100%', opacity: busy || workflowState.analysis.status !== 'ready' ? .5 : 1 }}>RUN EXPLORATORY OPTIMIZATION</button>
        {workflowState.analysis.status !== 'ready' && <p>Analyze the current wing with direct L0 first.</p>}
      </fieldset>
    </form>
    {(runId || slot.job) && <div style={{ marginTop: 8 }}>
      <div role="status">{job?.status?.toUpperCase() ?? 'RESTORING RUN'} · {elapsed.toFixed(0)}s elapsed</div>
      <div style={{ overflowWrap: 'anywhere' }}>Run: {job?.run_id || runId}</div>
      <div style={{ display: 'flex', gap: 6, marginTop: 5 }}>
        {runId && <button type="button" style={buttonStyle} onClick={() => setRetry(value => value + 1)}>Refresh historical run</button>}
        {slot.job && !busy && <button type="button" style={buttonStyle} onClick={() => workflow.refreshOptimization()}>Refresh current run</button>}
        {slot.job && ACTIVE.includes(slot.job.status) && <button type="button" disabled={cancelling} style={buttonStyle} onClick={cancel}>{cancelling ? 'Cancelling…' : 'Cancel run'}</button>}
      </div>
    </div>}
    {error && <p role="alert" style={{ color: SF.red }}>{error}</p>}
    {notice && <p role="status" style={{ color: SF.green }}>{notice}</p>}
    {result && <>
      {!slot.data && <p style={{ color: SF.amber }}>HISTORICAL RUN — not attached to Current Wing Design. Selection for verification is unavailable.</p>}
      <PanelDivider />
      <div style={{ color: SF.cyan }}>RUN RESULT · {result.summary.outcome.replaceAll('_', ' ').toUpperCase()}</div>
      <p style={{ color: SF.amber }}>{qualificationLabel(result.qualification)}</p>
      <p>{result.summary.attempted} search evaluations · {result.summary.feasible_count} feasible · {result.summary.failed_count} failed. Nominal constraint only; off-design results are diagnostic.</p>
      {!result.candidates.length && <p>No feasible candidate returned. Baseline retained.</p>}
      {!!result.candidates.length && <label>Inspect candidate<select aria-label="Inspect candidate" value={selectedId} onChange={e => setSelectedId(e.target.value)} style={inputStyle}>{result.candidates.map(item => <option key={item.id} value={item.id}>{item.id} · {item.drag_reduction_pct.toFixed(4)}% drag reduction</option>)}</select></label>}
      {candidate && <>
        <table style={{ width: '100%', textAlign: 'right', marginTop: 8 }}><thead><tr><th style={{ textAlign: 'left' }}>Metric</th><th>Baseline</th><th>Candidate</th></tr></thead><tbody>
          {[['Drag (N)', 'drag_N'], ['Downforce (N)', 'downforce_N']].map(([label, key]) => <tr key={key}><td style={{ textAlign: 'left' }}>{label}</td><td>{baseline.metrics[key].toFixed(4)}</td><td>{candidate.metrics[key].toFixed(4)}</td></tr>)}
          <tr><td style={{ textAlign: 'left' }}>Downforce / drag</td><td>{(baseline.metrics.downforce_N / baseline.metrics.drag_N).toFixed(4)}</td><td>{(candidate.metrics.downforce_N / candidate.metrics.drag_N).toFixed(4)}</td></tr>
          {VARIABLES.map(key => <tr key={key}><td style={{ textAlign: 'left' }}>{labels[key]}</td><td>{baseline.design[key].toFixed(3)}</td><td>{candidate.design[key].toFixed(3)} ({(candidate.design[key] - baseline.design[key]).toFixed(3)})</td></tr>)}
        </tbody></table>
        <p style={{ color: SF.amber }}>Model-only nominal constraint met · margin {candidate.margin_N.toFixed(5)} N. Physical applicability is unqualified.</p>
        {Array.isArray(candidate.points) && <details><summary>Nine operating conditions</summary><div style={{ overflowX: 'auto' }}><table style={{ width: '100%' }}><thead><tr><th>m/s / offset °</th><th>Drag N</th><th>Downforce N</th><th>Margin N</th></tr></thead><tbody>{candidate.points.map((point, index) => <tr key={index}><td>{point.velocity_ms} / {point.incidence_offset_deg}</td><td>{point.metrics?.drag_N?.toFixed(3) ?? '—'}</td><td>{point.metrics?.downforce_N?.toFixed(3) ?? '—'}</td><td>{point.margin_N?.toFixed(3) ?? point.reason ?? '—'}</td></tr>)}</tbody></table></div></details>}
        <button type="button" disabled={!slot.data} onClick={() => { workflow.select('optimization', candidate.id); onVerify() }} style={{ ...buttonStyle, width: '100%', marginTop: 8, opacity: slot.data ? 1 : .5 }}>SELECT FOR DIRECT L0 VERIFICATION</button>
      </>}
      <div style={{ display: 'flex', gap: 6, marginTop: 8 }}>
        <button type="button" style={buttonStyle} onClick={exportRun}>Export JSON + hash</button>
        <button type="button" style={buttonStyle} onClick={() => { try { download(`wingopt-${job.run_id}.txt`, optimizationReport(job), 'text/plain') } catch (e) { setError(e.message) } }}>Export report</button>
      </div>
    </>}
    <PanelDivider />
  </section>
}
