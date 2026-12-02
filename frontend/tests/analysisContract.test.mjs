import test from 'node:test'
import assert from 'node:assert/strict'
import { normalizeAnalysisResponse } from '../src/api/analysisContract.mjs'
const qualification = { policy_version:'gate1-v1', numerical_status:'passed', applicability_status:'unqualified', evidence_status:'unvalidated', trusted:false, optimization_eligible:false, reasons:[{code:'unvalidated',message:'Diagnostic only.'}] }
const normalize = (path, body, runId) => normalizeAnalysisResponse(path, {...body, qualification: {...qualification, numerical_status: path.startsWith('/predict') ? 'predicted' : 'passed'}}, runId)
const metrics = {Cl:-1,Cd:.01,CL:-.7,CD:.04,downforce_N:300,drag_N:16,efficiency:18.75,converged:1,stall_flag:0}
test('accepts backend integer flags and preserves signed metrics and run provenance', () => {
  const body = {metrics, references:{case_id:'case'}, params:{aoa_deg:-5}}
  const result = normalize('/design/evaluate',body,'run-1')
  assert.equal(result.metrics.converged,true)
  assert.equal(result.metrics.CL,-.7)
  assert.equal(result.run_id,'run-1')
  assert.equal(result.references,body.references)
  assert.equal(metrics.converged,1)
  assert.equal(normalize('/design/baseline',{metrics:{...metrics,converged:true,stall_flag:false}}).metrics.converged,true)
})
test('rejects failed, string-flag, missing and nonfinite metrics', () => {
  for (const patch of [{converged:0},{converged:'1'},{stall_flag:1},{stall_flag:undefined},{drag_N:Infinity},{CL:undefined}]) {
    assert.throws(()=>normalize('/design/evaluate',{metrics:{...metrics,...patch}}),/unusable/)
  }
})
test('sweep requires backend angle fields and rejects any failed point', () => {
  const row={aoa_deg:-5,Cl:-1,Cd:.01,Cl_Cd:-100,CL:-.7,CD:.04,downforce_N:300,drag_N:16,efficiency:18.75,stall:false}
  assert.equal(normalize('/design/sweep',{sweep:[row]},'sweep-id').sweep[0].aoa_deg,-5)
  assert.throws(()=>normalize('/design/sweep',{sweep:[{...row,stall:true}]}),/unusable/)
  assert.throws(()=>normalize('/design/sweep',{sweep:[{...row,aoa_deg:undefined,aoa:-5}]}),/unusable/)
})
test('sensitivity rejects mismatched arrays and preserves parameter-only keys', () => {
  const row={values:[-5,-4],downforce:[300,280],drag:[16,15],efficiency:[18.75,18.67]}
  const body={aoa_deg:row}
  assert.equal(normalize('/sensitivity/all?n_points=2',body,'run').aoa_deg,row)
  assert.throws(()=>normalize('/sensitivity/all',{aoa_deg:{...row,drag:[16]}}),/unusable/)
})
test('evaluation rejects zero or negative drag quantities before rendering derived ratios', () => {
  for (const path of ['/design/evaluate', '/design/baseline']) {
    for (const key of ['Cd', 'CD', 'drag_N']) {
      for (const value of [0, -0.01]) {
        assert.throws(() => normalize(path, {metrics:{...metrics, [key]:value}}), /unusable/)
      }
    }
  }
})

test('optional pressure coefficient must be finite when supplied', () => {
  for (const path of ['/design/evaluate', '/design/baseline']) {
    for (const value of ['0.01', null, undefined, Infinity, NaN]) {
      assert.throws(() => normalize(path, {metrics:{...metrics, Cd_pressure:value}}), /unusable/)
    }
    assert.equal(normalize(path, {metrics:{...metrics, Cd_pressure:0}}).metrics.Cd_pressure, 0)
    assert.equal(normalize(path, {metrics}).metrics.CD, metrics.CD)
  }
})
const prediction = {metrics:{CL:-.7,CD:.04,downforce_N:300,drag_N:16,efficiency:18.75}, references:{velocity_ms:41.67}, method:'surrogate',model:'gp',solver_version:'L0-4',study_run_id:'study',validated:false,model_relative:true,predicted:true,warnings:['Unvalidated']}
test('ML preserves prediction provenance without fabricating solver status', () => {
  const result = normalize('/predict',prediction,'ml-run')
  assert.equal(result.run_id,'ml-run')
  assert.equal(result.metrics.converged,undefined)
  assert.equal(result.metrics.stall_flag,undefined)
  assert.equal(result.model_relative,true)
  for (const patch of [{validated:true},{model_relative:false},{study_run_id:null},{warnings:[{}]},{metrics:{...prediction.metrics,CL:NaN}},{metrics:{...prediction.metrics,drag_N:0}}]) {
    assert.throws(()=>normalize('/predict',{...prediction,...patch}),/unusable/)
  }
})
const vlm = {CL:-.6,CD_induced:.02,downforce_N:255,induced_drag_N:8.5,converged:1,references:{velocity_ms:41.67},method:'VLM',solver_version:'VLM-1',validated:false,drag_kind:'induced_only',total_drag_available:false}
test('VLM accepts signed lift and zero induced drag; never creates L0 or total-drag metrics', () => {
  const result = normalize('/design/analyze-3d',vlm,'vlm-run')
  assert.equal(result.results_3d.converged,true)
  assert.equal(result.metrics,undefined)
  assert.equal(result.results_3d.drag_N,undefined)
  assert.equal(result.run_id,'vlm-run')
  assert.equal(normalize('/design/analyze-3d',{...vlm,CL:0,downforce_N:0,CD_induced:0,induced_drag_N:0}).results_3d.CD_induced,0)
  for (const patch of [{converged:0},{CL:Infinity},{CD_induced:-1},{induced_drag_N:NaN},{drag_kind:'total'},{total_drag_available:true},{validated:true},{warnings:[{}]}]) {
    assert.throws(()=>normalize('/design/analyze-3d',{...vlm,...patch}),/unusable/)
  }
})

test('uncertainty alias enforces the same prediction contract and preserves unavailable intervals', () => {
  const body = {...prediction,uncertainty_available:false,uncertainty_reason:'No calibrated intervals'}
  assert.deepEqual(normalize('/predict/uncertain',body,'alias'),normalize('/predict',body,'alias'))
  assert.throws(()=>normalize('/predict/uncertain',{...body,validated:true}),/unusable/)
})

test('live results fail closed for missing, failed, unsupported or trusted qualification', () => {
  for (const path of ['/design/evaluate','/design/baseline','/design/sweep','/sensitivity/all','/design/analyze-3d','/predict','/predict/uncertain']) {
    const expected = {...qualification, numerical_status:path.startsWith('/predict') ? 'predicted' : 'passed'}
    for (const bad of [undefined, {...expected,numerical_status:'failed'}, {...expected,applicability_status:'unsupported'}, {...expected,trusted:true}, {...expected,optimization_eligible:true}, {...expected,reasons:[]}]) {
      assert.throws(() => normalizeAnalysisResponse(path,{metrics,qualification:bad}), /qualification/)
    }
  }
  const result = normalizeAnalysisResponse('/design/evaluate',{metrics,qualification})
  assert.equal(result.metrics.converged,true)
  assert.equal(result.qualification.trusted,false)
  assert.equal(result.qualification.applicability_status,'unqualified')
})
