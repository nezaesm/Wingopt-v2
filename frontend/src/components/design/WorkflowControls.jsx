import { SF } from './tokens'
import { PanelDivider } from './HolographicPanel'
import { VARIABLES } from '../../api/optimization.mjs'
import { qualificationLabel } from '../../api/qualification.mjs'

export function WorkflowButton({ children, ...props }) {
  return <button type="button" {...props} style={{ padding: '7px 10px', margin: '4px 4px 4px 0', borderRadius: 999, background: SF.cyanGhost, border: `1px solid ${SF.border}`, color: SF.cyan, font: 'inherit', cursor: 'pointer', opacity: props.disabled ? .5 : 1 }}>{children}</button>
}
export function WorkflowStatus({ slot }) {
  return <p role={slot.status === 'error' ? 'alert' : 'status'} style={{ color: SF.amber }}>
    {slot.status === 'stale' ? 'Design changed—run again.' : slot.status === 'running' ? 'Running for current wing…' : slot.error || ''}
  </p>
}
const format = number => Number.isFinite(number) ? number.toFixed(4) : '—'
const labels = { camber_pct: 'Camber %', camber_pos_pct: 'Camber position %', thickness_pct: 'Thickness %', aoa_deg: 'Incidence °' }
export function AIAssist({ workflow, state, caseDefinition, onNext, onVerify }) {
  const slot = state.assist
  return <section aria-label="AI Assist" style={{ font: `10px ${SF.fontMono}`, color: SF.textSub }}>
    <div style={{ color: SF.cyan }}>AI ASSIST · CURRENT WING</div>
    <p>Model-relative GP predictions, not physical truth. Nearby changes seek lower predicted drag while retaining current predicted downforce. Direct L0 verification required.</p>
    <WorkflowButton disabled={state.analysis.status !== 'ready' || slot.status === 'running'} onClick={() => workflow.assist(caseDefinition.bounds)}>Suggest nearby designs</WorkflowButton>
    <WorkflowButton onClick={onNext}>Find improvements</WorkflowButton>
    {state.analysis.status !== 'ready' && <p>Analyze the current wing with direct L0 first.</p>}
    <WorkflowStatus slot={slot} />
    {slot.data && <>
      <p>{qualificationLabel(slot.data.baseline.qualification)}</p>
      <p>Current GP baseline: drag {format(slot.data.baseline.metrics.drag_N)} N · downforce {format(slot.data.baseline.metrics.downforce_N)} N.</p>
      {!slot.data.candidates.length && <p>No improving nearby suggestion met the predicted load constraint.</p>}
      {slot.data.candidates.map(candidate => <div key={candidate.id}>
        <div>{VARIABLES.filter(key => candidate.design[key] !== state.design[key]).map(key => `${labels[key]}: ${state.design[key]} → ${candidate.design[key]}`).join(' · ')}</div>
        <div>Predicted Δ drag {format(candidate.prediction.metrics.drag_N - slot.data.baseline.metrics.drag_N)} N · Δ downforce {format(candidate.prediction.metrics.downforce_N - slot.data.baseline.metrics.downforce_N)} N</div>
        <WorkflowButton onClick={() => { workflow.select('assist', candidate.id); onVerify() }}>Select {candidate.id} for direct L0</WorkflowButton>
      </div>)}
      {!!slot.data.errors.length && <details><summary>{slot.data.errors.length} unavailable predictions</summary>{slot.data.errors.map((failure, i) => <p key={i}>{JSON.stringify(failure.design)}: {failure.error}</p>)}</details>}
    </>}
    <PanelDivider />
  </section>
}

export function CandidateVerification({ workflow, state }) {
  const slot = state.verification
  return <section aria-label="Direct L0 verification" style={{ font: `10px ${SF.fontMono}`, color: SF.textSub }}>
    <div style={{ color: SF.cyan }}>CURRENT WING vs SELECTED CANDIDATE</div>
    <p>L0 estimate: both wings are checked at nine operating conditions and two geometry resolutions. Physical accuracy remains unknown.</p>
    <p>{state.selected ? `${state.selected.source} · ${state.selected.id}` : 'Select an AI Assist or exploratory optimization candidate.'}</p>
    <WorkflowButton disabled={!state.selected || state.analysis.status !== 'ready' || slot.status === 'running'} onClick={() => workflow.verify()}>Check results with direct L0</WorkflowButton>
    <WorkflowStatus slot={slot} />
    {slot.data && <>
      <p>{qualificationLabel(slot.data.baseline.qualification)}</p>
      <p>{qualificationLabel(slot.data.candidate.qualification)}</p>
      <p>L0-4 · {slot.data.baseline.references.velocity_ms} m/s · chord {slot.data.baseline.references.chord_m} m · span {slot.data.baseline.references.span_m} m</p>
      <table style={{ width: '100%', textAlign: 'right' }}><thead><tr><th>Metric</th><th>Current Wing</th><th>Selected Candidate</th><th>Δ</th></tr></thead><tbody>
        {[['CL', 'CL'], ['CD', 'CD'], ['Lift N', 'lift_N'], ['Downforce N', 'downforce_N'], ['Drag N', 'drag_N'], ['DF / Drag', 'efficiency']].map(([label, key]) => <tr key={key}><td>{label}</td><td>{format(slot.data.baseline.metrics[key])}</td><td>{format(slot.data.candidate.metrics[key])}</td><td>{format(slot.data.candidate.metrics[key] - slot.data.baseline.metrics[key])}</td></tr>)}
        {VARIABLES.map(key => <tr key={key}><td>{labels[key]}</td><td>{format(slot.data.baseline.params[key])}</td><td>{format(slot.data.candidate.params[key])}</td><td>{format(slot.data.candidate.params[key] - slot.data.baseline.params[key])}</td></tr>)}
      </tbody></table>
      {slot.data.comparison && <>
        <p role="status">{slot.data.comparison.status}</p>
        <p>Minimum drag reduction: {format(slot.data.comparison.minimum_drag_reduction_pct)}% · Numerical sensitivity: {format(slot.data.comparison.numerical_sensitivity_pct)}%.</p>
        <p>{slot.data.comparison.reasons.join(' ')}</p>
        <details><summary>Nine operating conditions</summary>
          {slot.data.comparison.conditions.map(row => <p key={`${row.velocity_ms}/${row.incidence_offset_deg}`}>{row.velocity_ms} m/s · incidence offset {row.incidence_offset_deg}° · drag reduction {format(row.drag_reduction_pct)}% · {row.downforce_retained ? 'downforce retained' : 'downforce below baseline'}</p>)}
        </details>
        <WorkflowButton onClick={() => {
          const url = URL.createObjectURL(new Blob([JSON.stringify({ format: 'wingopt-comparison-v1', ...slot.data }, null, 2)], { type: 'application/json' }))
          const link = document.createElement('a'); link.href = url; link.download = 'wingopt-comparison.json'; link.click()
          setTimeout(() => URL.revokeObjectURL(url), 1000)
        }}>Export checked comparison</WorkflowButton>
      </>}
    </>}
    <PanelDivider />
  </section>
}
