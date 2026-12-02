// Explicit live smoke test: requires the local frontend proxy and backend.
import assert from 'node:assert/strict'
import { createWorkflow } from '../src/api/workflow.mjs'
import { normalizeAnalysisResponse } from '../src/api/analysisContract.mjs'
import { LIMITS } from '../src/api/optimization.mjs'

const request = async (path, body) => {
  const response = await fetch(`http://127.0.0.1:5173/api${path}`, { method: body ? 'POST' : 'GET', headers: { 'Content-Type': 'application/json' }, ...(body ? { body: JSON.stringify(body) } : {}) })
  const data = await response.json()
  if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`)
  return normalizeAnalysisResponse(path, data, response.headers.get('X-WingOpt-Run-ID'))
}
const api = {
  compare: (baseline, candidate) => request('/design/evaluate', { mode: 'design-sandbox-v1', baseline, candidate }),
  evaluate: design => request('/design/evaluate', design),
  predict: design => request('/predict', design),
  sensitivity: (param, n, design) => request(`/sensitivity?${new URLSearchParams({ param, n_points: n, ...Object.fromEntries(Object.entries(design).map(([key, value]) => [`base_${key}`, value])) })}`),
  submitJob: payload => request('/jobs', payload),
  getJob: id => request(`/jobs/${id}`),
  cancelJob: id => fetch(`http://127.0.0.1:5173/api/jobs/${id}`, { method: 'DELETE' }),
}
const definition = await request('/design/case')
const workflow = createWorkflow(api)
workflow.setDesign({ ...definition.baseline, camber_pct: 3, camber_pos_pct: 30 })
const requireReady = stage => {
  const slot = workflow.getSnapshot()[stage]
  assert.equal(slot.status, 'ready', `${stage}: ${slot.error}`)
  return slot.data
}
await workflow.analyze()
requireReady('analysis')
console.log('PASS current-wing direct L0 analysis')
await workflow.explore()
const exploration = requireReady('explore')
assert.ok(Object.keys(exploration.rows).length > 0, JSON.stringify(exploration.errors))
console.log('PASS current-wing sensitivity:', Object.keys(exploration.rows), 'rejected sweeps:', Object.keys(exploration.errors))
await workflow.assist(definition.bounds)
const suggestions = requireReady('assist')
assert.ok(suggestions.candidates.length, 'No candidate for the fixed smoke-test wing')
workflow.select('assist', suggestions.candidates[0].id)
await workflow.verify()
requireReady('verification')
console.log('PASS frozen GP suggestions and fresh two-wing direct L0 verification')
await workflow.optimize(LIMITS, 80, 17)
const optimized = requireReady('optimization')
assert.ok(optimized.summary.attempted > 0 && optimized.summary.attempted <= 80)
assert.equal(optimized.baseline.design.camber_pct, 3)
assert.ok(optimized.candidates.length)
workflow.select('optimization', optimized.candidates[0].id)
await workflow.verify()
const verified = requireReady('verification')
assert.equal(verified.baseline.params.camber_pct, 3)
console.log('PASS 80-evaluation queued optimization and fresh candidate verification', workflow.getSnapshot().optimization.job.run_id)
const pending = workflow.analyze()
workflow.setDesign({ ...workflow.getSnapshot().design, aoa_deg: -4.5 })
await pending
assert.equal(workflow.getSnapshot().display.status, 'stale')
assert.equal(workflow.getSnapshot().verification.data, null)
console.log('PASS edit-during-request protection; no old comparison retained')
