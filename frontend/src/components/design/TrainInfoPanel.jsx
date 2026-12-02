import { AIAssist } from './WorkflowControls'
// TrainInfoPanel.jsx — Surfaces the ML surrogate model metrics (already
// fetched via api.modelMetrics()) as an interactive floating window.
// Shell (glass panel, drag, corner brackets, header) lives in FloatingInfoPanel.
import { useState, useEffect } from 'react'
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Cell,
} from 'recharts'
import { PanelDivider } from './HolographicPanel'
import FloatingInfoPanel from './FloatingInfoPanel'
import { SF } from './tokens'
import { archivedModels, studyEvidence } from '../../api/studyEvidence.mjs'

const MODELS        = ['xgboost', 'gp', 'mlp']
const MODEL_COLORS  = { xgboost: SF.cyan, gp: SF.green, mlp: SF.amber }
const MODEL_LABELS  = { xgboost: 'XGBoost', gp: 'Gaussian Process', mlp: 'MLP' }
const TARGETS        = ['Cl', 'Cd', 'Cl_Cd', 'downforce_N', 'drag_N', 'efficiency']
const TARGET_LABELS  = { Cl: 'Cl', Cd: 'Cd', Cl_Cd: 'Cl/Cd', downforce_N: 'DF', drag_N: 'Drag', efficiency: 'Eff' }

const ARCH = MODELS.map(key => ({ key, name: MODEL_LABELS[key], arch: 'Region holdout: downforce RMSE', time: studyEvidence.surrogate.models.find(m => m.name === key).region_holdout.metrics.downforce_N.rmse.toFixed(2) + ' N' }))

function grade(r2) {
  if (r2 > 0.97) return { label: 'EXCELLENT', color: SF.green }
  if (r2 > 0.92) return { label: 'VERY GOOD', color: SF.cyan }
  if (r2 > 0.85) return { label: 'GOOD',      color: SF.amber }
  return { label: 'FAIR', color: SF.red }
}

const tooltipStyle = {
  background:   'rgba(1,4,8,0.96)',
  border:       `1px solid ${SF.border}`,
  borderRadius: '4px',
  fontFamily:   SF.fontMono,
  fontSize:     '8px',
  color:        SF.textSub,
  padding:      '5px 8px',
  boxShadow:    'none',
}

function SectionHead({ label }) {
  return (
    <div style={{ fontFamily: SF.fontMono, fontSize: '9px', color: SF.textMuted, marginBottom: '6px', letterSpacing: '0.1em' }}>
      {label}
    </div>
  )
}

// ── Per-model score row — name, grade chip, R² progress bar, RMSE ─────────────
function ModelRow({ modelKey, metrics }) {
  const r2    = metrics?.[modelKey]?.test?.downforce_N?.r2
  const rmse  = metrics?.[modelKey]?.test?.downforce_N?.rmse
  const color = MODEL_COLORS[modelKey]
  const g     = grade(r2)
  return (
    <div style={{ marginBottom: '9px' }}>
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '3px' }}>
        <span style={{ fontFamily: SF.fontMono, fontSize: '10px', fontWeight: 600, color }}>{MODEL_LABELS[modelKey]}</span>
        <span style={{
          fontFamily: SF.fontMono, fontSize: '7px', color: g.color,
          background: `${g.color}1a`, border: `1px solid ${g.color}44`,
          borderRadius: '3px', padding: '1px 5px', letterSpacing: '0.08em',
        }}>{g.label}</span>
      </div>
      <div style={{ position: 'relative', height: '3px', borderRadius: '2px', background: SF.cyanGhost, marginBottom: '3px' }}>
        <div style={{
          position: 'absolute', left: 0, top: 0, height: '100%',
          width: `${Math.max(0, Math.min(100, r2 * 100))}%`, borderRadius: '2px',
          background: color, boxShadow: SF.glowSm,
        }} />
      </div>
      <div style={{ display: 'flex', justifyContent: 'space-between' }}>
        <span style={{ fontFamily: SF.fontMono, fontSize: '9px', color }}>{r2.toFixed(4)} R²</span>
        <span style={{ fontFamily: SF.fontMono, fontSize: '8px', color: SF.textMuted }}>RMSE {rmse.toFixed(4)} N</span>
      </div>
    </div>
  )
}

// ── Main panel ──────────────────────────────────────────────────────────────
export default function TrainInfoPanel({ visible, workflow, workflowState, caseDefinition, onNext, onVerify }) {
  const [metrics, setMetrics] = useState(null)
  const [error,   setError]   = useState('')

  // Fetch once, lazily, the first time the panel becomes visible
  useEffect(() => {
    if (!visible || metrics || error) return
    try { setMetrics(archivedModels()) } catch (e) { setError(e.message) }
  }, [visible, metrics, error])

  const r2Data = TARGETS.map(t => {
    const row = { target: TARGET_LABELS[t] }
    MODELS.forEach(m => { row[m] = metrics?.[m]?.test?.[t]?.r2 ?? null })
    return row
  })

  const shap = Object.entries(metrics?.shap_importance || {}).slice(0, 6).map(([k, v]) => ({
    feature: k.replace(/_/g, ' '),
    importance: parseFloat(Number(v).toFixed(4)),
  }))

  return (
    <FloatingInfoPanel visible={visible} title="AI ASSIST / MODELS" badge="MODEL-RELATIVE GP">
      <AIAssist workflow={workflow} state={workflowState} caseDefinition={caseDefinition} onNext={onNext} onVerify={onVerify} />
      <div style={{ color: SF.textMuted, fontFamily: SF.fontMono, fontSize: 9 }}>HISTORICAL STUDY - not the current design</div>
      {!metrics && !error && (
        <div style={{ fontFamily: SF.fontMono, fontSize: '9px', color: SF.textMuted, textAlign: 'center', padding: '16px 0' }}>
          LOADING METRICS…
        </div>
      )}

      {error && (
        <div style={{ fontFamily: SF.fontMono, fontSize: '9px', color: SF.red, textAlign: 'center', padding: '16px 0' }}>
          ⚠ {error}
        </div>
      )}

      {metrics && (
        <>
          {/* Per-model scores */}
          <SectionHead label="TEST DOWNFORCE — L0 AGREEMENT" />
          {MODELS.map(m => <ModelRow key={m} modelKey={m} metrics={metrics} />)}

          <PanelDivider />

          {/* Per-target R² bar chart */}
          <SectionHead label="TEST R² PER TARGET — L0 LABELS" />
          <ResponsiveContainer width="100%" height={140}>
            <BarChart data={r2Data} layout="vertical" margin={{ top: 2, right: 6, bottom: 2, left: -14 }}>
              <CartesianGrid stroke={SF.borderDim} strokeDasharray="3 3" strokeOpacity={0.4} horizontal={false} />
              <XAxis type="number" domain={[0, 1]} tick={{ fill: SF.textMuted, fontSize: 7, fontFamily: SF.fontMono }} />
              <YAxis type="category" dataKey="target" width={44}
                tick={{ fill: SF.textMuted, fontSize: 7, fontFamily: SF.fontMono }} />
              <Tooltip contentStyle={tooltipStyle} cursor={{ fill: SF.cyanGhost }} />
              {MODELS.map(m => (
                <Bar key={m} dataKey={m} name={MODEL_LABELS[m]} fill={MODEL_COLORS[m]} opacity={0.85} radius={[0, 2, 2, 0]} />
              ))}
            </BarChart>
          </ResponsiveContainer>
          <div style={{ display: 'flex', gap: '10px', marginTop: '4px', justifyContent: 'center', flexWrap: 'wrap' }}>
            {MODELS.map(m => (
              <div key={m} style={{ display: 'flex', alignItems: 'center', gap: '3px' }}>
                <div style={{ width: '8px', height: '1.5px', background: MODEL_COLORS[m] }} />
                <span style={{ fontFamily: SF.fontMono, fontSize: '7px', color: SF.textMuted }}>{MODEL_LABELS[m]}</span>
              </div>
            ))}
          </div>

          {shap.length > 0 && (
            <>
              <PanelDivider />
              <SectionHead label="WHAT DRIVES PERFORMANCE (SHAP)" />
              <ResponsiveContainer width="100%" height={140}>
                <BarChart data={shap} layout="vertical" margin={{ top: 2, right: 6, bottom: 2, left: -14 }}>
                  <CartesianGrid stroke={SF.borderDim} strokeDasharray="3 3" strokeOpacity={0.4} horizontal={false} />
                  <XAxis type="number" tick={{ fill: SF.textMuted, fontSize: 7, fontFamily: SF.fontMono }} />
                  <YAxis type="category" dataKey="feature" width={74}
                    tick={{ fill: SF.textMuted, fontSize: 7, fontFamily: SF.fontMono }} />
                  <Tooltip contentStyle={tooltipStyle} cursor={{ fill: SF.cyanGhost }} />
                  <Bar dataKey="importance" name="SHAP importance" radius={[0, 2, 2, 0]}>
                    {shap.map((_, i) => (
                      <Cell key={i} fill={SF.cyan} fillOpacity={1 - i * 0.11} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </>
          )}

          <PanelDivider />

          {/* Architecture summary */}
          <SectionHead label="REGION HOLDOUT — L0 ERROR" />
          {ARCH.map(row => (
            <div key={row.key} style={{ display: 'flex', alignItems: 'baseline', justifyContent: 'space-between', padding: '3px 0' }}>
              <div style={{ display: 'flex', flexDirection: 'column' }}>
                <span style={{ fontFamily: SF.fontMono, fontSize: '9px', color: MODEL_COLORS[row.key] }}>{row.name}</span>
                <span style={{ fontFamily: SF.fontMono, fontSize: '8px', color: SF.textMuted }}>{row.arch}</span>
              </div>
              <span style={{
                fontFamily: SF.fontMono, fontSize: '8px', color: SF.green,
                background: 'rgba(0,255,136,0.08)', border: '1px solid rgba(0,255,136,0.22)',
                borderRadius: '3px', padding: '1px 5px',
              }}>{row.time}</span>
            </div>
          ))}
          <div style={{ marginTop: '6px', fontFamily: SF.fontMono, fontSize: '8px', color: SF.textMuted, lineHeight: 1.5 }}>
            Archived Step 6; GP selected using validation data only. Live ML stays unavailable. These scores measure agreement with L0, not physical accuracy. <a href="/evidence/step6_surrogate_study.md.txt" target="_blank" rel="noreferrer" style={{ color: SF.cyan }}>Study report</a>
          </div>
        </>
      )}
    </FloatingInfoPanel>
  )
}
