import { requireDiagnosticQualification } from './qualification.mjs'

const finite = value => typeof value === 'number' && Number.isFinite(value)
const flag = value => value === true || value === 1
const clearFlag = value => value === false || value === 0
const invalid = () => { throw new Error('The service returned an unusable result. No metrics were displayed.') }

export function normalizeAnalysisResponse(path, body, runId) {
  const route = path.split('?')[0]
  if (['/design/evaluate', '/design/baseline', '/design/analyze-3d', '/design/sweep', '/sensitivity/all', '/sensitivity', '/predict', '/predict/uncertain'].includes(route)) {
    requireDiagnosticQualification(body?.qualification, route.startsWith('/predict') ? 'predicted' : 'passed')
  }
  if (route === '/design/evaluate' || route === '/design/baseline') {
    if (body?.metadata?.version === 'design-sandbox-v1') {
      if (body.metadata.method !== 'L0 estimate' || body.metadata.solver_version !== 'L0-4'
        || body.metadata.physical_qualification !== false || body.model_supported_improvement !== false
        || !finite(body.minimum_drag_reduction_pct) || !finite(body.numerical_sensitivity_pct)
        || !Array.isArray(body.reasons) || !body.reasons.every(v => typeof v === 'string')
        || !Array.isArray(body.conditions) || body.conditions.length !== 9
        || !['Small or uncertain difference', 'Depends on operating conditions', 'No supported improvement found'].includes(body.status)) invalid()
      const conditions = new Set()
      for (const row of body.conditions) {
        if (![30, 41.67, 50].includes(row.velocity_ms) || ![-2, 0, 2].includes(row.incidence_offset_deg)
          || !finite(row.drag_reduction_pct) || !finite(row.numerical_sensitivity_pct) || typeof row.downforce_retained !== 'boolean') invalid()
        conditions.add(`${row.velocity_ms}/${row.incidence_offset_deg}`)
        for (const key of ['baseline', 'candidate', 'baseline_refined', 'candidate_refined']) {
          const m = row[key]
          if (!m || !flag(m.converged) || !clearFlag(m.stall_flag)
            || !['CL', 'CD', 'lift_N', 'drag_N', 'downforce_N', 'efficiency'].every(k => finite(m[k])) || m.CD <= 0 || m.drag_N <= 0) invalid()
        }
      }
      if (conditions.size !== 9) invalid()
      return body
    }
    const m = body?.metrics
    if (!m || !flag(m.converged) || !clearFlag(m.stall_flag)
      || !['Cl', 'Cd', 'CL', 'CD', 'downforce_N', 'drag_N', 'efficiency'].every(k => finite(m[k]))
      || !['Cd', 'CD', 'drag_N'].every(k => m[k] > 0)
      || (Object.hasOwn(m, 'Cd_pressure') && !finite(m.Cd_pressure))) invalid()
    return { ...body, metrics: { ...m, converged: true, stall_flag: false }, ...(runId ? { run_id: runId } : {}) }
  }
  if (route === '/predict' || route === '/predict/uncertain') {
    const m = body?.metrics
    if (!m || body.method !== 'surrogate' || body.model !== 'gp'
      || body.solver_version !== 'L0-4' || body.validated !== false
      || body.model_relative !== true || body.predicted !== true || !body.study_run_id
      || !['CL', 'CD', 'downforce_N', 'drag_N', 'efficiency'].every(k => finite(m[k]))
      || m.CD <= 0 || m.drag_N <= 0 || !body.references
      || (body.warnings !== undefined && (!Array.isArray(body.warnings) || !body.warnings.every(v => typeof v === 'string')))) invalid()
    // Surrogate outputs are predictions, never fabricated solver/stall success.
    return { ...body, ...(runId ? { run_id: runId } : {}) }
  }
  if (route === '/design/analyze-3d') {
    if (body?.method !== 'VLM' || body.solver_version !== 'VLM-1'
      || body.validated !== false || body.drag_kind !== 'induced_only'
      || body.total_drag_available !== false || !flag(body.converged)
      || !['CL', 'CD_induced', 'downforce_N', 'induced_drag_N'].every(k => finite(body[k]))
      || body.CD_induced < 0 || body.induced_drag_N < 0 || !body.references
      || (body.warnings !== undefined && (!Array.isArray(body.warnings) || !body.warnings.every(v => typeof v === 'string')))) invalid()
    return { results_3d: { ...body, converged: true }, qualification: body.qualification, references: body.references, ...(runId ? { run_id: runId } : {}) }
  }
  if (route === '/design/sweep') {
    if (!Array.isArray(body?.sweep) || !body.sweep.length || !body.sweep.every(row =>
      clearFlag(row.stall) && ['aoa_deg', 'Cl', 'Cd', 'Cl_Cd', 'CL', 'CD', 'downforce_N', 'drag_N', 'efficiency'].every(k => finite(row[k])))) invalid()
    return { ...body, ...(runId ? { run_id: runId } : {}) }
  }
  if (route === '/sensitivity/all' || route === '/sensitivity') {
    const rows = route === '/sensitivity' ? [body] : Object.entries(body || {}).filter(([key]) => key !== 'qualification').map(([, value]) => value)
    if (!rows.length || !rows.every(row => Array.isArray(row?.values) && row.values.length > 0
      && ['values', 'downforce', 'drag', 'efficiency'].every(k => Array.isArray(row[k])
        && row[k].length === row.values.length && row[k].every(finite)))) invalid()
  }
  return body
}
