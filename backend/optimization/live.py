"""Bounded user-run L0 search; frozen offline studies remain unchanged."""
import math
import numpy as np
from scipy.stats import qmc
from config import (DESIGN_VARIABLES, PARAM_BOUNDS, BASELINE_PARAMS, CASE_ID,
                    CONTRACT_VERSION, SOLVER_VERSION, FREESTREAM_VELOCITY)
from engineering_case import CaseInputError, normalize_inputs, references
from optimization.study import evaluate_direct, canonical_design, _clean
from analysis.aero_metrics import evaluate_design
from analysis.batch_evaluator import attempt_reason, file_sha256
from pathlib import Path


def prepare_request(data):
    from qualification import require_optimization_qualified
    if not isinstance(data, dict) or data.get('mode') != 'exploratory':
        require_optimization_qualified()
    if set(data) - {'bounds', 'baseline', 'budget', 'seed', 'mode', 'search'}:
        raise CaseInputError('Use only bounds, baseline, budget, seed and exploratory mode.')
    if 'baseline' not in data:
        raise CaseInputError('Exploratory search requires an explicit current-wing baseline.')
    budget, seed = data.get('budget', 80), data.get('seed', 42)
    for name, value, lo, hi in [('budget', budget, 80, 400), ('seed', seed, 0, 2147483647)]:
        if isinstance(value, bool) or not isinstance(value, int) or not lo <= value <= hi:
            raise CaseInputError(f'{name} must be an integer in [{lo}, {hi}].')
    raw = data.get('baseline', {k: BASELINE_PARAMS[k] for k in DESIGN_VARIABLES})
    if not isinstance(raw, dict) or set(raw) != set(DESIGN_VARIABLES):
        raise CaseInputError('baseline must contain exactly the four design variables.')
    baseline = normalize_inputs(raw, nominal=True)
    bounds = data.get('bounds', {k: list(PARAM_BOUNDS[k][:2]) for k in DESIGN_VARIABLES})
    if not isinstance(bounds, dict) or set(bounds) != set(DESIGN_VARIABLES):
        raise CaseInputError('bounds must contain exactly the four design variables.')
    checked = {}
    for name, pair in bounds.items():
        if (not isinstance(pair, (list, tuple)) or len(pair) != 2 or
            any(isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(x) for x in pair)):
            raise CaseInputError(f'{name} bounds must be two finite numbers.')
        lo, hi = PARAM_BOUNDS[name][:2]
        if not lo <= pair[0] <= pair[1] <= hi:
            raise CaseInputError(f'{name} bounds must satisfy {lo} <= min <= max <= {hi}.')
        checked[name] = list(map(float, pair))
    if checked['camber_pct'] == [0, 0] and not checked['camber_pos_pct'][0] <= 40 <= checked['camber_pos_pct'][1]:
        raise CaseInputError('Zero camber requires camber position bounds containing 40%.')
    search = data.get('search', 'nsga2')
    if search not in ('nsga2', 'incidence-grid'):
        raise CaseInputError('Unsupported search procedure.')
    result = {'mode': 'exploratory', 'bounds': checked, 'baseline': {k: baseline[k] for k in DESIGN_VARIABLES},
              'budget': budget, 'seed': seed}
    if search != 'nsga2':
        result['search'] = search
    return result


def incidence_grid(request):
    """Discrete L0 exploration library plus the user's current section; no section interpolation."""
    bounds = request['bounds']
    sections = [(3,40,12),(4,40,12),(5,40,12),(4,30,12),(4,50,12),(4,40,10),(4,40,14)]
    geometry_keys = DESIGN_VARIABLES[:3]
    current = tuple(request['baseline'][k] for k in geometry_keys)
    sections = list(dict.fromkeys([current, *sections]))
    sections = [s for s in sections if all(bounds[k][0] <= v <= bounds[k][1] for k,v in zip(geometry_keys,s))]
    lo, hi = max(-6, bounds['aoa_deg'][0]), min(-4, bounds['aoa_deg'][1])
    if not sections or lo > hi:
        raise CaseInputError('Incidence search needs a library/current section within bounds and incidence overlapping [-6,-4].')
    count = request['budget']//len(sections)
    return [{**dict(zip(geometry_keys,s)), 'aoa_deg':float(a)} for s in sections for a in np.linspace(lo,hi,count)]


def envelope(design, baseline_points=None):
    points = []
    for velocity in (30., 41.67, 50.):
        for offset in (-2., 0., 2.):
            point = {'velocity_ms': velocity, 'incidence_offset_deg': offset, 'metrics': {},
                     'reason': '', 'margin_N': None, 'drag_reduction_pct': None}
            try:
                metrics = evaluate_design(design, {'velocity_ms': velocity, 'aoa_deg': design['aoa_deg'] + offset})
                point.update(metrics=_clean(metrics), reason=attempt_reason(metrics))
                if baseline_points is not None:
                    base = baseline_points[len(points)]
                    if not point['reason'] and not base['reason']:
                        point['margin_N'] = metrics['downforce_N'] - base['metrics']['downforce_N']
                        point['drag_reduction_pct'] = 100 * (1 - metrics['drag_N'] / base['metrics']['drag_N'])
            except Exception as exc:
                point['reason'] = type(exc).__name__ + ': ' + str(exc)
            points.append(point)
    return points


def run_optimization(data):
    request = prepare_request(data)
    baseline = evaluate_direct(request['baseline'], None)
    if baseline['reason'] or baseline['metrics'].get('downforce_N', 0) <= 0:
        raise CaseInputError('Baseline must have a successful non-stalled L0 result and positive downforce.')
    load, drag = baseline['metrics']['downforce_N'], baseline['metrics']['drag_N']
    bounds = request['bounds']
    active = [k for k in DESIGN_VARIABLES if bounds[k][0] < bounds[k][1]]
    records = []
    def evaluate(vector):
        design = {k: bounds[k][0] for k in DESIGN_VARIABLES}
        design.update(zip(active, vector))
        record = evaluate_direct(design, load)
        if any(not bounds[k][0] <= record['design'][k] <= bounds[k][1] for k in DESIGN_VARIABLES):
            record.update(reason='Canonical geometry falls outside requested bounds.', feasible=False)
        records.append(record)
        return record
    grid_search = request.get('search') == 'incidence-grid'
    if grid_search:
        for design in incidence_grid(request):
            records.append(evaluate_direct(design, load))
    elif active:
        from pymoo.algorithms.moo.nsga2 import NSGA2
        from pymoo.core.problem import ElementwiseProblem
        from pymoo.operators.crossover.sbx import SBX
        from pymoo.operators.mutation.pm import PM
        from pymoo.optimize import minimize
        lower, upper = np.array([bounds[k][0] for k in active]), np.array([bounds[k][1] for k in active])
        class Problem(ElementwiseProblem):
            def __init__(self):
                super().__init__(n_var=len(active), n_obj=2, n_ieq_constr=1, xl=lower, xu=upper)
            def _evaluate(self, x, out, *args, **kwargs):
                if len(records) >= request['budget']:
                    out['F'], out['G'] = [1e12, 1e12], [1e12]
                    return
                record = evaluate(x)
                if record['reason']:
                    out['F'], out['G'] = [1e12, 1e12], [1e12]
                else:
                    out['F'] = [record['metrics']['drag_N'], -record['metrics']['downforce_N']]
                    out['G'] = [-record['margin_N'] / load]
        initial = qmc.scale(qmc.LatinHypercube(len(active), seed=request['seed']).random(20), lower, upper)
        # Include baseline only when it belongs to the requested search box.
        if all(bounds[k][0] <= request['baseline'][k] <= bounds[k][1] for k in DESIGN_VARIABLES):
            initial[0] = [request['baseline'][k] for k in active]
        algorithm = NSGA2(pop_size=20, sampling=initial, crossover=SBX(prob=.9, eta=15),
                          mutation=PM(eta=20), eliminate_duplicates=False)
        minimize(Problem(), algorithm, ('n_gen', math.ceil(request['budget']/20)), seed=request['seed'], verbose=False)
    else:
        evaluate([])
    feasible = [r for r in records if r['feasible'] and not r['reason']]
    selected, seen = [], set()
    for record in sorted(feasible, key=lambda r: r['metrics']['drag_N']):
        key = tuple(record['design'][k] for k in DESIGN_VARIABLES)
        if key not in seen:
            seen.add(key)
            checked = evaluate_direct(record['design'], load)
            if checked['feasible'] and not checked['reason']:
                selected.append(checked)
        if len(selected) == 3:
            break
    baseline_points = envelope(request['baseline'])
    candidates = [{'id': f'candidate-{i+1}', 'design': r['design'], 'metrics': r['metrics'],
                   'margin_N': r['margin_N'], 'drag_reduction_pct': 100*(1-r['metrics']['drag_N']/drag),
                   'points': envelope(r['design'], baseline_points)} for i, r in enumerate(selected)]
    outcome = ('no_feasible' if not candidates else 'improved' if any(c['drag_reduction_pct'] > 0 for c in candidates) else 'no_improvement')
    return _clean({'provenance': {'case_id': CASE_ID, 'contract_version': CONTRACT_VERSION,
          'solver_version': SOLVER_VERSION, 'validated': False, 'method': 'direct-incidence-grid' if grid_search else 'direct-nsga2',
          'mode': 'exploratory', 'model_relative': True,
          'source_sha256': {p: file_sha256(Path(__file__).parents[1]/p) for p in ['optimization/live.py', 'optimization/study.py', 'analysis/aero_metrics.py', 'analysis/aero_solver.py']},
          'limitation': 'Unvalidated L0 model estimates; no physical improvement or global optimum established.'},
        'request': request, 'baseline': {'design': request['baseline'], 'metrics': baseline['metrics'], 'points': baseline_points},
        'candidates': candidates, 'attempts': records,
        'summary': {'outcome': outcome, 'attempted': len(records), 'budget': request['budget'],
                    'feasible_count': len(feasible), 'failed_count': sum(bool(r['reason']) for r in records),
                    'objective': 'Minimize nominal drag while retaining baseline nominal downforce; final nine-condition checks required.',
                    'baseline_downforce_N': load, 'nominal_velocity_ms': FREESTREAM_VELOCITY,
                    'references': references(request['baseline']),
                    'envelope_constraint': 'Diagnostic only; feasibility applies to nominal condition.',
                    'fixed_design': not bool(active)}})
