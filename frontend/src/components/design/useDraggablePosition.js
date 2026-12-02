// useDraggablePosition.js — shared drag state for floating panels.
// Extracted from the 6 *InfoPanel.jsx components, which all reimplemented
// this identically (right-side default position, mouse drag via window
// listeners). Single source of truth for that behavior now.
import { useState, useRef, useCallback, useEffect } from 'react'
import { SF } from './tokens'

export function useDraggablePosition() {
  const [pos, setPos] = useState(() => ({
    x: Math.max(24, (typeof window !== 'undefined' ? window.innerWidth : 1200) - 356),
    y: SF.navH + 32,
  }))
  const dragging = useRef(false)
  const startRef = useRef({ mx: 0, my: 0, px: 0, py: 0 })

  const onDragStart = useCallback((e) => {
    dragging.current = true
    startRef.current = { mx: e.clientX, my: e.clientY, px: pos.x, py: pos.y }
    e.preventDefault()
  }, [pos])

  const onDragMove = useCallback((e) => {
    if (!dragging.current) return
    setPos({
      x: startRef.current.px + (e.clientX - startRef.current.mx),
      y: startRef.current.py + (e.clientY - startRef.current.my),
    })
  }, [])

  const onDragEnd = useCallback(() => { dragging.current = false }, [])

  useEffect(() => {
    window.addEventListener('mousemove', onDragMove)
    window.addEventListener('mouseup',   onDragEnd)
    return () => {
      window.removeEventListener('mousemove', onDragMove)
      window.removeEventListener('mouseup',   onDragEnd)
    }
  }, [onDragMove, onDragEnd])

  return { pos, onDragStart }
}
