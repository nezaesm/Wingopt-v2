import { useRef, useMemo, useEffect } from 'react'
import { useFrame } from '@react-three/fiber'
import { Edges } from '@react-three/drei'
import * as THREE from 'three'

import { buildWingGeo, buildWingtipGeo, makeProfile2D, incidenceRadians } from './wingGeometry.mjs'

export default function WingMesh3D({ geoData, params, params3d, isAnalyzing = false }) {
  const groupRef = useRef()

  const profile2d = useMemo(() => makeProfile2D(geoData), [geoData])

  // Geometry — rebuild when shape params change
  const wingGeo = useMemo(
    () => profile2d ? buildWingGeo(profile2d, params, params3d) : new THREE.BufferGeometry(),
    [profile2d, params.aspect_ratio, params3d.taper_ratio, params3d.sweep_deg, params3d.twist_deg]
  )
  const tipLeftGeo  = useMemo(
    () => profile2d ? buildWingtipGeo(profile2d, params, params3d, -1) : new THREE.BufferGeometry(),
    [profile2d, params.aspect_ratio, params3d.taper_ratio, params3d.sweep_deg, params3d.twist_deg]
  )
  const tipRightGeo = useMemo(
    () => profile2d ? buildWingtipGeo(profile2d, params, params3d, +1) : new THREE.BufferGeometry(),
    [profile2d, params.aspect_ratio, params3d.taper_ratio, params3d.sweep_deg, params3d.twist_deg]
  )
  // Shared wing material — single instance used by surface + tip caps
  const wingMat = useMemo(() => new THREE.MeshStandardMaterial({
    color:             new THREE.Color(0xc4c8d8),
    roughness:         0.12,
    metalness:         0.85,
    emissive:          new THREE.Color(0x282830),
    emissiveIntensity: 0.22,
    side:              THREE.DoubleSide,  // solid from every viewing angle
  }), [])

  // Geometry disposal
  useEffect(() => () => wingGeo.dispose(),    [wingGeo])
  useEffect(() => () => tipLeftGeo.dispose(), [tipLeftGeo])
  useEffect(() => () => tipRightGeo.dispose(),[tipRightGeo])
  useEffect(() => () => wingMat.dispose(),    [wingMat])

  // Idle float + analysis flicker
  useFrame(({ clock: c }) => {
    if (!groupRef.current) return
    const t = c.elapsedTime
    groupRef.current.position.y = Math.sin(t * 0.55) * 0.045
    groupRef.current.rotation.y = Math.sin(t * 0.18) * 0.025
    if (isAnalyzing) {
      wingMat.opacity    = 0.72 + Math.sin(t * 12) * 0.08
      wingMat.transparent = true
    } else {
      wingMat.opacity    = 1
      wingMat.transparent = false
    }
  })

  if (!geoData) return null
  return (
    <group ref={groupRef} position={[0, 0.1, 0]}>
      <group rotation={[0, 0, incidenceRadians(params.aoa_deg)]}>
      {/* Wing surface — DoubleSide so both faces render uniformly */}
      <mesh geometry={wingGeo} material={wingMat} castShadow receiveShadow>
        <Edges geometry={wingGeo} color="#c8ccd8" lineWidth={1.0} threshold={14} />
      </mesh>

      {/* Tip caps — close the hollow airfoil tube at each wingtip */}
      <mesh geometry={tipLeftGeo}  material={wingMat} />
      <mesh geometry={tipRightGeo} material={wingMat} />

      </group>
    </group>
  )
}
