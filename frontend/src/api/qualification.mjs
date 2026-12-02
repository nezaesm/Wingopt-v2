export const OPTIMIZATION_CLOSED_REASON = 'Optimization is unavailable until an aerodynamic model is qualified. Historical results are diagnostic only.'

export function requireDiagnosticQualification(value, numericalStatus) {
  if (!value || value.policy_version !== 'gate1-v1'
    || value.numerical_status !== numericalStatus
    || value.applicability_status !== 'unqualified'
    || value.evidence_status !== 'unvalidated' || value.trusted !== false
    || value.optimization_eligible !== false
    || !Array.isArray(value.reasons) || !value.reasons.length
    || !value.reasons.every(reason => typeof reason?.code === 'string' && typeof reason?.message === 'string')) {
    throw new Error('Unsupported, rejected or missing aerodynamic qualification. No metrics were displayed.')
  }
  return value
}

export function qualificationLabel(value) {
  if (!value) return 'Physical applicability: UNQUALIFIED · historical evidence has no qualification record.'
  return `Physical applicability: ${value.applicability_status.toUpperCase()} · evidence: UNVALIDATED · diagnostic only.`
}
