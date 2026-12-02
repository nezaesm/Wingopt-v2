// DatasetInfoPanel.jsx — Draggable floating holographic panel for §5 Dataset
// Same visual language as TrainInfoPanel/etc. Surfaces training dataset
// statistics (api.datasetStats()) as a floating window instead of flat page.
import { useState, useEffect } from 'react'
import { PanelDivider } from './HolographicPanel'
import FloatingInfoPanel from './FloatingInfoPanel'
import { SF } from './tokens'
import { studyEvidence } from '../../api/studyEvidence.mjs'

const PARAM_LABELS = {
  camber_pct: 'Camber', camber_pos_pct: 'Camber pos', thickness_pct: 'Thickness',
  aoa_deg: 'AoA', flap_angle_deg: 'Flap angle', flap_chord_pct: 'Flap chord',
  aspect_ratio: 'Aspect ratio', endplate_h_pct: 'Endplate height',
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

export default function DatasetInfoPanel({ visible }) {
  const [stats,  setStats]  = useState(null)
  const [error,  setError]  = useState('')

  useEffect(() => {
    if (!visible || stats || error) return
    setStats({ n_rows: Object.values(studyEvidence.surrogate.splits).reduce((a, b) => a + b, 0) })
  }, [visible, stats, error])

  const s = stats?.stats ?? {}
  const outputs = ['downforce_N', 'drag_N', 'efficiency'].map(k => ({
    key: k,
    label: k === 'downforce_N' ? 'Downforce' : k === 'drag_N' ? 'Drag' : 'Efficiency',
    unit: k === 'efficiency' ? '' : 'N',
    mean: s[k]?.mean, min: s[k]?.min, max: s[k]?.max,
  }))
  const paramRanges = Object.entries(stats?.param_ranges ?? {})

  return (
    <FloatingInfoPanel visible={visible} title="TRAINING DATASET" badge="ARCHIVED L0-4">
      {!stats && !error && (
        <div style={{ fontFamily: SF.fontMono, fontSize: '9px', color: SF.textMuted, textAlign: 'center', padding: '16px 0' }}>
          LOADING DATASET…
        </div>
      )}

      {error && (
        <div style={{ fontFamily: SF.fontMono, fontSize: '9px', color: SF.red, textAlign: 'center', padding: '16px 0' }}>
          ⚠ {error}
        </div>
      )}

      {stats && (
        <>
          <SectionHead label="DATASET SUMMARY" />
          <MetricRow label="Eligible designs" value={stats.n_rows?.toLocaleString()} color={SF.cyanBright} />
          <MetricRow label="Input parameters" value="4" color={SF.cyan} />
          <MetricRow label="Sampling method" value="LHS + anchors" color={SF.cyan} />

          <PanelDivider />

          <SectionHead label="RETAINED ATTEMPTS" />
          <MetricRow label="All attempts" value={studyEvidence.surrogate.planned_attempts} />
          <MetricRow label="Failed / unconverged" value={studyEvidence.surrogate.planned_attempts - stats.n_rows} color={SF.amber} />
          <PanelDivider />
          <SectionHead label="DISJOINT DATA SPLITS" />
          {Object.entries(studyEvidence.surrogate.splits).map(([key, rows]) => <MetricRow key={key} label={key.replace(/_/g, ' ')} value={rows} />)}
          <div style={{ fontFamily: SF.fontMono, fontSize: '8px', color: SF.textMuted, marginTop: '4px' }}>
            Frozen Step 6 at nominal speed. Failed attempts retained; preprocessing fitted on training rows only. L0 labels are not experimental data. <a href="/evidence/step6_surrogate_study.md.txt" target="_blank" rel="noreferrer" style={{ color: SF.cyan }}>Study report</a>
          </div>
        </>
      )}
    </FloatingInfoPanel>
  )
}
