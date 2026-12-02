import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { normalizeAnalysisResponse } from '../src/api/analysisContract.mjs'
const fixture = () => JSON.parse(readFileSync(new URL('../../benchmarks/WINGOPT-SE-001-v2/design-sandbox-v1/worked-example/worked-example.json', import.meta.url))).comparison

test('real exported comparison passes service contract and preserves reproducibility', () => {
  const value = fixture()
  assert.deepEqual(normalizeAnalysisResponse('/design/evaluate', value), value)
  assert.equal(value.conditions.length, 9)
  assert.ok(value.provenance.source_sha256['analysis/aero_solver.py'])
  assert.equal(value.model_supported_improvement, false)
})

test('comparison rejects missing conditions, duplicate conditions and misleading provenance', () => {
  for (const damage of [v => v.conditions.pop(), v => { v.conditions[1] = v.conditions[0] },
    v => { v.metadata.physical_qualification = true }, v => { v.conditions[0].candidate_refined.drag_N = NaN },
    v => { v.model_supported_improvement = true }, v => { v.minimum_drag_reduction_pct = Infinity }]) {
    const v = fixture(); damage(v)
    assert.throws(() => normalizeAnalysisResponse('/design/evaluate', v))
  }
})
