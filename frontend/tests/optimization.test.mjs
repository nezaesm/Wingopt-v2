import test from 'node:test'
import assert from 'node:assert/strict'
import { LIMITS, makeOptimizationRequest, validateOptimizationResult, optimizationReport } from '../src/api/optimization.mjs'

const baseline = { camber_pct: 4, camber_pos_pct: 40, thickness_pct: 12, aoa_deg: -5 }
const fixed = Object.fromEntries(Object.entries(baseline).map(([key, value]) => [key, [value, value]]))

test('supports fixed variables and fully fixed runs through result validation and report export', () => {
  assert.deepEqual(makeOptimizationRequest(baseline, { ...LIMITS, aoa_deg: [-5, -5] }, 80, 17).bounds.aoa_deg, [-5, -5])
  const request = makeOptimizationRequest(baseline, fixed, 80, 17)
  const metrics = { drag_N: 10, downforce_N: 100 }
  const result = {
    provenance: { case_id: 'WINGOPT-SE-001', contract_version: '2', solver_version: 'L0-4', validated: false, method: 'direct-nsga2' },
    request, baseline: { design: baseline, metrics },
    candidates: [{ id: 'candidate-1', design: baseline, metrics, margin_N: 0, drag_reduction_pct: 0 }],
    attempts: [], summary: { outcome: 'no_improvement' },
  }
  const job = { status: 'succeeded', run_id: 'fixed-run-123', result: { status_code: 200, body: result } }
  assert.equal(validateOptimizationResult(job), result)
  assert.match(optimizationReport(job), /no_improvement/)
  assert.match(optimizationReport(job), /historical evidence has no qualification record/)
  assert.match(optimizationReport(job), /Optimization is unavailable/)
  assert.deepEqual(request.bounds, fixed)
})

test('fixed bounds still reject reversed, nonfinite, nonnumeric and out-of-case ranges', () => {
  for (const pair of [[-2, -8], [-9, -9], [0, 0], [NaN, NaN], ['-5', '-5']]) {
    assert.throws(() => makeOptimizationRequest(baseline, { ...LIMITS, aoa_deg: pair }, 80, 17), /Invalid search bounds/)
  }
})

test('zero-camber fixed search must include canonical 40 percent camber position', () => {
  const bounds = { ...LIMITS, camber_pct: [0, 0] }
  for (const pair of [[30, 39], [41, 50], [35, 35]]) {
    assert.throws(() => makeOptimizationRequest(baseline, { ...bounds, camber_pos_pct: pair }, 80, 17), /Zero camber/)
  }
  for (const pair of [[30, 40], [40, 40], [40, 50]]) {
    assert.deepEqual(makeOptimizationRequest(baseline, { ...bounds, camber_pos_pct: pair }, 80, 17).bounds.camber_pos_pct, pair)
  }
})
