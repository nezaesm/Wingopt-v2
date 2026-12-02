// SensitivityInfoPanel.jsx — Draggable floating holographic panel for §4 Sensitivity
// Same visual language as TrainInfoPanel/OptimizeInfoPanel/ValidateInfoPanel.
// Surfaces the OAT sensitivity sweep (api.sensitivityAll()) as a tornado
// ranking plus a per-parameter effect curve, floating instead of flat page.
import { useState, useEffect } from 'react'
import {
  LineChart, Line, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer,
} from 'recharts'
import { PanelDivider } from './HolographicPanel'
import FloatingInfoPanel from './FloatingInfoPanel'
import { SF } from './tokens'
import { api } from '../../api/client'
import { WorkflowButton, WorkflowStatus } from './WorkflowControls'
import { qualificationLabel } from '../../api/qualification.mjs'

const PARAM_LABELS = {
  aoa_deg: 'AoA', flap_angle_deg: 'Flap angle', camber_pct: 'Camber',
  thickness_pct: 'Thickness', aspect_ratio: 'Aspect ratio', flap_chord_pct: 'Flap chord',
  camber_pos_pct: 'Camber pos', endplate_h_pct: 'Endplate height',
}
const PARAM_UNITS = {
  aoa_deg: '°', flap_angle_deg: '°', camber_pct: '%', thickness_pct: '%',
  aspect_ratio: '', flap_chord_pct: '%', camber_pos_pct: '%', endplate_h_pct: '%',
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

export default function SensitivityInfoPanel({ visible, workflow, workflowState, onNext }) {
  const slot = workflowState.explore
  const allData = slot.data?.rows
  const error = slot.error
  const [active, setActive] = useState('aoa_deg')

  const parameters = Object.keys(allData || {}).filter(key => key !== 'qualification')
  const tornado = parameters.map(p => {
    const d = allData?.[p]
    if (!d) return { param: p, range: 0 }
    return { param: p, range: parseFloat((Math.max(...d.efficiency) - Math.min(...d.efficiency)).toFixed(2)) }
  }).sort((a, b) => b.range - a.range)
  const maxRange = tornado[0]?.range || 1

  const curr = allData?.[active]
  const chartData = curr ? curr.values.map((v, i) => ({
    param:      parseFloat(v.toFixed(2)),
    downforce:  curr.downforce[i] - workflowState.analysis.data.metrics.downforce_N,
    efficiency: curr.efficiency[i] - workflowState.analysis.data.metrics.efficiency,
  })) : []

  return (
    <FloatingInfoPanel visible={visible} title="SENSITIVITY" badge="CURRENT WING OAT">
      <WorkflowStatus slot={slot} />
      <WorkflowButton disabled={workflowState.analysis.status !== 'ready' || slot.status === 'running'} onClick={() => workflow.explore()}>Explore current wing</WorkflowButton>
      <WorkflowButton onClick={onNext}>AI Assist</WorkflowButton>
      {Object.entries(slot.data?.errors || {}).map(([key, message]) => <p key={key} style={{ color: SF.amber }}>{PARAM_LABELS[key]}: {message}</p>)}
      {workflowState.analysis.status !== 'ready' && <p>Analyze the current wing with direct L0 first.</p>}
      {allData && <p>Other variables held at current design. Current baseline: downforce {workflowState.analysis.data.metrics.downforce_N.toFixed(3)} N, drag {workflowState.analysis.data.metrics.drag_N.toFixed(3)} N. Unvalidated L0 diagnostics.</p>}
      {slot.status === 'running' && (
        <div style={{ fontFamily: SF.fontMono, fontSize: '9px', color: SF.textMuted, textAlign: 'center', padding: '16px 0' }}>
          RUNNING SWEEP…
        </div>
      )}

      {error && (
        <div style={{ fontFamily: SF.fontMono, fontSize: '9px', color: SF.red, textAlign: 'center', padding: '16px 0' }}>
          ⚠ {error}
        </div>
      )}

      {allData && (
        <>
          <p style={{ fontFamily: SF.fontMono, fontSize: '9px', color: SF.amber }}>{qualificationLabel(curr?.qualification || workflowState.analysis.data?.qualification)}</p>
          <SectionHead label="PARAMETER LEVERAGE" />
          <div style={{ display: 'flex', flexDirection: 'column', gap: '3px' }}>
            {tornado.map(({ param, range }, idx) => {
              const isActive = active === param
              const barPct = maxRange > 0 ? (range / maxRange) * 100 : 0
              return (
                <button
                  key={param}
                  onClick={() => setActive(param)}
                  style={{
                    display: 'flex', alignItems: 'center', gap: '6px',
                    padding: '3px 4px', borderRadius: '3px',
                    background: isActive ? SF.cyanFaint : 'transparent',
                    border: `1px solid ${isActive ? SF.borderBright : 'transparent'}`,
                    cursor: 'pointer', textAlign: 'left',
                  }}
                >
                  <span style={{ fontFamily: SF.fontMono, fontSize: '8px', color: isActive ? SF.cyanBright : SF.textMuted, width: '10px', flexShrink: 0 }}>
                    {idx + 1}
                  </span>
                  <span style={{ fontFamily: SF.fontMono, fontSize: '8px', color: isActive ? SF.textPrimary : SF.textSub, width: '68px', flexShrink: 0, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {PARAM_LABELS[param]}
                  </span>
                  <div style={{ flex: 1, height: '4px', borderRadius: '2px', background: SF.cyanGhost }}>
                    <div style={{
                      width: `${barPct}%`, height: '100%', borderRadius: '2px',
                      background: isActive ? SF.cyanBright : SF.textMuted,
                    }} />
                  </div>
                  <span style={{ fontFamily: SF.fontMono, fontSize: '8px', color: isActive ? SF.cyanBright : SF.textMuted, width: '28px', textAlign: 'right', flexShrink: 0 }}>
                    {range.toFixed(1)}
                  </span>
                </button>
              )
            })}
          </div>

          <PanelDivider />

          <SectionHead label={`${PARAM_LABELS[active]?.toUpperCase()} — EFFECT CURVE`} />
          <ResponsiveContainer width="100%" height={150}>
            <LineChart data={chartData} margin={{ top: 4, right: 10, left: -14, bottom: 4 }}>
              <CartesianGrid stroke={SF.borderDim} strokeDasharray="3 3" strokeOpacity={0.4} />
              <XAxis dataKey="param" tickFormatter={v => `${v}${PARAM_UNITS[active]}`}
                tick={{ fill: SF.textMuted, fontSize: 7, fontFamily: SF.fontMono }} />
              <YAxis yAxisId="df" tick={{ fill: SF.textMuted, fontSize: 7, fontFamily: SF.fontMono }} />
              <YAxis yAxisId="eff" orientation="right" tick={{ fill: SF.textMuted, fontSize: 7, fontFamily: SF.fontMono }} />
              <Tooltip contentStyle={tooltipStyle} cursor={{ stroke: SF.cyanGhost }} />
              <Line yAxisId="df"  dataKey="downforce"  stroke={SF.cyanBright} strokeWidth={1.5} dot={false} name="Δ Downforce N" />
              <Line yAxisId="eff" dataKey="efficiency" stroke={SF.green} strokeWidth={1.5} dot={false} name="Δ Efficiency" />
            </LineChart>
          </ResponsiveContainer>
          <div style={{ display: 'flex', gap: '10px', marginTop: '4px', justifyContent: 'center' }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '3px' }}>
              <div style={{ width: '8px', height: '1.5px', background: SF.cyanBright }} />
              <span style={{ fontFamily: SF.fontMono, fontSize: '7px', color: SF.textMuted }}>Δ Downforce vs current</span>
            </div>
            <div style={{ display: 'flex', alignItems: 'center', gap: '3px' }}>
              <div style={{ width: '8px', height: '1.5px', background: SF.green }} />
              <span style={{ fontFamily: SF.fontMono, fontSize: '7px', color: SF.textMuted }}>Δ Efficiency vs current</span>
            </div>
          </div>
        </>
      )}
    </FloatingInfoPanel>
  )
}
