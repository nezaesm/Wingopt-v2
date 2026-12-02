import { CandidateVerification } from './WorkflowControls'
// ValidateInfoPanel.jsx — Draggable floating holographic panel for §3 Validate
// Same visual language as TrainInfoPanel/OptimizeInfoPanel: glass shell, corner
// brackets, cyan accent stripe, pulsing header dot. Surfaces the L0 physics
// validation results (fetched via api.validateResults()) as an interactive
// floating window instead of the flat page it used to live on.
import { useState, useCallback, useEffect } from 'react'
import { ShieldCheck, Loader2 } from 'lucide-react'
import {
  ScatterChart, Scatter, XAxis, YAxis, CartesianGrid, Tooltip,
  ResponsiveContainer, ReferenceLine,
} from 'recharts'
import { PanelDivider } from './HolographicPanel'
import FloatingInfoPanel from './FloatingInfoPanel'
import { SF } from './tokens'
import { studyEvidence } from '../../api/studyEvidence.mjs'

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

function MetricRow({ label, value, unit, color = SF.cyan }) {
  return (
    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', padding: '4px 0' }}>
      <span style={{ fontFamily: SF.fontMono, fontSize: '9px', color: SF.textMuted, textTransform: 'uppercase', letterSpacing: '0.1em' }}>
        {label}
      </span>
      <div style={{ textAlign: 'right' }}>
        <span style={{ fontFamily: SF.fontMono, fontSize: '13px', fontWeight: 600, color, textShadow: `0 0 10px ${color}44` }}>
          {value ?? '—'}
        </span>
        {unit && <span style={{ fontFamily: SF.fontMono, fontSize: '9px', color: SF.textMuted, marginLeft: '3px' }}>{unit}</span>}
      </div>
    </div>
  )
}

// ── Main panel ──────────────────────────────────────────────────────────────
export default function ValidateInfoPanel({ visible, workflow, workflowState }) {
  const [data,      setData]      = useState(null)
  const [error,     setError]     = useState('')
  const [selected,  setSelected]  = useState(null)
  const [rerunning, setRerunning] = useState(false)
  const [rerunError, setRerunError] = useState('')

  useEffect(() => {
    if (!visible || data) return
    const designs = studyEvidence.candidates.flatMap(c => c.points.map(p => {
      const baseline = studyEvidence.baseline.find(b => b.label === p.label)
      return { rank: c.id + ' / ' + p.label, baseline, candidate: p }
    }))
    setData({ designs }); setSelected(designs[0] ?? null)
  }, [visible, data])
  const handleRerun = useCallback(() => {
    setRerunError('Physical validation / CFD is unavailable. These are saved direct L0 comparisons; no new run was submitted.')
  }, [])
  const designs = data?.designs ?? []
  const scatterDF = designs.map(d => ({ physics: d.baseline.downforce_N, ml: d.candidate.downforce_N, rank: d.rank }))
  const maxAxis = scatterDF.length ? Math.max(...scatterDF.map(d => Math.max(d.physics, d.ml))) * 1.1 : 800

  return (
    <FloatingInfoPanel visible={visible} title="CHECK RESULTS" badge="L0 ESTIMATE · UNVALIDATED">
      <CandidateVerification workflow={workflow} state={workflowState} />
      <div style={{ color: SF.textMuted, fontFamily: SF.fontMono, fontSize: 9 }}>HISTORICAL STUDY - not the current design</div>
      {!data && !error && (
        <div style={{ fontFamily: SF.fontMono, fontSize: '9px', color: SF.textMuted, textAlign: 'center', padding: '16px 0' }}>
          LOADING VALIDATION…
        </div>
      )}

      {error && (
        <div style={{ fontFamily: SF.fontMono, fontSize: '9px', color: SF.red, textAlign: 'center', padding: '16px 0' }}>
          ⚠ {error}
        </div>
      )}

      {data && (
        <>
          <SectionHead label="STEP 8 — DIRECT L0 COMPARISONS" />
          <MetricRow label="Candidates" value={studyEvidence.candidates.length} />
          <MetricRow label="Conditions each" value={studyEvidence.baseline.length} />
          <MetricRow label="Checks" value={designs.length} />
          <MetricRow label="Physical validation" value="Unavailable" color={SF.amber} />

          <PanelDivider />

          <SectionHead label="BASELINE vs CANDIDATE — DOWNFORCE" />
          <ResponsiveContainer width="100%" height={160}>
            <ScatterChart margin={{ top: 4, right: 10, left: -6, bottom: 4 }}>
              <CartesianGrid stroke={SF.borderDim} strokeDasharray="3 3" strokeOpacity={0.4} />
              <XAxis type="number" dataKey="physics" domain={[0, maxAxis]}
                tick={{ fill: SF.textMuted, fontSize: 7, fontFamily: SF.fontMono }} />
              <YAxis type="number" dataKey="ml" domain={[0, maxAxis]}
                tick={{ fill: SF.textMuted, fontSize: 7, fontFamily: SF.fontMono }} />
              <Tooltip contentStyle={tooltipStyle} cursor={{ stroke: SF.cyanGhost }}
                formatter={(v, n) => [`${v.toFixed(0)} N`, n === 'physics' ? 'Baseline L0' : 'Candidate L0']} />
              <ReferenceLine stroke={SF.borderDim} strokeDasharray="4 4"
                segment={[{ x: 0, y: 0 }, { x: maxAxis, y: maxAxis }]} />
              <Scatter
                data={scatterDF}
                fillOpacity={0.85}
                r={3.5}
                shape={(p) => {
                  const isSel = selected?.rank === p.payload.rank
                  return (
                    <circle
                      cx={p.cx} cy={p.cy} r={isSel ? 6 : 3}
                      fill={isSel ? SF.cyanBright : SF.green}
                      stroke={isSel ? SF.cyan : 'transparent'}
                      strokeWidth={isSel ? 1.5 : 0}
                      style={{ cursor: 'pointer' }}
                      onClick={() => setSelected(designs.find(d => d.rank === p.payload.rank))}
                    />
                  )
                }}
              />
            </ScatterChart>
          </ResponsiveContainer>
          <div style={{ fontFamily: SF.fontMono, fontSize: '8px', color: SF.textMuted, marginTop: '2px' }}>
            Dashed line = equal baseline/candidate load. Click a dot to inspect the same operating condition.
          </div>

          {selected && (
            <>
              <PanelDivider />
              <SectionHead label={`DESIGN #${selected.rank} — BASELINE vs CANDIDATE`} />
              {[
                ['Downforce', selected.baseline?.downforce_N, selected.candidate?.downforce_N, 'N'],
                ['Drag',      selected.baseline?.drag_N,      selected.candidate?.drag_N,      'N'],
                ['DF / Drag', selected.baseline.downforce_N / selected.baseline.drag_N, selected.candidate.downforce_N / selected.candidate.drag_N, ''],
              ].map(([label, phys, ml, unit]) => (
                <div key={label} style={{ display: 'flex', justifyContent: 'space-between', padding: '3px 0', fontFamily: SF.fontMono, fontSize: '9px' }}>
                  <span style={{ color: SF.textMuted }}>{label}</span>
                  <span>
                    <span style={{ color: SF.green }}>{phys?.toFixed(2)}</span>
                    <span style={{ color: SF.textMuted }}> vs </span>
                    <span style={{ color: SF.cyanBright }}>{ml?.toFixed(2)}</span>
                    <span style={{ color: SF.textMuted }}> {unit}</span>
                  </span>
                </div>
              ))}
            </>
          )}

          <PanelDivider />

          <a href="/evidence/technical_report.md.txt" target="_blank" rel="noreferrer" style={{ fontFamily: SF.fontMono, fontSize: '8px', color: SF.cyan }}>Engineering report — model-relative results and limitations</a>
          <button
            onClick={handleRerun}
            disabled={rerunning}
            style={{
              width: '100%', display: 'flex', alignItems: 'center', justifyContent: 'center', gap: '6px',
              padding: '7px 0', marginTop: '2px',
              background: rerunning ? SF.cyanGhost : 'rgba(212,212,212,0.06)',
              border: `1px solid ${SF.border}`, borderRadius: '4px',
              fontFamily: SF.fontMono, fontSize: '9px', letterSpacing: '0.08em',
              color: SF.textSub, cursor: rerunning ? 'default' : 'pointer',
            }}
          >
            {rerunning ? <Loader2 size={11} className="animate-spin" /> : <ShieldCheck size={11} />}
            {rerunning ? 'RUNNING L0 VALIDATION…' : 'PHYSICAL VALIDATION — UNAVAILABLE'}
          </button>
          {rerunError && (
            <div style={{ fontFamily: SF.fontMono, fontSize: '8px', color: SF.red, marginTop: '4px', textAlign: 'center' }}>
              ⚠ {rerunError}
            </div>
          )}
        </>
      )}
    </FloatingInfoPanel>
  )
}
