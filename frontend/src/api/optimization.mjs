import { qualificationLabel, OPTIMIZATION_CLOSED_REASON, requireDiagnosticQualification } from './qualification.mjs'

export const VARIABLES = ['camber_pct', 'camber_pos_pct', 'thickness_pct', 'aoa_deg']
export const LIMITS = { camber_pct: [0, 6], camber_pos_pct: [30, 50], thickness_pct: [10, 15], aoa_deg: [-8, -2] }
export const RUN_STORAGE_KEY = 'wingopt.live-optimization.v1'
export const ACTIVE = ['queued', 'running']

const finite = value => typeof value === 'number' && Number.isFinite(value)
function checkDesign(design) {
  if (!design || VARIABLES.some(key => !finite(design[key]) || design[key] < LIMITS[key][0] || design[key] > LIMITS[key][1])) throw new Error('Invalid optimization geometry.')
}
function checkMetrics(metrics) {
  if (!metrics || !finite(metrics.drag_N) || metrics.drag_N <= 0 || !finite(metrics.downforce_N)) throw new Error('Invalid optimization metrics.')
}
export function makeOptimizationRequest(params, bounds, budget, seed) {
  const baseline = Object.fromEntries(VARIABLES.map(key => [key, params?.[key]]))
  checkDesign(baseline)
  if (!Number.isInteger(budget) || budget < 80 || budget > 400) throw new Error('Budget must be an integer from 80 to 400.')
  if (!Number.isInteger(seed) || seed < 0 || seed > 2147483647) throw new Error('Seed must be an integer from 0 to 2147483647.')
  const checked = Object.fromEntries(VARIABLES.map(key => {
    const pair = bounds?.[key]
    if (!Array.isArray(pair) || pair.length !== 2 || !pair.every(finite) || pair[0] > pair[1] || pair[0] < LIMITS[key][0] || pair[1] > LIMITS[key][1]) throw new Error(`Invalid search bounds for ${key}.`)
    return [key, [...pair]]
  }))
  if (checked.camber_pct[0] === 0 && checked.camber_pct[1] === 0 && !(checked.camber_pos_pct[0] <= 40 && checked.camber_pos_pct[1] >= 40)) throw new Error('Zero camber requires camber position bounds containing 40%.')
  return { baseline, bounds: checked, budget, seed }
}
export function validateOptimizationResult(job) {
  if (job?.status !== 'succeeded' || !job.run_id || job.result?.status_code !== 200) throw new Error('Optimization has no successful result.')
  const result = job.result.body
  const p = result?.provenance
  if (p?.case_id !== 'WINGOPT-SE-001' || String(p.contract_version) !== '2' || p.solver_version !== 'L0-4' || p.validated !== false || !['direct-nsga2', 'direct-incidence-grid'].includes(p.method)) throw new Error('Optimization provenance is incompatible.')
  makeOptimizationRequest(result.request?.baseline, result.request?.bounds, result.request?.budget, result.request?.seed)
  checkDesign(result.baseline?.design)
  checkMetrics(result.baseline?.metrics)
  if (result.request.mode === 'exploratory') {
    requireDiagnosticQualification(result.qualification, 'passed')
    if (p.mode !== 'exploratory' || p.model_relative !== true
      || VARIABLES.some(key => result.request.baseline[key] !== result.baseline.design[key])) throw new Error('Optimization baseline or mode mismatch.')
  }
  if (!Array.isArray(result.candidates) || !Array.isArray(result.attempts) || !['improved', 'no_improvement', 'no_feasible'].includes(result.summary?.outcome)) throw new Error('Incomplete optimization result.')
  const ids = new Set()
  for (const candidate of result.candidates) {
    checkDesign(candidate.design)
    checkMetrics(candidate.metrics)
    if (!candidate.id || ids.has(candidate.id) || !finite(candidate.margin_N) || candidate.margin_N < 0 || !finite(candidate.drag_reduction_pct) || candidate.metrics.downforce_N < result.baseline.metrics.downforce_N) throw new Error('Candidate constraint evidence is invalid.')
    ids.add(candidate.id)
  }
  return result
}
export function restoreRun(storage) {
  try {
    const item = JSON.parse(storage.getItem(RUN_STORAGE_KEY))
    return typeof item?.run_id === 'string' && /^[a-zA-Z0-9-]{8,80}$/.test(item.run_id) ? item.run_id : null
  } catch { return null }
}
export function optimizationReport(job) {
  const result = validateOptimizationResult(job)
  return [
    `WingOpt optimization ${job.run_id}`,
    'Unvalidated L0-4 conceptual model. No physical improvement claim.',
    qualificationLabel(result.qualification),
    result.request.mode === 'exploratory' ? 'Exploratory model-relative search; trusted aerodynamic optimization remains unavailable.' : OPTIMIZATION_CLOSED_REASON,
    'Objective: minimize nominal drag while retaining CURRENT baseline downforce.',
    'Fixed: chord 0.25 m; span 1.60 m; area 0.40 m2; nominal speed 41.67 m/s.',
    `Outcome: ${result.summary.outcome}`,
    `Request: ${JSON.stringify(result.request)}`,
    `Baseline: ${JSON.stringify(result.baseline)}`,
    ...result.candidates.map(candidate => `Candidate: ${JSON.stringify(candidate)}`),
    `Summary: ${JSON.stringify(result.summary)}`,
    `Provenance: ${JSON.stringify(result.provenance)}`,
    'Full attempts and machine-readable evidence are in the JSON export.',
  ].join('\n\n')
}
