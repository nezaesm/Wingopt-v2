// OptimizeInfoPanel.jsx — Draggable floating holographic panel for §2 Optimize
// Same visual language as TrainInfoPanel/ResultsPanel: glass shell, corner
// brackets, cyan accent stripe, pulsing header dot. Surfaces the NSGA-II
// Pareto optimization results (fetched via api.optimizeResults()) as an
// interactive floating window instead of the flat page it used to live on.
import { useState, useEffect } from 'react'
import LiveOptimization from './LiveOptimization'
import {
  ScatterChart, Scatter, LineChart, Line, XAxis, YAxis,
  CartesianGrid, Tooltip, ResponsiveContainer,
} from 'recharts'
import { PanelDivider } from './HolographicPanel'
import FloatingInfoPanel from './FloatingInfoPanel'
import { SF } from './tokens'
import { archivedCandidates, studyEvidence } from '../../api/studyEvidence.mjs'

const PARAM_LABELS = {
  camber_pct: 'Camber', camber_pos_pct: 'Camber pos', thickness_pct: 'Thickness',
  aoa_deg: 'AoA', flap_angle_deg: 'Flap angle', flap_chord_pct: 'Flap chord',
  aspect_ratio: 'Aspect ratio', endplate_h_pct: 'Endplate height',
}
const PARAM_UNITS = {
  aoa_deg: '°', flap_angle_deg: '°',
  camber_pct: '%', camber_pos_pct: '%', thickness_pct: '%',
  endplate_h_pct: '%', flap_chord_pct: '%',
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

// ── Single metric row (local copy, matches ResultsPanel's MetricRow) ──────────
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

// ── Pareto scatter dot — color/opacity scaled by efficiency, click to select ──
function ParetoDot({ cx, cy, payload, selectedIdx, onSelect, maxEff }) {
  const isSel = selectedIdx === payload.idx
  const t = maxEff > 0 ? payload.efficiency / maxEff : 0
  const r = isSel ? 7 : 3.5
  return (
    <circle
      cx={cx} cy={cy} r={r}
      fill={isSel ? SF.cyanBright : SF.green}
      fillOpacity={isSel ? 1 : 0.3 + t * 0.6}
      stroke={isSel ? SF.cyan : 'transparent'}
      strokeWidth={isSel ? 2 : 0}
      style={{
        cursor: 'pointer',
        filter: isSel ? `drop-shadow(0 0 4px ${SF.cyan})` : 'none',
        transition: 'r 0.15s',
      }}
      onClick={() => onSelect(payload)}
    />
  )
}

// ── Main panel ──────────────────────────────────────────────────────────────
export default function OptimizeInfoPanel({ visible, caseDefinition, params, workflow, workflowState, onVerify }) {
  const [results,   setResults]   = useState(null)
  const [error,     setError]     = useState('')
  const [selected,  setSelected]  = useState(null)
  // Fetch once, lazily, the first time the panel becomes visible
  useEffect(() => {
    if (!visible || results || error) return
    try { setResults({ candidates: archivedCandidates() }) } catch (e) { setError(e.message) }
  }, [visible, results, error])

  const scatterData = (results?.candidates ?? []).map(c => ({ ...c, drag: c.pred.drag_N, downforce: c.pred.downforce_N, efficiency: c.pred.efficiency }))
  const maxEff = scatterData.length ? Math.max(...scatterData.map(d => d.efficiency)) : 1
  const inspected = selected ?? scatterData[0]
  const convData = (inspected?.points ?? []).map(p => ({
    gen: p.label, bestDF: p.downforce_N, bestEff: p.downforce_N / p.drag_N,
  }))

  return (
    <FloatingInfoPanel visible={visible} title="FIND IMPROVEMENTS" badge="L0 ESTIMATE / HISTORY">
      <LiveOptimization caseDefinition={caseDefinition} params={params} workflow={workflow} workflowState={workflowState} onVerify={onVerify} />
      {!results && !error && (
        <div style={{ fontFamily: SF.fontMono, fontSize: '9px', color: SF.textMuted, textAlign: 'center', padding: '16px 0' }}>
          LOADING PARETO RESULTS…
        </div>
      )}

      {error && !results && (
        <div style={{ fontFamily: SF.fontMono, fontSize: '9px', color: SF.red, textAlign: 'center', padding: '16px 0' }}>
          ⚠ {error}
        </div>
      )}

      {results && (
        <>
          {/* Pareto scatter */}
          <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: '6px' }}>
            <SectionHead label="SELECTED CANDIDATES — NOMINAL L0" />
            <span style={{
              fontFamily: SF.fontMono, fontSize: '8px', color: SF.textMuted,
              background: SF.cyanGhost, border: `1px solid ${SF.borderDim}`,
              borderRadius: '3px', padding: '1px 5px', flexShrink: 0, marginLeft: '6px',
            }}>
              {scatterData.length}
            </span>
          </div>
          <ResponsiveContainer width="100%" height={160}>
            <ScatterChart margin={{ top: 4, right: 8, bottom: 14, left: -12 }}>
              <CartesianGrid stroke={SF.borderDim} strokeDasharray="3 3" strokeOpacity={0.4} />
              <XAxis
                dataKey="drag" name="Drag" type="number"
                tick={{ fill: SF.textMuted, fontSize: 7, fontFamily: SF.fontMono }}
                label={{ value: 'Drag (N)', position: 'insideBottom', offset: -6, fill: SF.textMuted, fontSize: 7, fontFamily: SF.fontMono }}
              />
              <YAxis
                dataKey="downforce" name="Downforce" type="number"
                tick={{ fill: SF.textMuted, fontSize: 7, fontFamily: SF.fontMono }}
              />
              <Tooltip
                contentStyle={tooltipStyle}
                cursor={{ stroke: SF.cyanDim, strokeWidth: 1, strokeDasharray: '3 3' }}
                content={({ active, payload }) => {
                  if (!active || !payload?.[0]) return null
                  const d = payload[0].payload
                  return (
                    <div style={tooltipStyle}>
                      <div style={{ color: SF.cyanBright, fontWeight: 600, marginBottom: '2px' }}>Design #{d.idx + 1}</div>
                      <div>Downforce: {d.downforce.toFixed(0)} N</div>
                      <div>Drag: {d.drag.toFixed(1)} N</div>
                      <div>Efficiency: {d.efficiency.toFixed(2)}</div>
                    </div>
                  )
                }}
              />
              <Scatter
                data={scatterData}
                shape={(props) => (
                  <ParetoDot {...props} selectedIdx={selected?.idx} onSelect={setSelected} maxEff={maxEff} />
                )}
              />
            </ScatterChart>
          </ResponsiveContainer>
          <div style={{ fontFamily: SF.fontMono, fontSize: '8px', color: SF.textMuted, marginTop: '2px' }}>
            Archived candidates at 41.67 m/s, zero AoA offset. Brighter dot = higher downforce/drag. Click to inspect.
          </div>

          <PanelDivider />

          {/* Convergence chart */}
          <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '6px' }}>
            <SectionHead label="SELECTED CANDIDATE — 9 CONDITIONS" />
            <div style={{ display: 'flex', gap: '8px' }}>
              {[
                { label: '|Downforce|', color: SF.cyan  },
                { label: 'Efficiency',  color: SF.green },
              ].map(({ label, color }) => (
                <div key={label} style={{ display: 'flex', alignItems: 'center', gap: '3px' }}>
                  <div style={{ width: '10px', height: '1.5px', background: color }} />
                  <span style={{ fontFamily: SF.fontMono, fontSize: '7px', color: SF.textMuted }}>{label}</span>
                </div>
              ))}
            </div>
          </div>
          <ResponsiveContainer width="100%" height={120}>
            <LineChart data={convData} margin={{ top: 4, right: 4, bottom: 14, left: -14 }}>
              <CartesianGrid stroke={SF.borderDim} strokeDasharray="3 3" strokeOpacity={0.4} />
              <XAxis
                dataKey="gen"
                tick={{ fill: SF.textMuted, fontSize: 7, fontFamily: SF.fontMono }}
                label={{ value: 'speed / AoA offset', position: 'insideBottom', offset: -6, fill: SF.textMuted, fontSize: 7, fontFamily: SF.fontMono }}
              />
              <YAxis yAxisId="df"  orientation="left"  tick={{ fill: SF.textMuted, fontSize: 7, fontFamily: SF.fontMono }} />
              <YAxis yAxisId="eff" orientation="right" tick={{ fill: SF.textMuted, fontSize: 7, fontFamily: SF.fontMono }} />
              <Tooltip
                contentStyle={tooltipStyle}
                labelFormatter={v => v}
                formatter={(value, name) => [Number(value).toFixed(2), name]}
                cursor={{ stroke: SF.cyanDim, strokeWidth: 1, strokeDasharray: '3 3' }}
              />
              <Line yAxisId="df"  type="monotone" dataKey="bestDF"  name="|Downforce| N" stroke={SF.cyan}  dot={false} strokeWidth={1.5} />
              <Line yAxisId="eff" type="monotone" dataKey="bestEff" name="Efficiency"     stroke={SF.green} dot={false} strokeWidth={1.5} />
            </LineChart>
          </ResponsiveContainer>

          <PanelDivider />

          {/* Run stats */}
          <SectionHead label="FROZEN BENCHMARK" />
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0 8px' }}>
            <MetricRow label="Proposals" value={studyEvidence.optimization.methods.reduce((n, m) => n + m.proposals, 0).toLocaleString()} color={SF.cyan} />
            <MetricRow label="Direct rechecks" value={studyEvidence.optimization.methods.reduce((n, m) => n + m.rechecks, 0)} color={SF.amber} />
          </div>

          {/* Selected design detail */}
          {selected ? (
            <>
              <PanelDivider />
              <SectionHead label={`DESIGN #${selected.idx + 1} — PARAMETERS`} />
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0 8px' }}>
                {Object.entries(selected.params || {}).map(([k, v]) => (
                  <MetricRow
                    key={k}
                    label={PARAM_LABELS[k] || k.replace(/_/g, ' ')}
                    value={typeof v === 'number' ? v.toFixed(2) : v}
                    unit={PARAM_UNITS[k]}
                    color={SF.textSub}
                  />
                ))}
              </div>

              <PanelDivider />
              <SectionHead label="DIRECT L0 — NOMINAL PERFORMANCE" />
              <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '0 8px' }}>
                <MetricRow label="Downforce"  value={selected.pred?.downforce_N !== undefined ? Math.abs(selected.pred.downforce_N).toFixed(0) : '—'} unit="N" color={SF.cyan} />
                <MetricRow label="Drag"       value={selected.pred?.drag_N?.toFixed(1)} unit="N" color={SF.amber} />
                <MetricRow label="Efficiency" value={selected.pred?.efficiency?.toFixed(2)} color={SF.green} />
                <MetricRow label="Cl/Cd"      value={selected.pred?.Cl_Cd?.toFixed(2)} color={SF.textSub} />
                <MetricRow label="Cl"         value={selected.pred?.Cl?.toFixed(4)} color={SF.textSub} />
                <MetricRow label="Cd"         value={selected.pred?.Cd?.toFixed(5)} color={SF.textSub} />
              </div>
              <div style={{ marginTop: '4px', fontFamily: SF.fontMono, fontSize: '8px', color: SF.textMuted, lineHeight: 1.5 }}>
                Direct L0 values, model-relative only. This selected subset is not the complete Pareto front. Unexported coefficients are shown as unavailable.
              </div>
            </>
          ) : (
            <div style={{ marginTop: '4px', fontFamily: SF.fontMono, fontSize: '8px', color: SF.textMuted, textAlign: 'center', padding: '4px 0' }}>
              Click a candidate above to inspect its design. GP full-cost benefit was not demonstrated.
            </div>
          )}

          <PanelDivider />

          <a href="/evidence/step7_optimization_study.md.txt" target="_blank" rel="noreferrer" style={{ fontFamily: SF.fontMono, fontSize: '8px', color: SF.cyan }}>Benchmark report</a>

        </>
      )}
    </FloatingInfoPanel>
  )
}
