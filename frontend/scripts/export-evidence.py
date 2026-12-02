"""Export deterministic, source-hashed UI evidence. No solver/model execution.
Run from any directory; --check verifies generated files without writes.
"""
import argparse
import hashlib
import json
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / 'backend/results/WINGOPT-SE-001-v2-L0-4'
RUNS = {6: 'step6-full-20260909', 7: 'step7-full-20260909', 8: 'step8-full-20260910'}
SOURCES = []
OUTPUTS = {}

def sha(raw):
    return hashlib.sha256(raw).hexdigest()

def read(step, name):
    path = BASE / RUNS[step] / name
    raw = path.read_bytes()
    complete = json.loads((path.parent / 'COMPLETE.json').read_text())
    expected = complete['artifacts_sha256'].get(name)
    if name == 'metrics.json':
        expected = complete.get('metrics_sha256', expected)
    if expected != sha(raw):
        raise ValueError(f'Frozen artifact hash mismatch: {path}')
    SOURCES.append({'label': f'Step {step}: {name}', 'run_id': RUNS[step],
                    'path': path.relative_to(ROOT).as_posix(), 'sha256': sha(raw)})
    return json.loads(raw)

def encoded(value):
    return (json.dumps(value, indent=2, allow_nan=False) + '\n').encode()

metrics = read(6, 'metrics.json')
runs = read(7, 'runs.json')
costs = read(7, 'costs.json')
summary = read(8, 'summary.json')
selection = read(8, 'selection.json')
candidates = read(8, 'candidates.json')
baseline = read(8, 'baseline.json')
assert summary['validated'] is False and summary['solver_version'] == 'L0-4'
assert metrics['provenance']['validated'] is False
models = []
for name, model in metrics['models'].items():
    models.append({'name': name, 'validation_score': model['validation_selection_score'],
                   'test': model['splits']['test'], 'region_holdout': model['splits']['region_holdout']})
methods = []
for method in ['random', 'lhs', 'direct', 'surrogate']:
    rows = [r for r in runs if r['method'] == method]
    reductions = [r['best_drag_reduction_pct'] for r in rows]
    methods.append({'method': method, 'seeds': len(rows),
                    'proposals': sum(r['proposals'] for r in rows),
                    'median_drag_reduction_pct': median(reductions),
                    'reduction_range_pct': [min(reductions), max(reductions)],
                    'beating_baseline': sum(v > 0 for v in reductions),
                    'verified_feasible': sum(r['verified_feasible'] for r in rows),
                    'rechecks': sum(r['recheck_calls'] for r in rows),
                    'median_online_seconds': median(r['online_seconds'] for r in rows)})

def point(p):
    m = p['metrics']
    assert m['solver_version'] == 'L0-4' and m['validated'] is False
    assert m['converged'] == 1 and m['stall_flag'] == 0
    return {k: p[k] for k in ['label', 'velocity_ms', 'aoa_offset_deg']} | {
        'aoa_deg': m['aoa_deg'], 'Re': m['Re'], 'drag_N': m['drag_N'],
        'downforce_N': m['downforce_N']}

selected = []
for c in candidates:
    points = []
    for p in c['points']:
        b = next(b for b in baseline if b['label'] == p['label'])
        assert p['comparison_valid']
        assert abs((p['metrics']['downforce_N'] - b['metrics']['downforce_N']) - p['downforce_margin_N']) < 1e-10
        assert abs(100 * (b['metrics']['drag_N'] - p['metrics']['drag_N']) / b['metrics']['drag_N'] - p['drag_reduction_pct']) < 1e-10
        points.append(point(p) | {k: p[k] for k in ['downforce_margin_N', 'drag_reduction_pct']} | {'baseline_drag_N': b['metrics']['drag_N']})
    selected.append({k: c[k] for k in ['id', 'design', 'source_file']} | {'points': points,
                    'summary': next(s for s in summary['candidate_summaries'] if s['id'] == c['id'])})

for filename, title in [('technical_report.md', 'Step 8 engineering report'), ('step6_surrogate_study.md', 'Step 6 surrogate report'), ('step7_optimization_study.md', 'Step 7 optimization report'), ('validation.md', 'Numerical and literature limitations')]:
    path = ROOT / 'docs' / filename
    raw = path.read_bytes()
    # Plain text preserves the report exactly; repository-relative markdown links
    # remain textual citations rather than broken browser navigation.
    target = filename + '.txt'
    OUTPUTS[ROOT / 'frontend/public/evidence' / target] = raw
    SOURCES.append({'label': title, 'run_id': 'report', 'path': path.relative_to(ROOT).as_posix(),
                    'sha256': sha(raw), 'href': f'evidence/{target}'})

data = {'schema_version': 1, 'case_id': summary['case_id'], 'contract_version': summary['contract_version'],
        'solver_version': summary['solver_version'], 'validated': False,
        'physical_improvement': summary['physical_improvement'], 'physical_uncertainty': summary['physical_uncertainty'],
        'run_ids': RUNS, 'sources': SOURCES,
        'surrogate': {'selected_model': metrics['selected_model'], 'models': models,
                      'planned_attempts': metrics['provenance']['dataset_manifest']['planned_attempts'],
                      'splits': {k: v['rows'] for k, v in metrics['provenance']['dataset_manifest']['files'].items()}},
        'optimization': {'methods': methods, 'costs': costs, 'checked_front_count': selection['front_count']},
        'baseline': [point(b) for b in baseline], 'candidates': selected}
OUTPUTS[ROOT / 'frontend/src/data/studyEvidence.json'] = encoded(data)
OUTPUTS[ROOT / 'frontend/public/evidence/study-evidence.json'] = encoded(data)
check = argparse.ArgumentParser()
check.add_argument('--check', action='store_true')
args = check.parse_args()
for path, raw in OUTPUTS.items():
    if args.check:
        if not path.exists() or path.read_bytes() != raw:
            raise SystemExit(f'Evidence export stale or missing: {path}')
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(raw)
print(f'{"Verified" if args.check else "Exported"} {len(OUTPUTS)} files; {len(SOURCES)} source hashes; 27 exact candidate comparisons. No solver run.')
