import evidence from '../data/studyEvidence.json'

// Read-only, source-hashed studies. These never invoke guarded public services.
export const studyEvidence = evidence
export function nominalPoint(candidate) {
  const point = candidate.points.find(p => p.velocity_ms === 41.67 && p.aoa_offset_deg === 0)
  if (!point || !Number.isFinite(point.downforce_N) || !(point.drag_N > 0)) throw new Error('Archived nominal point missing')
  return { ...point, efficiency: point.downforce_N / point.drag_N }
}
export function archivedModels() {
  return Object.fromEntries(evidence.surrogate.models.map(m => [m.name, { test: m.test.metrics, region: m.region_holdout.metrics }]))
}
export function archivedCandidates() {
  return evidence.candidates.map((c, idx) => ({ idx, id: c.id, params: c.design, pred: nominalPoint(c), points: c.points }))
}
export const studyReports = evidence.sources.filter(s => s.href)
