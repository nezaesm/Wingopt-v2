import { Suspense, useRef } from 'react'
import { Canvas, useFrame, useThree } from '@react-three/fiber'
import { OrbitControls, Stars } from '@react-three/drei'
import * as THREE from 'three'
import WaveDots from './WaveDots'
import WingMesh3D from './WingMesh3D'
import Hotspot from './Hotspot'
import NavRail from '../NavRail'
import SectionTitle from '../SectionTitle'
import { SF } from './tokens'

const SCALE = 1.9

// Camera path for each of the 8 sections [x, y, z, lookAtY]
const CAMERA_PATH = [
  [ 0,   2.2,  7.5,  0.4],   // §0 Design
  [ 0,   1.4,  9.5,  0.0],   // §1 Train
  [-1,   0.8, 12.0, -0.3],   // §2 Optimize
  [ 0,   1.6, 11.0,  0.1],   // §3 Validate
  [ 1,   1.0, 13.0, -0.2],   // §4 Sensitivity
  [ 0,   3.5, 10.0,  0.8],   // §5 Dataset
  [ 0,   2.0, 14.0,  0.2],   // §6 About
  [ 0,   2.0, 14.0,  0.2],   // §7 Upload
]

const _tmpPos = new THREE.Vector3()

function buildHotspots(params, caseDefinition) {
  const definitions = caseDefinition.bounds
  const param = (name, label, step) => ({ name, label, step, ...definitions[name] })
  return [
    { id: 'airfoil', position: [-SCALE * 0.15, 0.18, 0],
      title: 'AIRFOIL', tag: 'SECTION', panelDir: 'up',
      paramDefs: [
        param('camber_pct', 'Max Camber', 0.1),
        ...(params.camber_pct === 0 ? [] : [param('camber_pos_pct', 'Camber Position', 1)]),
        param('thickness_pct', 'Thickness', 0.5),
      ],
    },
    { id: 'aoa', position: [-SCALE * 0.44, 0.04, params.aspect_ratio * SCALE * 0.15],
      title: 'ATTACK', tag: 'AoA', panelDir: 'left',
      paramDefs: [param('aoa_deg', 'Angle of Attack', 0.5)],
    },
  ]
}

function Lighting() {
  return (
    <>
      <ambientLight intensity={0.14} color={0x1a1a22} />
      <directionalLight position={[4, 7, 3]}   intensity={2.2} color={0xdde0e8} castShadow />
      <directionalLight position={[-5, 2, -2]}  intensity={0.7} color={0x2a2a38} />
      <pointLight       position={[0, -1.8, 0]} intensity={1.2} color={0xffffff} distance={9}  decay={2} />
      <pointLight       position={[0, 4, -6]}   intensity={0.6} color={0x505060} distance={16} />
      <hemisphereLight  skyColor={0x1c1c28} groundColor={0x040408} intensity={0.65} />
    </>
  )
}

// ── Scroll-driven camera controller ──────────────────────────────────────────
function ScrollCameraController({ scrollProxy, orbitRef }) {
  const { camera } = useThree()

  useFrame(() => {
    const t = Math.max(0, Math.min(scrollProxy.current.progress, 7))
    const a = Math.min(Math.floor(t), 6)
    const b = a + 1
    const blend = t - a

    const ca = CAMERA_PATH[a]
    const cb = CAMERA_PATH[b]

    const tx     = ca[0] + (cb[0] - ca[0]) * blend
    const ty     = ca[1] + (cb[1] - ca[1]) * blend
    const tz     = ca[2] + (cb[2] - ca[2]) * blend
    const lookY  = ca[3] + (cb[3] - ca[3]) * blend

    const isDesignSection = t < 0.08
    if (!isDesignSection) {
      // Smoothly lerp camera to path position when not on §0
      _tmpPos.set(tx, ty, tz)
      camera.position.lerp(_tmpPos, 0.08)
    }

    if (orbitRef?.current) {
      // Only allow free-orbit on §0 Design
      orbitRef.current.enabled = isDesignSection
      orbitRef.current.target.set(0, lookY, 0)
    }
  })

  return null
}

// ── Main component ────────────────────────────────────────────────────────────
export default function SciFiScene({
  geoData,
  caseDefinition,
  params,
  params3d,
  activeHotspot,
  setActiveHotspot,
  onParamChange,
  onParam3dChange,
  isAnalyzing,
  scrollProxy,
  orbitRef,
}) {
  const hotspots = buildHotspots(params, caseDefinition)

  return (
    <Canvas
      style={{ position: 'fixed', inset: 0, zIndex: 1, background: SF.bg }}
      camera={{ fov: 42, position: [0, 2.2, 7.5], near: 0.01, far: 200 }}
      shadows
      gl={{
        antialias: true,
        alpha: false,
        toneMapping: THREE.ACESFilmicToneMapping,
        toneMappingExposure: 1.1,
        outputColorSpace: THREE.SRGBColorSpace,
      }}
      onCreated={({ gl }) => { gl.setClearColor(new THREE.Color(SF.bg)) }}
    >
      <Suspense fallback={null}>
        <Lighting />

        <WaveDots scrollProxy={scrollProxy} />

        <Stars radius={80} depth={30} count={600} factor={2} saturation={0.2} fade speed={0.5} />

        <WingMesh3D
          geoData={geoData}
          params={params}
          params3d={params3d}
          isAnalyzing={isAnalyzing}
        />

        {hotspots.map(hs => {
          const combinedParams = { ...params, ...params3d }
          const handleChange = (name, val) => {
            if (Object.prototype.hasOwnProperty.call(params, name)) onParamChange(name, val)
            else onParam3dChange(name, val)
          }
          return (
            <Hotspot
              key={hs.id}
              id={hs.id}
              position={hs.position}
              title={hs.title}
              tag={hs.tag}
              params={combinedParams}
              paramDefs={hs.paramDefs}
              onParamChange={handleChange}
              activeHotspot={activeHotspot}
              setActiveHotspot={setActiveHotspot}
              panelDir={hs.panelDir}
              distanceFactor={9}
            />
          )
        })}

        {/* 3D nav rail — always visible */}
        {scrollProxy && <NavRail scrollProxy={scrollProxy} />}

        {/* Particle section titles §1–§6 */}
        {scrollProxy && <SectionTitle scrollProxy={scrollProxy} />}

        {/* Scroll-driven camera */}
        {scrollProxy && <ScrollCameraController scrollProxy={scrollProxy} orbitRef={orbitRef} />}
      </Suspense>

      <OrbitControls
        ref={orbitRef}
        enablePan={false}
        enableZoom={false}
        enableRotate={true}
        minDistance={5.5}
        maxDistance={18}
        maxPolarAngle={Math.PI * 0.72}
        minPolarAngle={Math.PI * 0.08}
        rotateSpeed={0.55}
        zoomSpeed={0.7}
        dampingFactor={0.08}
        enableDamping
        target={[0, 0, 0]}
      />
    </Canvas>
  )
}
