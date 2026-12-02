"""Local-only geometry, persistence and executable contract."""
import hashlib
import io
import json
import os
from pathlib import Path
import sys

import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / 'backend'))
from geometry.naca_generator import generate_naca4

EXE = Path('E:/XFOIL/xfoil.exe')
EXE_HASH = 'c17342f84ae260c2b11a74cd0e2fb8189a5f8954c6bb7a8467a0f27055c7faea'


def sha(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def write_json(path, value):
    Path(path).write_text(json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + '\n', encoding='utf-8')


def read_json(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def fresh(path):
    path = Path(path)
    if path.exists():
        raise ValueError('Protected output already exists: ' + str(path))
    path.mkdir(parents=True)
    return path


def points():
    g = generate_naca4(4, 40, 12, n_panels=300, cosine=True, invert=True)
    return np.column_stack((g.x_coords, g.y_coords))


def reflect(a):
    # Reversing order restores original signed contour orientation after reflection.
    return a[::-1] * np.array([1.0, -1.0])


def export(a):
    return 'WingOpt exact inverted 4412 or exact reflection\n' + ''.join(f'{x:.17g} {y:.17g}\n' for x, y in a)


def area(a):
    b = np.roll(a, -1, axis=0)
    return float(np.sum(a[:, 0]*b[:, 1] - a[:, 1]*b[:, 0])/2)


def intersections(a):
    """All nonadjacent closed-contour segments; includes the finite TE closure."""
    def cross(u, v):
        return u[0]*v[1] - u[1]*v[0]
    def on(p, q, r):
        return abs(cross(q-p, r-p)) <= 1e-15 and np.all(r >= np.minimum(p, q)-1e-15) and np.all(r <= np.maximum(p, q)+1e-15)
    hits = []
    for i in range(len(a)):
        p, q = a[i], a[(i+1) % len(a)]
        for j in range(i+2, len(a)):
            if i == 0 and j == len(a)-1:
                continue
            r, s = a[j], a[(j+1) % len(a)]
            if np.any(np.maximum(p, q) < np.minimum(r, s)) or np.any(np.maximum(r, s) < np.minimum(p, q)):
                continue
            c = [cross(q-p, r-p), cross(q-p, s-p), cross(s-r, p-r), cross(s-r, q-r)]
            if (c[0]*c[1] < 0 and c[2]*c[3] < 0) or on(p,q,r) or on(p,q,s) or on(r,s,p) or on(r,s,q):
                hits.append([i,j])
    return hits


def geometry_check(a):
    if a.shape != (601, 2) or not np.isfinite(a).all():
        raise ValueError('Geometry count/nonfinite failure')
    if not np.array_equal(a, points()):
        raise ValueError('Geometry differs from unchanged generator')
    b = reflect(a)
    lengths = np.linalg.norm(np.roll(a, -1, axis=0)-a, axis=1)
    theta = np.arctan(-2*.04/(1-.4))
    yt = 5*.12*(.2969-.126-.3516+.2843-.1015)
    expected_te = np.array([[1-yt*np.sin(theta), -yt*np.cos(theta)], [1+yt*np.sin(theta), yt*np.cos(theta)]])
    checks = {
        'round_trip_exact': np.array_equal(a, np.loadtxt(io.StringIO(export(a)), skiprows=1)),
        'distinct_adjacent_including_closure': bool(np.all(lengths > 0)),
        'continuous_order_matches_generator': True,
        'no_self_intersections_including_closure': not intersections(a),
        'leading_edge_construction': bool(np.array_equal(a[300], [0,0])),
        'finite_trailing_edge_construction': bool(np.allclose(a[[0,-1]], expected_te, rtol=0, atol=1e-15)),
        'reference_chord_normalized': bool(np.allclose(a[[0,-1]].mean(axis=0), [1,0], rtol=0, atol=1e-15)),
        'inverted_camber': bool(np.all((a[:301][::-1,1]+a[300:,1])/2 <= 1e-15)),
        'reflection_shape_exact': bool(np.array_equal(reflect(b), a)),
        'reflection_only_reverses_orientation': abs(area(a*np.array([1,-1]))+area(a)) < 1e-14,
        'reflected_traversal_restores_orientation': abs(area(b)-area(a)) < 1e-14,
        'reflected_no_intersections': not intersections(b),
    }
    if not all(checks.values()):
        raise ValueError('Geometry preflight failed: ' + str(checks))
    return {'passed': True, 'checks': checks, 'count': len(a), 'reference_chord': 1.0,
            'physical_reference_chord_m': .25, 'signed_area': area(a), 'minimum_segment': float(min(lengths)),
            'maximum_segment': float(max(lengths)), 'finite_TE_gap': float(lengths[-1]),
            'note': 'No x-monotonicity requirement, normalization, rotation, smoothing or repair.'}


def commands(spec, solve=True):
    lines = ['PLOP', 'G', '', 'LOAD foil.dat', 'XYCM 0.25 0', 'PPAR',
             f"N {spec['nodes']}", 'P 1', 'T 0.15', 'R 0.2', 'XT 1 1', 'XB 1 1', '', '',
             'PANE', 'PSAV pane.dat', 'OPER', 'TYPE 1', f"VISC {spec['reynolds']:.17g}",
             'MACH 0', 'VPAR', 'N 9', 'XTR 1 1', 'VACC 0.01', '', 'ITER 200', '',
             'WDEF settings.def', 'OPER']
    if solve:
        lines += ['PACC', 'polar.dat', '', f"ALFA {spec['requested_alpha']:.17g}", 'PACC']
    return '\n'.join(lines + ['', 'QUIT', ''])


def environment(folder):
    env = {k:v for k,v in os.environ.items() if not k.upper().startswith('XFOIL')}
    env.update(HOME=str(folder), USERPROFILE=str(folder))
    return env


def matrix(p):
    for group, nodes, reflected in p['groups']:
        for speed, re in zip(p['speeds'], p['reynolds'], strict=True):
            for i, alpha in enumerate(p['incidences']):
                yield {'id': f'{group}/v{speed:g}/a{i:02d}', 'group': group, 'nodes': nodes,
                       'reflected': reflected, 'speed': speed, 'reynolds': re, 'alpha': alpha,
                       'requested_alpha': -alpha if reflected else alpha}


def protected_inventory():
    # Include tracked/untracked and ignored scientific artifacts; exclude generated runtime/dependencies.
    skip = {'.git', '.remember', 'venv', '.venv', 'node_modules', '__pycache__', '.pytest_cache', 'dist', '.vite'}
    result = {}
    for directory, dirs, files in os.walk(ROOT):
        dirs[:] = [d for d in dirs if d not in skip and (Path(directory)/d).resolve() != HERE
                   and (Path(directory)/d).resolve() != (ROOT/'backend/runtime').resolve()]
        for name in files:
            path = Path(directory)/name
            if path.suffix in ('.pyc', '.log'):
                continue
            result[path.relative_to(ROOT).as_posix()] = sha(path)
    return result
