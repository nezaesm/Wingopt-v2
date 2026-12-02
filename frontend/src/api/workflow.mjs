import { VARIABLES, makeOptimizationRequest, validateOptimizationResult } from './optimization.mjs'

export const designKey = design => JSON.stringify(VARIABLES.map(key => design?.[key]))
const copy = value => JSON.parse(JSON.stringify(value))
const empty = () => ({ status: 'idle', data: null, error: '' })
const stages = ['display', 'analysis', 'explore', 'assist', 'optimization', 'verification']

export function nearbyDesigns(design, bounds) {
  const seen = new Set([designKey(design)])
  const candidates = []
  for (const key of VARIABLES) for (const direction of [-1, 1]) {
    const { min, max } = bounds[key]
    const next = { ...design, [key]: Number(Math.max(min, Math.min(max, design[key] + direction * .05 * (max - min))).toFixed(10)) }
    if (next.camber_pct === 0) next.camber_pos_pct = 40
    const identity = designKey(next)
    if (next.camber_pct >= 5 || seen.has(identity)) continue
    seen.add(identity)
    candidates.push(next)
  }
  return candidates
}

// One synchronous store: edits invalidate tickets before React's next render.
export function createWorkflow(api, wait = ms => new Promise(resolve => setTimeout(resolve, ms))) {
  let state = { design: null, revision: 0, selected: null, ...Object.fromEntries(stages.map(key => [key, empty()])) }
  const listeners = new Set()
  let serial = 0
  const emit = patch => { state = { ...state, ...patch }; listeners.forEach(fn => fn()) }
  const current = ticket => state.revision === ticket.revision && state[ticket.stage].requestId === ticket.requestId
  function begin(stage) {
    const ticket = { stage, revision: state.revision, requestId: ++serial, snapshot: copy(state.design) }
    emit({ [stage]: { ...ticket, status: 'running', data: null, error: '' } })
    return ticket
  }
  async function run(stage, operation) {
    const ticket = begin(stage)
    try {
      const data = await operation(ticket.snapshot, () => current(ticket), ticket)
      if (!current(ticket)) return null
      emit({ [stage]: { ...state[stage], status: 'ready', data } })
      return data
    } catch (error) {
      if (current(ticket)) emit({ [stage]: { ...state[stage], status: 'error', error: error.message, data: null } })
      return null
    }
  }
  const requireAnalysis = () => {
    if (state.analysis.status !== 'ready') throw new Error('Analyze the current wing with direct L0 first.')
  }
  const checkEcho = (response, design) => {
    if (designKey(response.params) !== designKey(design)) throw new Error('Service returned a different wing design.')
    if (response.references?.velocity_ms !== 41.67 || response.references?.chord_m !== .25 || response.references?.span_m !== 1.6) throw new Error('Operating conditions do not match the current wing.')
    return response
  }
  const direct = async design => {
    const result = checkEcho(await api.evaluate(design), design)
    if (result.metrics?.method !== 'L0 conceptual' || result.metrics?.solver_version !== 'L0-4' || result.metrics?.validated !== false) throw new Error('Direct L0 provenance mismatch.')
    return result
  }
  async function pollOptimization(id, design, valid) {
    while (valid()) {
      const job = await api.getJob(id)
      if (!valid()) return null
      if (job.run_id !== id) throw new Error('Job identity mismatch.')
      emit({ optimization: { ...state.optimization, job } })
      if (job.status === 'succeeded') {
        const result = validateOptimizationResult(job)
        if (result.request.mode !== 'exploratory' || designKey(result.request.baseline) !== designKey(design) || designKey(result.baseline.design) !== designKey(design)) throw new Error('Optimization baseline mismatch.')
        return result
      }
      if (!['queued', 'running'].includes(job.status)) throw new Error(job.error || `Run ${job.status}.`)
      await wait(1500)
    }
    return null
  }
  const store = {
    subscribe: fn => { listeners.add(fn); return () => listeners.delete(fn) },
    getSnapshot: () => state,
    dismissDisplayError() {
      if (state.display.status === 'error') emit({ display: empty() })
    },
    setDesign(design) {
      const next = copy(design)
      if (next.camber_pct === 0) next.camber_pos_pct = 40
      if (JSON.stringify(next) === JSON.stringify(state.design)) return
      const jobId = state.optimization.job?.run_id
      if (jobId && state.optimization.status === 'running') api.cancelJob(jobId).catch(() => {})
      emit({ design: next, revision: state.revision + 1, selected: null,
        ...Object.fromEntries(stages.map(key => [key, { ...empty(), status: state.design ? 'stale' : 'idle' }])) })
    },
    analyze(type = 'physics', options = {}) {
      return run('display', async (design, valid) => {
        let result
        if (type === 'physics') result = await direct(design)
        else if (type === 'ml') result = checkEcho(await api.predict(design), design)
        else if (type === 'sweep') result = await api.sweep({ params: design, aoa_start: options.aoa_start ?? -10, aoa_end: options.aoa_end ?? 0, n_points: options.n_points ?? 21 })
        else if (type === '3d') result = await api.analyze3d(design)
        else throw new Error('Unsupported analysis.')
        if (valid() && type === 'physics') emit({ analysis: { status: 'ready', data: result, snapshot: design, revision: state.revision, requestId: state.display.requestId } })
        return { ...result, analysisType: type }
      })
    },
    explore() {
      return run('explore', async (design, valid) => {
        requireAnalysis()
        const rows = {}, errors = {}
        for (const key of VARIABLES) {
          if (!valid()) return null
          try { rows[key] = await api.sensitivity(key, 15, design) }
          catch (error) { errors[key] = error.message }
        }
        return { rows, errors }
      })
    },
    assist(bounds) {
      emit({ selected: null, verification: empty() })
      return run('assist', async (design, valid) => {
        requireAnalysis()
        const baseline = checkEcho(await api.predict(design), design)
        const candidates = [], errors = []
        for (const next of nearbyDesigns(design, bounds)) {
          if (!valid()) return null
          try {
            const prediction = checkEcho(await api.predict(next), next)
            if (prediction.metrics.drag_N < baseline.metrics.drag_N && prediction.metrics.downforce_N >= baseline.metrics.downforce_N)
              candidates.push({ id: `ai-${candidates.length + 1}`, design: next, prediction })
          } catch (error) { errors.push({ design: next, error: error.message }) }
        }
        return { baseline, candidates: candidates.sort((a, b) => a.prediction.metrics.drag_N - b.prediction.metrics.drag_N).slice(0, 3), errors }
      })
    },
    optimize(bounds, budget, seed) {
      if (state.optimization.status === 'running') return Promise.resolve(null)
      emit({ selected: null, verification: empty() })
      return run('optimization', async (design, valid) => {
        requireAnalysis()
        const payload = { ...makeOptimizationRequest(design, bounds, budget, seed), mode: 'exploratory', search: 'incidence-grid' }
        const submitted = await api.submitJob({ operation: 'optimization', payload })
        if (!valid()) { await api.cancelJob(submitted.run_id); return null }
        emit({ optimization: { ...state.optimization, job: submitted } })
        return pollOptimization(submitted.run_id, design, valid)
      })
    },
    refreshOptimization() {
      const saved = state.optimization
      if (!saved.job?.run_id || saved.revision !== state.revision || saved.status === 'running') return Promise.resolve(null)
      return run('optimization', (design, valid) => {
        emit({ optimization: { ...state.optimization, job: saved.job } })
        return pollOptimization(saved.job.run_id, design, valid)
      })
    },
    cancel() {
      const id = state.optimization.job?.run_id
      if (id) return api.cancelJob(id)
      return Promise.resolve()
    },
    select(source, id) {
      const slot = state[source]
      const candidate = slot?.status === 'ready' && slot.data.candidates.find(item => item.id === id)
      if (!candidate) throw new Error('Candidate is stale or unavailable.')
      emit({ selected: { source, ...copy(candidate), revision: state.revision }, verification: empty() })
    },
    verify() {
      const selected = state.selected && copy(state.selected)
      return run('verification', async (design, valid) => {
        requireAnalysis()
        if (!selected) throw new Error('Select a current AI or optimization candidate first.')
        const candidateDesign = { ...design, ...selected.design }
        const baseline = await direct(design)
        if (!valid()) return null
        const candidate = await direct(candidateDesign)
        if (!valid()) return null
        const comparison = await api.compare(design, candidateDesign)
        if (designKey(comparison.request?.baseline) !== designKey(design) || designKey(comparison.request?.candidate) !== designKey(candidateDesign)) throw new Error('Comparison design mismatch.')
        return { baseline, candidate, comparison, source: selected.source, candidateId: selected.id }
      })
    },
  }
  return store
}
