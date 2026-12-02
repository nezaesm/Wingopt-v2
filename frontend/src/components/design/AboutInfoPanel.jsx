// AboutInfoPanel.jsx — Draggable floating holographic panel for §6 About
// Same visual language as TrainInfoPanel/etc. Static project overview — no
// API fetch needed — surfaced as a floating window instead of flat page.
import { PanelDivider } from './HolographicPanel'
import FloatingInfoPanel from './FloatingInfoPanel'
import { SF } from './tokens'

const PIPELINE = [
  { step: 1, label: 'Parameterize geometry',  color: SF.cyan },
  { step: 2, label: 'L0 numerical screening',        color: SF.cyan },
  { step: 3, label: 'LHS study (1,209 attempts)',     color: SF.cyan },
  { step: 4, label: 'Frozen GP predictions + study',     color: SF.amber },
  { step: 5, label: 'Live direct L0 NSGA-II search',        color: SF.amber },
  { step: 6, label: 'Direct L0 candidate checks',        color: SF.green },
  { step: 7, label: 'Local API + original UI',         color: SF.green },
]

const STACK = [
  { layer: 'Physics',  tech: 'L0-4 / induced-only VLM-1' },
  { layer: 'Dataset',  tech: 'LHS · 4 design inputs' },
  { layer: 'ML',       tech: 'Live GP · three-model study' },
  { layer: 'Optim.',   tech: 'pymoo · bounded live NSGA-II' },
  { layer: 'API',      tech: 'Flask REST · durable jobs' },
  { layer: 'Frontend', tech: 'React + R3F + Recharts' },
]

function SectionHead({ label }) {
  return (
    <div style={{ fontFamily: SF.fontMono, fontSize: '9px', color: SF.textMuted, marginBottom: '6px', letterSpacing: '0.1em' }}>
      {label}
    </div>
  )
}

export default function AboutInfoPanel({ visible }) {
  return (
    <FloatingInfoPanel visible={visible} title="PROJECT OVERVIEW" badge="LOCAL MVP">
      <SectionHead label="PIPELINE" />
      {PIPELINE.map(p => (
        <div key={p.step} style={{ display: 'flex', alignItems: 'center', gap: '8px', padding: '3px 0' }}>
          <span style={{
            fontFamily: SF.fontMono, fontSize: '8px', color: p.color,
            background: `${p.color}1a`, border: `1px solid ${p.color}44`,
            borderRadius: '3px', padding: '1px 5px', flexShrink: 0, width: '14px', textAlign: 'center',
          }}>{p.step}</span>
          <span style={{ fontFamily: SF.fontMono, fontSize: '9px', color: SF.textSub }}>{p.label}</span>
        </div>
      ))}

      <PanelDivider />

      <SectionHead label="STACK" />
      {STACK.map(row => (
        <div key={row.layer} style={{ display: 'flex', justifyContent: 'space-between', padding: '3px 0' }}>
          <span style={{ fontFamily: SF.fontMono, fontSize: '9px', color: SF.textMuted }}>{row.layer}</span>
          <span style={{ fontFamily: SF.fontMono, fontSize: '9px', color: SF.textSub }}>{row.tech}</span>
        </div>
      ))}

      <PanelDivider />

      <div style={{ fontFamily: SF.fontMono, fontSize: '8px', color: SF.textMuted, lineHeight: 1.6 }}>
        Unvalidated engineering workflow demonstration. Best archived direct NSGA-II candidate reduced nominal L0 drag by 0.4836% while retaining baseline downforce. Physical improvement remains unproven. Live GP predictions approximate L0; experimental VLM reports inviscid induced drag only. Live optimization uses L0. CFD remains unavailable.
      </div>
    </FloatingInfoPanel>
  )
}
