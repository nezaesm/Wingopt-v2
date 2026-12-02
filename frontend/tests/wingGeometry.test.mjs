import test from 'node:test'
import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import { fileURLToPath } from 'node:url'
import * as THREE from 'three'
import { SCALE, makeProfile2D, buildWingGeo, buildWingtipGeo, incidenceRadians } from '../src/components/design/wingGeometry.mjs'

const backend = fileURLToPath(new URL('../../backend/', import.meta.url))
const python = process.env.WINGOPT_TEST_PYTHON || fileURLToPath(new URL('../../backend/.venv/Scripts/python.exe', import.meta.url))
const fixture = spawnSync(python, ['-B', '-c', [
  'import json',
  'from config import BASELINE_PARAMS',
  'from engineering_case import references',
  'from geometry.naca_generator import generate_naca4',
  'af=generate_naca4(4,40,12)',
  'print(json.dumps(dict(params=BASELINE_PARAMS, references=references(BASELINE_PARAMS), x_upper=af.x_upper.tolist(), y_upper=af.y_upper.tolist(), x_lower=af.x_lower.tolist(), y_lower=af.y_lower.tolist())))',
].join(';')], { cwd: backend, encoding: 'utf8' })
assert.equal(fixture.status, 0, fixture.stderr)
const data = JSON.parse(fixture.stdout)
const fixedPlanform = { taper_ratio: 1, sweep_deg: 0, twist_deg: 0 }
const close = (actual, expected) => assert.ok(Math.abs(actual - expected) < 1e-5, actual + ' != ' + expected)

test('profile retains both finite-thickness trailing-edge endpoints and inversion', () => {
  const profile = makeProfile2D(data)
  assert.deepEqual(profile[data.x_upper.length - 1], [data.x_upper.at(-1) - .5, data.y_upper.at(-1)])
  assert.deepEqual(profile[data.x_upper.length], [data.x_lower.at(-1) - .5, data.y_lower.at(-1)])
  assert.ok(data.y_upper[75] < 0)
  assert.equal(makeProfile2D(null), null)
})

test('surface and caps use the same full span and chord scale as the backend', () => {
  const profile = makeProfile2D(data)
  const wing = buildWingGeo(profile, data.params, fixedPlanform)
  wing.computeBoundingBox()
  close(wing.boundingBox.max.z - wing.boundingBox.min.z,
        data.references.span_m / data.references.chord_m * SCALE)
  for (const side of [-1, 1]) {
    const tip = buildWingtipGeo(profile, data.params, fixedPlanform, side)
    tip.computeBoundingBox()
    close(tip.boundingBox.min.z, side * data.params.aspect_ratio * SCALE / 2)
    close(tip.boundingBox.max.z, side * data.params.aspect_ratio * SCALE / 2)
    tip.dispose()
  }
  assert.ok(Array.from(wing.attributes.position.array).every(Number.isFinite))
  wing.dispose()
})

test('negative incidence puts the leading edge below the trailing edge exactly once', () => {
  const angle = incidenceRadians(data.params.aoa_deg)
  close(angle, 5 * Math.PI / 180)
  const rotation = new THREE.Matrix4().makeRotationZ(angle)
  const leading = new THREE.Vector3(-.5, 0, 0).applyMatrix4(rotation)
  const trailing = new THREE.Vector3(.5, 0, 0).applyMatrix4(rotation)
  assert.ok(leading.y < trailing.y)
  close(Math.atan2(trailing.y - leading.y, trailing.x - leading.x), angle)
})
