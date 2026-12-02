import React, { useState, useEffect, useRef, useCallback, useSyncExternalStore } from 'react'
import { createWorkflow } from './api/workflow.mjs'
import { gsap } from 'gsap'
import { ScrollTrigger } from 'gsap/ScrollTrigger'
import { ScrollToPlugin } from 'gsap/ScrollToPlugin'
import { api } from './api/client'
import { useCursorBg } from './hooks/useCursorBg'
import { useInputHandler } from './hooks/useInputHandler'
import Cursor from './components/Cursor'
import FloatingNav from './components/FloatingNav'
import IntroPage from './pages/Intro'
import DesignPage from './pages/Design'
import SciFiScene from './components/design/SciFiScene'
import SectionShell from './components/SectionShell'
import ConstructionPage from './components/ConstructionPage'
import TrainInfoPanel from './components/design/TrainInfoPanel'
import OptimizeInfoPanel from './components/design/OptimizeInfoPanel'
import ValidateInfoPanel from './components/design/ValidateInfoPanel'
import SensitivityInfoPanel from './components/design/SensitivityInfoPanel'
import DatasetInfoPanel from './components/design/DatasetInfoPanel'
import AboutInfoPanel from './components/design/AboutInfoPanel'

gsap.registerPlugin(ScrollTrigger, ScrollToPlugin)

const SECTION_COUNT = 8

// Geometry controls and baseline are supplied by /design/case.
const BASELINE_3D = {
  taper_ratio: 1, sweep_deg: 0, twist_deg: 0,
  ride_height_pct: null, flap_gap_pct: 0,
};

// ── Main experience (after intro) ─────────────────────────────────────────────
function MainExperience() {
  useCursorBg()

  const [caseDefinition, setCaseDefinition] = useState(null)
  const [geometryError, setGeometryError] = useState("")
  const geometryRequest = useRef(0)

  // Design state
  const [workflow] = useState(() => createWorkflow(api))
  const workflowState = useSyncExternalStore(workflow.subscribe, workflow.getSnapshot)
  const params = workflowState.design
  const setParams = useCallback(value => workflow.setDesign(typeof value === 'function' ? value(workflow.getSnapshot().design) : value), [workflow])
  const params3d = BASELINE_3D
  const [geoData,       setGeoData]       = useState(null)
  const [activeHotspot, setActiveHotspot] = useState(null)
  const [sceneMode,     setSceneMode]     = useState('idle')
  const [apiStatus,     setApiStatus]     = useState('checking')

  // Scroll state
  const [activeSection, setActiveSection] = useState(0)
  const scrollProxy = useRef({ progress: 0, waveMode: 0, zoomEnabled: false })
  const orbitRef    = useRef(null)
  const spacerRef   = useRef(null)
  const stRef       = useRef(null)
  const geoTimer    = useRef(null)

  useEffect(() => () => { clearTimeout(geoTimer.current); geometryRequest.current++ }, [])

  // Zoom input handler
  useInputHandler({ orbitRef })

  // Geometry fetch
  const fetchGeometry = useCallback(async (p) => {
    const id = ++geometryRequest.current
    setGeoData(null)
    try {
      const geometry = await api.geometry(p)
      if (id === geometryRequest.current) {
        setGeoData(geometry)
        setGeometryError("")
      }
    } catch (error) {
      if (id === geometryRequest.current) setGeometryError(error.message)
    }
  }, [])

  useEffect(() => {
    let active = true
    api.caseDefinition().then(definition => {
      if (!active) return
      if (definition.contract_version !== "2") throw new Error("Backend case contract is incompatible.")
      setCaseDefinition(definition)
      setParams(definition.baseline)
      setApiStatus("partial")
      api.health().then(d => {
        if (active) setApiStatus(d.models_loaded ? "ready" : "partial")
      }).catch(() => {})
    }).catch(error => {
      if (active) {
        setApiStatus("offline")
        setGeometryError(error.message)
      }
    })
    return () => { active = false }
  }, [fetchGeometry])

  // GSAP ScrollTrigger — drives scrollProxy from window scroll
  useEffect(() => {
    if (!spacerRef.current) return

    stRef.current = ScrollTrigger.create({
      trigger: spacerRef.current,
      start:   'top top',
      end:     'bottom bottom',
      scrub:   0.5,
      snap: {
        snapTo:   1 / (SECTION_COUNT - 1),
        duration: { min: 0.3, max: 0.6 },
        ease:     'power1.inOut',
      },
      onUpdate(self) {
        const p   = self.progress * (SECTION_COUNT - 1)
        scrollProxy.current.progress = p
        scrollProxy.current.waveMode = p
        const idx = Math.round(p)
        setActiveSection(prev => prev !== idx ? idx : prev)
      },
    })

    return () => stRef.current?.kill()
  }, [caseDefinition])

  const goToSection = useCallback((idx) => {
    const maxScroll = document.documentElement.scrollHeight - window.innerHeight
    gsap.to(window, {
      scrollTo: (idx / (SECTION_COUNT - 1)) * maxScroll,
      duration: 1.2,
      // Linear here — ScrollTrigger's own scrub already applies the easing curve
      // to scrollProxy.progress. Easing both the raw scrollTo AND the scrub
      // read of it double-curves the motion, which is what caused the jitter.
      ease:      'none',
      overwrite: true,
    })
  }, [])

  useEffect(() => {
    if (!params) return
    geometryRequest.current++
    setGeoData(null)
    geoTimer.current = setTimeout(() => fetchGeometry(params), 300)
    return () => clearTimeout(geoTimer.current)
  }, [params, fetchGeometry])

  const handleParam = useCallback((name, val) => {
    if (!caseDefinition?.design_variables.includes(name)) return
    const bound = caseDefinition.bounds[name]
    if (!Number.isFinite(val) || val < bound.min || val > bound.max) return
    setParams(prev => {
      const next = { ...prev, [name]: val }
      if (next.camber_pct === 0) next.camber_pos_pct = 40
      return next
    })
  }, [caseDefinition])

  const handleParam3d = useCallback((name, val) => {
    // Planform and free-air conditions are fixed for this study.
  }, [])

  if (!params || !caseDefinition) {
    return <div role="status" style={{ padding: 40, color: "white" }}>
      {geometryError || "Loading engineering case…"}
    </div>
  }

  return (
    <div>
      {geometryError && <div role="alert" style={{ position: "fixed", top: 80, left: 24, zIndex: 100, color: "#ffa0b0" }}>
        Geometry unavailable: {geometryError}
      </div>}
      <Cursor />

      {/* Page height spacer — gives window its scrollable height (8 × 100vh) */}
      <div ref={spacerRef} style={{ height: `${SECTION_COUNT * 100}vh`, pointerEvents: 'none' }} />

      {/* Persistent R3F canvas — fixed, always in DOM */}
      <SciFiScene
        caseDefinition={caseDefinition}
        geoData={geoData}
        params={params}
        params3d={params3d}
        activeHotspot={activeHotspot}
        setActiveHotspot={setActiveHotspot}
        onParamChange={handleParam}
        onParam3dChange={handleParam3d}
        isAnalyzing={sceneMode === 'analyzing'}
        scrollProxy={scrollProxy}
        orbitRef={orbitRef}
      />

      {/* FloatingNav pill */}
      <FloatingNav
        apiStatus={apiStatus}
        activeSection={activeSection}
        goToSection={goToSection}
      />

      {/* §0 Design overlays */}
      <DesignPage
        workflow={workflow}
        workflowState={workflowState}
        onExplore={() => goToSection(4)}
        visible={activeSection === 0}
        params={params}
        params3d={params3d}
        sceneMode={sceneMode}
        setSceneMode={setSceneMode}
        apiStatus={apiStatus}
      />

      {/* §1–§6 section shells */}
      {[1, 2, 3, 4, 5, 6].map(idx => (
        <SectionShell
          key={idx}
          sectionIndex={idx}
          active={activeSection === idx}
        />
      ))}

      {/* §1 Train — floating holographic panel with model metrics */}
      <TrainInfoPanel visible={activeSection === 1} workflow={workflow} workflowState={workflowState} caseDefinition={caseDefinition} onNext={() => goToSection(2)} onVerify={() => goToSection(3)} />

      {/* §2 Optimize — floating holographic panel with Pareto/NSGA-II info */}
      <OptimizeInfoPanel visible={activeSection === 2} caseDefinition={caseDefinition} params={params} workflow={workflow} workflowState={workflowState} onVerify={() => goToSection(3)} />

      {/* §3 Validate — floating holographic panel with L0 physics validation */}
      <ValidateInfoPanel visible={activeSection === 3} workflow={workflow} workflowState={workflowState} />

      {/* §4 Sensitivity — floating holographic panel with OAT sweep */}
      <SensitivityInfoPanel visible={activeSection === 4} workflow={workflow} workflowState={workflowState} onNext={() => goToSection(1)} />

      {/* §5 Dataset — floating holographic panel with training dataset stats */}
      <DatasetInfoPanel visible={activeSection === 5} />

      {/* §6 About — floating holographic panel with project overview */}
      <AboutInfoPanel visible={activeSection === 6} />

      {/* §7 Upload — preserved construction page */}
      <div style={{
        position:      'fixed',
        inset:         0,
        zIndex:        10,
        opacity:       activeSection === 7 ? 1 : 0,
        pointerEvents: activeSection === 7 ? 'auto' : 'none',
        transition:    'opacity 0.55s ease',
      }}>
        <ConstructionPage pageName="Upload" />
      </div>

      {/* Offline banner */}
      {apiStatus === 'offline' && activeSection !== 0 && (
        <div style={{
          position: 'fixed', top: '80px', left: '50%', transform: 'translateX(-50%)',
          zIndex: 100,
          background: 'rgba(255,61,90,0.08)',
          border: '1px solid rgba(255,61,90,0.18)',
          borderRadius: '100px', padding: '8px 20px',
          display: 'flex', alignItems: 'center', gap: '8px',
          whiteSpace: 'nowrap', pointerEvents: 'none',
        }}>
          <span style={{ fontFamily: 'JetBrains Mono, monospace', fontSize: '0.75rem', color: '#ffa0b0' }}>
            Backend offline — run{' '}
            <code style={{ background: 'rgba(255,61,90,0.12)', padding: '1px 6px', borderRadius: '4px' }}>
              python main.py
            </code>
          </span>
        </div>
      )}
    </div>
  )
}

// ── Root ──────────────────────────────────────────────────────────────────────
export default function App() {
  const [introDone, setIntroDone] = useState(
    () => sessionStorage.getItem('wopt_intro') === '1'
  )

  if (!introDone) {
    return (
      <>
        <Cursor />
        <IntroPage
          onEnter={() => {
            sessionStorage.setItem('wopt_intro', '1')
            setIntroDone(true)
          }}
        />
      </>
    )
  }

  return <MainExperience />
}
