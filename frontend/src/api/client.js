import { normalizeAnalysisResponse } from './analysisContract.mjs'
// src/api/client.js
// All backend calls go through here.
// VITE_API_URL env var overrides the default (set in Vercel dashboard).
// Fallback is a relative '/api' path (proxied to localhost:8000 in dev via vite.config.js).
// In production, VITE_API_URL must be set in Vercel — there is no rewrite for /api in
// vercel.json, so falling back silently would otherwise mean nothing to hit but a 404,
// which is the safer failure mode than guessing a live backend URL.

if (import.meta.env.PROD && !import.meta.env.VITE_API_URL) {
  console.error(
    'VITE_API_URL is not set — API calls will fail in production. Set it in Vercel project settings.'
  )
}

const BASE = (import.meta.env.VITE_API_URL || '/api').replace(/\/$/, '')

async function request(method, path, body) {
  const opts = {
    method,
    headers: { 'Content-Type': 'application/json' },
  }
  if (body) opts.body = JSON.stringify(body)
  const res = await fetch(`${BASE}${path}`, opts)
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    const failure = new Error(err.error || `HTTP ${res.status}`)
    failure.status = res.status
    failure.qualification = err.qualification
    throw failure
  }
  return normalizeAnalysisResponse(path, await res.json(), res.headers.get('X-WingOpt-Run-ID'))
}

export const api = {
  submitJob: (payload) => request('POST', '/jobs', payload),
  getJob: (runId) => request('GET', `/jobs/${encodeURIComponent(runId)}`),
  cancelJob: (runId) => request('DELETE', `/jobs/${encodeURIComponent(runId)}`),
  caseDefinition: () => request('GET', '/design/case'),
  health:       ()       => request('GET',  '/health'),
  baseline:     ()       => request('GET',  '/design/baseline'),
  evaluate:     (params) => request('POST', '/design/evaluate', params),
  compare:      (baseline, candidate) => request('POST', '/design/evaluate', { mode: 'design-sandbox-v1', baseline, candidate }),
  geometry:     (params) => request('POST', '/design/geometry', params),
  sweep:        (body)   => request('POST', '/design/sweep', body),
  predict:      (params) => request('POST', '/predict', params),
  modelMetrics: ()       => request('GET',  '/models/metrics'),
  optimize:     (body)   => request('POST', '/optimize', body),
  optimizeHybrid: (body) => request('POST', '/optimize/hybrid', body),
  optimizeResults: ()    => request('GET',  '/optimize/results'),
  validate:     (n=10)   => request('POST', `/validate?n_top=${n}`),
  validateResults: ()    => request('GET',  '/validate/results'),
  sensitivity:  (param, n=20, baseline={}) => request('GET', `/sensitivity?${new URLSearchParams({ param, n_points: n, ...Object.fromEntries(Object.entries(baseline).map(([key, value]) => [`base_${key}`, value])) })}`),
  sensitivityAll: (n=15)     => request('GET', `/sensitivity/all?n_points=${n}`),
  datasetStats: ()       => request('GET',  '/dataset/stats'),

  // Multi-fidelity
  fidelityEvaluate:  (body)         => request('POST', '/fidelity/evaluate', body),
  multiCondition:    (body)         => request('POST', '/fidelity/multi-condition', body),
  validateGeometry:  (params)       => request('POST', '/fidelity/validate-geometry', params),
  predictUncertain:  (params)       => request('POST', '/predict/uncertain', params),
  checkConstraints:  (body)         => request('POST', '/constraints/check', body),
  cfdStatus:         (runId)        => request('GET',  `/cfd/status/${runId}`),
  cfdArtifacts:      (limit=20)     => request('GET',  `/cfd/artifacts?limit=${limit}`),

  // 3D VLM analysis
  analyze3d: (body) => request('POST', '/design/analyze-3d', body),

  // Upload management
  uploadList:   ()   => request('GET',    '/upload/list'),
  uploadGet:    (id) => request('GET',    `/upload/${id}`),
  uploadDelete: (id) => request('DELETE', `/upload/${id}`),
}
