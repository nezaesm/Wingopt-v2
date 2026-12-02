import test from 'node:test'
import assert from 'node:assert/strict'
import { createWorkflow as makeWorkflow, nearbyDesigns } from '../src/api/workflow.mjs'
const createWorkflow = (api, ...args) => makeWorkflow({ compare: async (baseline, candidate) => ({ request: { baseline, candidate } }), ...api }, ...args)
import { VARIABLES, LIMITS } from '../src/api/optimization.mjs'

const design = { camber_pct: 3, camber_pos_pct: 40, thickness_pct: 12, aoa_deg: -5 }
const bounds = Object.fromEntries(Object.entries(LIMITS).map(([key, [min, max]]) => [key, { min, max }]))
const response = params => ({ params: { ...params }, references: { velocity_ms: 41.67, chord_m: .25, span_m: 1.6 }, metrics: { method: 'L0 conceptual', solver_version: 'L0-4', validated: false, drag_N: params.thickness_pct, downforce_N: 100 } })
const deferred = () => { let resolve, reject; const promise = new Promise((yes, no) => { resolve = yes; reject = no }); return { promise, resolve, reject } }

test('late nine-condition comparison is discarded after a design edit', async () => {
  const pending = deferred(), entered = deferred()
  const workflow = createWorkflow({ evaluate: async p => response(p), predict: async p => response(p),
    compare: (baseline, candidate) => { entered.resolve({ baseline, candidate }); return pending.promise } })
  workflow.setDesign(design); await workflow.analyze(); await workflow.assist(bounds)
  workflow.select('assist', workflow.getSnapshot().assist.data.candidates[0].id)
  const run = workflow.verify()
  const request = await entered.promise
  workflow.setDesign({ ...design, aoa_deg: -4 })
  pending.resolve({ request }); await run
  assert.equal(workflow.getSnapshot().verification.status, 'stale')
  assert.equal(workflow.getSnapshot().verification.data, null)
})

test('edit away and back rejects old success; latest request wins and late errors stay hidden', async () => {
  const calls = []
  const workflow = createWorkflow({ evaluate: () => { const call = deferred(); calls.push(call); return call.promise } })
  workflow.setDesign(design)
  const old = workflow.analyze()
  workflow.setDesign({ ...design, aoa_deg: -4 })
  workflow.setDesign(design)
  calls[0].resolve(response(design)); await old
  assert.equal(workflow.getSnapshot().analysis.status, 'stale')
  const first = workflow.analyze(), second = workflow.analyze()
  calls[2].resolve(response(design)); await second
  calls[1].reject(new Error('late failure')); await first
  assert.equal(workflow.getSnapshot().display.status, 'ready')
  assert.equal(workflow.getSnapshot().analysis.data.params.aoa_deg, -5)
})

test('sensitivity and GP use current baseline; selected AI verification runs both direct designs', async () => {
  const evaluations = [], sweeps = [], predictions = []
  const workflow = createWorkflow({
    evaluate: async params => { evaluations.push({ ...params }); return response(params) },
    sensitivity: async (key, n, params) => { sweeps.push({ key, params }); return { values: [0, 1] } },
    predict: async params => { predictions.push({ ...params }); return response(params) },
  })
  workflow.setDesign(design)
  await workflow.analyze(); await workflow.explore(); await workflow.assist(bounds)
  assert.equal(sweeps.length, 4)
  assert.ok(sweeps.every(call => call.params.camber_pct === 3))
  assert.deepEqual(predictions[0], design)
  const suggested = workflow.getSnapshot().assist.data.candidates[0]
  assert.equal(suggested.design.thickness_pct, 11.75)
  workflow.select('assist', suggested.id)
  await workflow.verify()
  assert.equal(evaluations.length, 3)
  assert.deepEqual(evaluations[1], design)
  assert.deepEqual(evaluations[2], suggested.design)
  assert.deepEqual(workflow.getSnapshot().design, design)
  assert.equal(workflow.getSnapshot().verification.status, 'ready')
  workflow.setDesign({ ...design, aoa_deg: -4 })
  for (const stage of ['analysis', 'explore', 'assist', 'optimization', 'verification']) assert.equal(workflow.getSnapshot()[stage].status, 'stale')
  assert.equal(workflow.getSnapshot().selected, null)
})

test('nearby suggestions enforce bounds, canonicalization, and GP holdout', () => {
  const points = nearbyDesigns({ ...design, camber_pct: 4.9, thickness_pct: 10 }, bounds)
  assert.ok(points.every(p => p.camber_pct < 5 && p.thickness_pct >= 10))
  assert.ok(nearbyDesigns({ ...design, camber_pct: 0 }, bounds).every(p => p.camber_pct !== 0 || p.camber_pos_pct === 40))
})

test('candidate change during verification discards response; failed solve has no comparison', async () => {
  let blocking = false
  const delayed = deferred()
  const workflow = createWorkflow({ evaluate: async p => blocking ? delayed.promise : response(p), predict: async p => response(p) })
  workflow.setDesign(design); await workflow.analyze(); await workflow.assist(bounds)
  const id = workflow.getSnapshot().assist.data.candidates[0].id
  workflow.select('assist', id); blocking = true
  const pending = workflow.verify()
  workflow.select('assist', id)
  delayed.reject(new Error('Solver rejected')); await pending
  assert.equal(workflow.getSnapshot().verification.data, null)
  assert.equal(workflow.getSnapshot().verification.status, 'idle')
  await workflow.verify()
  assert.equal(workflow.getSnapshot().verification.status, 'error')
  assert.equal(workflow.getSnapshot().verification.data, null)
})

test('optimization submits current baseline and rejects a mismatched returned baseline', async () => {
  let payload
  const workflow = createWorkflow({
    evaluate: async p => response(p),
    submitJob: async request => { payload = request.payload; return { run_id: 'test-run-123' } },
    getJob: async () => ({ run_id: 'test-run-123', status: 'succeeded', result: { status_code: 200, body: {
      request: payload,
      provenance: { case_id: 'WINGOPT-SE-001', contract_version: '2', solver_version: 'L0-4', validated: false, method: 'direct-nsga2', mode: 'exploratory', model_relative: true },
      qualification: { policy_version: 'gate1-v1', numerical_status: 'passed', applicability_status: 'unqualified', evidence_status: 'unvalidated', trusted: false, optimization_eligible: false, reasons: [{ code: 'aerodynamic_model_unqualified', message: 'Diagnostic only' }] },
      baseline: { design: { ...design, camber_pct: 4 }, metrics: response(design).metrics },
      candidates: [], attempts: [], summary: { outcome: 'no_feasible' },
    } } }),
  })
  workflow.setDesign(design); await workflow.analyze(); await workflow.optimize(LIMITS, 80, 17)
  assert.equal(payload.mode, 'exploratory')
  assert.deepEqual(payload.baseline, Object.fromEntries(VARIABLES.map(k => [k, design[k]])))
  assert.equal(workflow.getSnapshot().optimization.status, 'error')
  assert.match(workflow.getSnapshot().optimization.error, /baseline.*mismatch/)
})

test('analysis rejects echoed design or condition mismatches', async () => {
  const workflow = createWorkflow({ evaluate: async () => response({ ...design, camber_pct: 4 }) })
  workflow.setDesign(design); await workflow.analyze()
  assert.equal(workflow.getSnapshot().analysis.data, null)
  assert.match(workflow.getSnapshot().display.error, /different wing/)
})

test('an edit during job admission cancels the late job and cannot attach its result', async () => {
  const submission = deferred(), cancelled = []
  const workflow = createWorkflow({ evaluate: async p => response(p), submitJob: () => submission.promise, cancelJob: async id => { cancelled.push(id) } })
  workflow.setDesign(design); await workflow.analyze()
  const pending = workflow.optimize(LIMITS, 80, 17)
  workflow.setDesign({ ...design, thickness_pct: 13 })
  submission.resolve({ run_id: 'late-job' }); await pending
  assert.deepEqual(cancelled, ['late-job'])
  assert.equal(workflow.getSnapshot().optimization.status, 'stale')
  assert.equal(workflow.getSnapshot().optimization.data, null)
})

test('surrogate-only analysis cannot authorize direct verification or optimization', async () => {
  const workflow = createWorkflow({ predict: async p => response(p) })
  workflow.setDesign(design); await workflow.analyze('ml'); await workflow.optimize(LIMITS, 80, 17)
  assert.equal(workflow.getSnapshot().analysis.status, 'idle')
  assert.match(workflow.getSnapshot().optimization.error, /direct L0 first/)
})

test('direct analysis rejects incompatible solver provenance', async () => {
  const workflow = createWorkflow({ evaluate: async p => ({ ...response(p), metrics: { ...response(p).metrics, solver_version: 'wrong' } }) })
  workflow.setDesign(design); await workflow.analyze()
  assert.equal(workflow.getSnapshot().analysis.data, null)
  assert.match(workflow.getSnapshot().display.error, /provenance mismatch/)
})
