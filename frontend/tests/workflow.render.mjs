// Connected-panel render smoke; does not replace visual/browser acceptance.
import assert from 'node:assert/strict'
import React from 'react'
import { renderToString } from 'react-dom/server'
import { createServer } from 'vite'
import { createWorkflow } from '../src/api/workflow.mjs'
import { LIMITS } from '../src/api/optimization.mjs'
import { readFileSync } from 'node:fs'
const comparison = JSON.parse(readFileSync(new URL('../../benchmarks/WINGOPT-SE-001-v2/design-sandbox-v1/worked-example/worked-example.json', import.meta.url))).comparison

const server = await createServer({ server: { middlewareMode: true }, appType: 'custom' })
try {
  const design = { camber_pct: 3, camber_pos_pct: 30, thickness_pct: 12, aoa_deg: -5, aspect_ratio: 6.4 }
  const qualification = { policy_version: 'gate1-v1', numerical_status: 'passed', applicability_status: 'unqualified', evidence_status: 'unvalidated', trusted: false, optimization_eligible: false, reasons: [{ code: 'aerodynamic_model_unqualified', message: 'Diagnostic only' }] }
  const result = params => ({ params, qualification, references: { velocity_ms: 41.67, chord_m: .25, span_m: 1.6 }, metrics: { method: 'L0 conceptual', solver_version: 'L0-4', validated: false, drag_N: params.thickness_pct, downforce_N: 100, lift_N: -100, CL: -.5, CD: .05, efficiency: 8, converged: true, stall_flag: false } })
  const bounds = Object.fromEntries(Object.entries(LIMITS).map(([key, [min, max]]) => [key, { min, max }]))
  const workflow = createWorkflow({ compare: async (baseline, candidate) => ({ ...comparison, request: { baseline, candidate } }), evaluate: async params => result(params), predict: async params => result(params), sensitivity: async () => ({ qualification, values: [1, 2], downforce: [90, 100], drag: [12, 13], efficiency: [7.5, 7.7] }) })
  workflow.setDesign(design)
  await workflow.analyze(); await workflow.explore(); await workflow.assist(bounds)
  workflow.select('assist', workflow.getSnapshot().assist.data.candidates[0].id)
  await workflow.verify()
  assert.equal(workflow.getSnapshot().verification.status, 'ready')
  const props = { visible: true, workflow, workflowState: workflow.getSnapshot(), caseDefinition: { bounds }, params: design, params3d: {}, sceneMode: 'results', setSceneMode() {}, apiStatus: 'ready', onNext() {}, onExplore() {}, onVerify() {} }
  for (const file of ['pages/Design.jsx', ...['TrainInfoPanel', 'OptimizeInfoPanel', 'ValidateInfoPanel', 'SensitivityInfoPanel'].map(name => `components/design/${name}.jsx`)]) {
    const { default: Component } = await server.ssrLoadModule(`/src/${file}`)
    const html = renderToString(React.createElement(Component, props))
    assert.ok(html.length > 100, file)
    if (file.includes('ValidateInfoPanel')) assert.ok(html.includes('Export checked comparison'))
    console.log('PASS connected panel render:', file)
  }
} finally {
  await server.close()
}
