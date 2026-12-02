// FloatingInfoPanel.jsx — draggable floating holographic panel shell.
// Extracted from the 6 *InfoPanel.jsx components (Train/Optimize/Validate/
// Sensitivity/Dataset/About), which each reimplemented this identically:
// glass shell, corner brackets, cyan accent stripe, drag handle header with
// pulsing dot + title + badge + close button, scrollable body. Panels now
// only own their fetched data and body content.
import { useState, useEffect } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { X, GripHorizontal } from 'lucide-react'
import { SF } from './tokens'
import { useDraggablePosition } from './useDraggablePosition'

function Corner({ pos }) {
  return (
    <div style={{
      position: 'absolute',
      width: '8px', height: '8px',
      ...(pos.includes('top')  ? { top: 0 }    : { bottom: 0 }),
      ...(pos.includes('left') ? { left: 0 }   : { right: 0 }),
      borderColor: SF.cyanBright,
      borderStyle: 'solid',
      borderWidth: 0,
      ...(pos.includes('top')  ? { borderTopWidth: '1.5px' }    : { borderBottomWidth: '1.5px' }),
      ...(pos.includes('left') ? { borderLeftWidth: '1.5px' }   : { borderRightWidth: '1.5px' }),
      boxShadow: SF.glowSm,
    }} />
  )
}

export default function FloatingInfoPanel({ visible, title, badge, children }) {
  const [closed, setClosed] = useState(false)

  // Re-arm (undo a manual close) each time the section is (re)entered
  useEffect(() => { if (visible) setClosed(false) }, [visible])

  const { pos, onDragStart } = useDraggablePosition()
  const show = visible && !closed

  return (
    <AnimatePresence>
      {show && (
        <motion.div
          initial={{ opacity: 0, scale: 0.88, x: 10 }}
          animate={{ opacity: 1, scale: 1,    x: 0  }}
          exit={{    opacity: 0, scale: 0.9,  x: 6  }}
          transition={{ duration: 0.22, ease: SF.ease }}
          style={{
            position: 'fixed',
            left:     `${pos.x}px`,
            top:      `${pos.y}px`,
            zIndex:   30,
            width:    '320px',
            pointerEvents: 'auto',
            userSelect: 'none',
          }}
        >
          <div style={{
            position: 'relative',
            background: SF.bgPanel,
            border: `1px solid ${SF.border}`,
            borderRadius: '6px',
            backdropFilter: 'blur(28px)',
            WebkitBackdropFilter: 'blur(28px)',
            boxShadow: `${SF.glowSm}, 0 8px 50px rgba(0,0,0,0.75)`,
            overflow: 'hidden',
          }}>
            <Corner pos="top-left"     />
            <Corner pos="top-right"    />
            <Corner pos="bottom-left"  />
            <Corner pos="bottom-right" />

            {/* Top accent stripe */}
            <div style={{
              height: '2px',
              background: `linear-gradient(90deg, transparent, ${SF.cyan} 30%, ${SF.cyanBright} 50%, ${SF.cyan} 70%, transparent)`,
              boxShadow: SF.glowSm,
            }} />

            {/* Drag handle header */}
            <div
              onMouseDown={onDragStart}
              style={{
                display: 'flex', alignItems: 'center', gap: '8px',
                padding: '8px 12px 7px',
                borderBottom: `1px solid ${SF.borderDim}`,
                cursor: 'none',
              }}
            >
              <GripHorizontal size={10} color={SF.textMuted} style={{ flexShrink: 0, opacity: 0.55 }} />
              <div style={{
                width: '5px', height: '5px', borderRadius: '50%',
                background: SF.cyan, boxShadow: SF.glowSm,
                animation: 'sfPulse 1.8s ease-in-out infinite',
                flexShrink: 0,
              }} />
              <span style={{
                fontFamily: SF.fontMono, fontSize: '10px', fontWeight: 600,
                letterSpacing: '0.1em', color: SF.textSub, flex: 1,
              }}>
                {title}
              </span>
              {badge && (
                <span style={{
                  fontFamily: SF.fontMono, fontSize: '8px', color: SF.textMuted,
                  background: SF.cyanGhost, border: `1px solid ${SF.borderDim}`,
                  borderRadius: '3px', padding: '1px 5px', flexShrink: 0,
                }}>
                  {badge}
                </span>
              )}
              <button
                onClick={() => setClosed(true)}
                onMouseDown={e => e.stopPropagation()}
                style={{ background: 'none', border: 'none', cursor: 'none', color: SF.textMuted, padding: '2px', display: 'flex', flexShrink: 0 }}
                onMouseEnter={e => e.currentTarget.style.color = SF.cyan}
                onMouseLeave={e => e.currentTarget.style.color = SF.textMuted}
              >
                <X size={12} />
              </button>
            </div>

            {/* Scrollable body */}
            <div style={{ padding: '10px 12px 12px', maxHeight: '74vh', overflowY: 'auto' }}>
              {children}
            </div>
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  )
}
