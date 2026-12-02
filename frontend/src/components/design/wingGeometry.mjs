import * as THREE from 'three'

export const SCALE = 1.9   // chord length in scene units
const N_SPAN = 32   // span-wise divisions

/**
 * Build the wing surface geometry (open-ended tube along span).
 */
export function buildWingGeo(profile2d, params, params3d) {
  const { aspect_ratio } = params
  const { taper_ratio = 1.0, sweep_deg = 0, twist_deg = 0 } = params3d

  const span = aspect_ratio * SCALE
  const sweepRad = (sweep_deg * Math.PI) / 180
  const N_P = profile2d.length
  const positions = [], uvs = [], indices = []

  for (let si = 0; si <= N_SPAN; si++) {
    const t = si / N_SPAN
    const z = (t - 0.5) * span
    const absT = Math.abs(2 * t - 1)
    const cScale = 1.0 - absT * (1.0 - taper_ratio)
    const sweepOff = Math.sign(z || 1) * absT * span * 0.5 * Math.tan(sweepRad)
    const twistRad = absT * twist_deg * (Math.PI / 180)
    const cosA = Math.cos(twistRad), sinA = Math.sin(twistRad)

    for (let pi = 0; pi < N_P; pi++) {
      const [px, py] = profile2d[pi]
      const sx = px * cScale * SCALE
      const sy = py * cScale * SCALE
      const rx = cosA * sx - sinA * sy
      const ry = sinA * sx + cosA * sy
      positions.push(rx + sweepOff, ry, z)
      uvs.push(pi / (N_P - 1), t)
    }
  }

  for (let si = 0; si < N_SPAN; si++) {
    for (let pi = 0; pi < N_P; pi++) {
      const nextPi = (pi + 1) % N_P
      const a = si * N_P + pi,        b = si * N_P + nextPi
      const c = (si + 1) * N_P + pi,  d = (si + 1) * N_P + nextPi
      indices.push(a, c, b, b, c, d)
    }
  }

  const geo = new THREE.BufferGeometry()
  geo.setAttribute('position', new THREE.Float32BufferAttribute(positions, 3))
  geo.setAttribute('uv',       new THREE.Float32BufferAttribute(uvs, 2))
  geo.setIndex(indices)
  geo.computeVertexNormals()
  return geo
}

/**
 * Build a filled wingtip cap at the left (side=-1) or right (side=+1) tip.
 * Closes the hollow airfoil tube so the wing looks solid from every angle.
 */
export function buildWingtipGeo(profile2d, params, params3d, side) {
  const { aspect_ratio } = params
  const { taper_ratio = 1.0, sweep_deg = 0, twist_deg = 0 } = params3d

  const span = aspect_ratio * SCALE
  const sweepRad = (sweep_deg * Math.PI) / 180
  const z = side * span * 0.5
  // absT = 1 at both tips
  const cScale = taper_ratio
  const sweepOff = side * span * 0.5 * Math.tan(sweepRad)
  const twistRad = twist_deg * (Math.PI / 180)
  const cosA = Math.cos(twistRad), sinA = Math.sin(twistRad)

  const shape = new THREE.Shape()
  profile2d.forEach(([px, py], i) => {
    const sx = px * cScale * SCALE
    const sy = py * cScale * SCALE
    const rx = cosA * sx - sinA * sy
    const ry = sinA * sx + cosA * sy
    if (i === 0) shape.moveTo(rx + sweepOff, ry)
    else         shape.lineTo(rx + sweepOff, ry)
  })

  const geo = new THREE.ShapeGeometry(shape)
  geo.translate(0, 0, z)
  return geo
}

/**
 * Combine upper + lower surface coords into a closed 2D profile loop.
 */
export function makeProfile2D(geoData) {
  if (!geoData) return null
  const { x_upper, y_upper, x_lower, y_lower } = geoData
  const N = x_upper.length
  const profile = []
  for (let i = 0; i < N; i++) profile.push([x_upper[i] - 0.5, y_upper[i]])
  for (let i = x_lower.length - 1; i >= 1; i--) profile.push([x_lower[i] - 0.5, y_lower[i]])
  return profile
}


export const incidenceRadians = aoaDeg => -aoaDeg * Math.PI / 180
