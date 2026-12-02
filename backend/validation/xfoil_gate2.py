"""Isolated, hash-pinned XFOIL Gate 2 experiment. Never imported by production."""
import argparse
import copy
import json
import math
import os
from pathlib import Path
import re
import statistics
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))
from validation import nrel4415_benchmark as baseline

DIRECTORY = ROOT / 'benchmarks/WINGOPT-SE-001-v2/xfoil-gate2-v1'
PROTOCOL_HASH = 'a2a7bf6d38ef815a4e1821740456148ad36aacafa47569c531b21c0f2ce93c11'


def load_inputs():
    path = DIRECTORY / 'protocol.json'
    if baseline.sha256(path) != PROTOCOL_HASH:
        raise ValueError('Frozen Gate 2 protocol changed')
    protocol = json.loads(path.read_text(encoding='utf-8'))
    oldpath = baseline.BENCHMARK / 'protocol.json'
    if baseline.sha256(oldpath) != protocol['baseline_protocol_sha256']:
        raise ValueError('Frozen baseline protocol changed')
    old = json.loads(oldpath.read_text(encoding='utf-8'))
    for name, digest in old['frozen_files'].items():
        if baseline.sha256(ROOT / name) != digest:
            raise ValueError('Frozen production file changed: ' + name)
    refs, inputs = baseline.load_development(old)
    saved = baseline.BENCHMARK / 'results/comparison.json'
    if baseline.sha256(saved) != protocol['baseline_comparison_sha256']:
        raise ValueError('Frozen baseline results changed')
    rows = json.loads(saved.read_text(encoding='utf-8'))['rows']
    for ref, row in zip(refs, rows, strict=True):
        cd = ref['measurements'].get('cd_wake', {}).get('value')
        if (ref['record_id'] != row['record_id'] or ref['reynolds'] != row['Re'] or
                ref['alpha_deg'] != row['alpha_deg'] or ref['measurements']['cl']['value'] != row['reference_cl'] or
                cd != row['reference_cd']):
            raise ValueError('Baseline/reference pairing mismatch')
    if sum(r['accepted'] for r in rows) != 15 or sum(r['accepted'] and r['reference_cd'] is not None for r in rows) != 11:
        raise ValueError('Decision population changed')
    return protocol, old, rows, inputs


def export_geometry(reflected=False):
    g = baseline.generate_naca4(4, 40, 15, n_panels=300, cosine=True, invert=False)
    points = list(zip(g.x_coords, g.y_coords))
    if reflected:
        points = [(x, -y) for x, y in reversed(points)]
    return 'WingOpt exact contour' + (' reflected' if reflected else ' upright') + '\n' + ''.join(
        f'{x:.17g} {y:.17g}\n' for x, y in points)


def commands(row, variant, protocol):
    alpha = -row['alpha_deg'] if variant['reflected'] else row['alpha_deg']
    return '\n'.join(['PLOP', 'G', '', 'LOAD foil.dat', 'PPAR', f"N {variant['panels']}", '', '',
        'PANE', 'PSAV pane.dat', 'OPER', f"VISC {row['Re']:.17g}", f"MACH {protocol['mach']}",
        'VPAR', f"N {variant['ncrit']}", 'XTR 1 1', '', f"ITER {protocol['iteration_limit']}",
        'PACC', 'polar.dat', '', f'ALFA {alpha:.17g}', 'PACC', '', 'QUIT', ''])


def parse_polar(text, stdout, alpha, returncode):
    if returncode != 0:
        raise ValueError(f'Process exit {returncode}')
    if 'convergence failed' in stdout.lower():
        raise ValueError('XFOIL convergence failed')
    if 'XFOIL Version 6.99' not in stdout:
        raise ValueError('Unexpected executable banner')
    values = []
    for line in text.splitlines():
        fields = line.split()
        if len(fields) != 7:
            continue
        try:
            numeric = [float(f) for f in fields]
        except ValueError:
            continue
        values.append(numeric)
    if len(values) != 1:
        raise ValueError(f'Expected one saved converged polar row, found {len(values)}')
    a, cl, cd, cdp, cm, upper, lower = values[0]
    if not all(math.isfinite(v) for v in values[0]) or abs(a-alpha) > .0006 or cd <= 0 or not (
            0 <= upper <= 1 and 0 <= lower <= 1):
        raise ValueError('Invalid, nonfinite or mismatched polar row')
    return dict(prediction_cl=cl, prediction_cd=cd, prediction_ld=cl/cd,
                prediction_cd_pressure=cdp, x_transition_upper=upper, x_transition_lower=lower)


def blank_row(source):
    row = copy.deepcopy(source)
    for key in row:
        if key.startswith('prediction_') or key.startswith('x_transition_') or key.endswith(
                ('_signed_difference', '_absolute_difference', '_relative_difference_pct')):
            row[key] = None
    row.update(accepted=False, processed=True, converged=False, stall_flag=None, failure=None)
    return row


def run_case(source, variant, protocol, output, remaining):
    row = blank_row(source)
    row['variant'] = variant['name']
    row['elapsed_seconds'] = 0.0
    if remaining <= 0:
        row['failure'] = 'Campaign wall-time budget exhausted; not attempted'
        return row
    folder = output / variant['name'] / str(source['run'])
    folder.mkdir(parents=True)
    (folder / 'foil.dat').write_text(export_geometry(variant['reflected']), encoding='ascii')
    command = commands(source, variant, protocol)
    (folder / 'commands.txt').write_text(command, encoding='ascii')
    started = time.perf_counter()
    try:
        proc = subprocess.run([protocol['executable']], input=command, capture_output=True, text=True,
            encoding='ascii', errors='replace', cwd=folder,
            timeout=min(protocol['case_timeout_seconds'], remaining),
            creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        stdout = proc.stdout
        (folder / 'stdout.txt').write_text(stdout, encoding='utf-8')
        (folder / 'stderr.txt').write_text(proc.stderr, encoding='utf-8')
        polar = folder / 'polar.dat'
        result = parse_polar(polar.read_text(encoding='ascii') if polar.exists() else '', stdout,
                             -source['alpha_deg'] if variant['reflected'] else source['alpha_deg'], proc.returncode)
        if variant['reflected']:
            result['prediction_cl'] *= -1
            result['prediction_ld'] *= -1
            result['x_transition_upper'], result['x_transition_lower'] = result['x_transition_lower'], result['x_transition_upper']
        row.update(result, accepted=True, converged=True)
        for key in ('cl', 'cd', 'ld'):
            ref = row['reference_' + key]
            if ref is not None:
                diff = baseline.differences(row['prediction_' + key], ref)
                if abs(ref) < {'cl': .1, 'cd': 0, 'ld': 5}[key]:
                    diff['relative_difference_pct'] = None
                row.update({key + '_' + k: v for k, v in diff.items()})
    except subprocess.TimeoutExpired as exc:
        row['failure'] = 'Case timeout; process killed; no prediction accepted'
        (folder / 'stdout.txt').write_bytes(exc.stdout or b'')
        (folder / 'stderr.txt').write_bytes(exc.stderr or b'')
    except (ValueError, OSError) as exc:
        row['failure'] = str(exc)
    row['elapsed_seconds'] = time.perf_counter() - started
    baseline.write_json(folder / 'case.json', row)
    return row


def score(rows, key):
    selected = [r for r in rows if r['accepted'] and r['reference_' + key] is not None]
    errors = [r['prediction_' + key] - r['reference_' + key] for r in selected]
    denominator = sum(abs(r['reference_' + key]) for r in selected)
    return {'scored_count': len(selected), 'mae': sum(map(abs, errors))/len(errors) if errors else None,
            'wape_pct': 100*sum(map(abs, errors))/denominator if denominator else None}


def decision(base_rows, variants, protocol, elapsed):
    c = protocol['criteria']
    base = [r for r in base_rows if r['accepted']]
    ids = {r['run'] for r in base}
    checks = []
    comparisons = {}
    def check(name, passed, detail):
        checks.append({'name': name, 'passed': bool(passed), 'detail': detail})
    for name in ('primary', 'ncrit5', 'ncrit12'):
        selected = [r for r in variants[name] if r['run'] in ids]
        complete = len(selected) == len(base) and all(r['accepted'] for r in selected)
        check(name + ':coverage', complete, f"{sum(r['accepted'] for r in selected)}/{len(base)}")
        matched = {r['run']: r for r in selected if r['accepted']}
        common_base = [b for b in base if b['run'] in matched]
        comparisons[name] = {'baseline': {k: score(common_base, k) for k in ('cl', 'cd', 'ld')},
                             'xfoil': {k: score(selected, k) for k in ('cl', 'cd', 'ld')},
                             'fixed_population': len(base), 'common_population': len(common_base)}
        for k in ('cd', 'ld'):
            b = score(common_base, k)['wape_pct']; x = score(selected, k)['wape_pct']
            passed = complete and b is not None and x is not None and x <= b*(1-c['minimum_cd_ld_wape_relative_reduction']) and b-x >= c['minimum_cd_ld_wape_percentage_point_reduction']
            check(name + ':' + k + '_improvement', passed, {'baseline_wape_pct': b, 'xfoil_wape_pct': x})
        bmae = score(common_base, 'cl')['mae']; xmae = score(selected, 'cl')['mae']
        check(name + ':cl_mae', complete and bmae is not None and xmae <= bmae+c['maximum_cl_mae_increase'],
              {'baseline': bmae, 'xfoil': xmae})
        violations = []
        for b in common_base:
            x = matched[b['run']]
            for k in ('cl', 'cd'):
                if b['reference_' + k] is None:
                    continue
                be = abs(b['prediction_' + k]-b['reference_' + k]); xe = abs(x['prediction_' + k]-x['reference_' + k])
                limit = c['maximum_individual_' + k + '_absolute_error_increase']
                if k == 'cl' and be <= c['already_good_baseline_cl_absolute_error']:
                    limit = min(limit, c['already_good_maximum_cl_error_increase'])
                if xe-be > limit:
                    violations.append({'run': b['run'], 'coefficient': k, 'baseline_error': be, 'xfoil_error': xe, 'limit': limit})
        check(name + ':pointwise_nonregression', complete and not violations, violations)
    primary = {r['run']: r for r in variants['primary']}
    sensitivity = {}
    for name in ('fine', 'reflected'):
        other = {r['run']: r for r in variants[name]}
        complete = all(primary[i]['accepted'] and other[i]['accepted'] for i in ids)
        diffs = {'cl': [], 'cd': [], 'ld_relative': []}
        for i in ids:
            a, b = primary[i], other[i]
            if a['accepted'] and b['accepted']:
                diffs['cl'].append(abs(a['prediction_cl']-b['prediction_cl']))
                diffs['cd'].append(abs(a['prediction_cd']-b['prediction_cd']))
                diffs['ld_relative'].append(abs(a['prediction_ld']-b['prediction_ld'])/max(abs(a['prediction_ld']), 1e-12))
        worst = {k: max(v) if v else None for k, v in diffs.items()}
        sensitivity[name] = {'fixed_population': len(ids), 'paired_count': len(diffs['cl']), 'maxima': worst}
        prefix = 'panel' if name == 'fine' else 'reflection'
        ok = complete and worst['cl'] <= c[prefix+'_maximum_absolute_cl_change'] and worst['cd'] <= c[prefix+'_maximum_absolute_cd_change']
        if name == 'fine':
            ok = ok and worst['ld_relative'] <= c['panel_maximum_relative_ld_change']
        check(name + ':numerical_sensitivity', ok, sensitivity[name])
    attempted = [r['elapsed_seconds'] for rows in variants.values() for r in rows if r['elapsed_seconds'] > 0]
    median = statistics.median(attempted) if attempted else None
    check('runtime', median is not None and median <= c['maximum_median_case_seconds'] and elapsed <= protocol['campaign_budget_seconds'],
          {'median_case_seconds': median, 'campaign_seconds': elapsed, 'attempted': len(attempted)})
    return {'recommendation': 'GO' if all(c['passed'] for c in checks) else 'STOP', 'checks': checks,
            'head_to_head': comparisons, 'sensitivity': sensitivity, 'validated': False}


def run(output):
    protocol, old, rows, inputs = load_inputs()
    if baseline.sha256(Path(protocol['executable'])) != protocol['executable_sha256']:
        raise ValueError('XFOIL executable differs from frozen protocol')
    output = Path(output).resolve()
    baseline.ensure_empty(output)
    output.mkdir(parents=True, exist_ok=True)
    baseline.write_json(output / 'execution_start.json', {'protocol_sha256': PROTOCOL_HASH,
        'runner_sha256': baseline.sha256(Path(__file__)), 'started_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'executable_sha256': protocol['executable_sha256'], 'input_sha256': inputs})
    started = time.perf_counter()
    variants = {}
    for variant in protocol['variants']:
        outcomes = []
        for source in rows:
            outcomes.append(run_case(source, variant, protocol, output,
                                     protocol['campaign_budget_seconds']-(time.perf_counter()-started)))
        variants[variant['name']] = outcomes
        print(variant['name'], sum(r['accepted'] for r in outcomes), '/', len(outcomes), 'converged', flush=True)
    elapsed = time.perf_counter()-started
    report = {'protocol_sha256': PROTOCOL_HASH, 'baseline_rows': rows, 'variants': variants,
              'metrics': {n: baseline.metric_summary(rs, old) for n, rs in variants.items()},
              'decision': decision(rows, variants, protocol, elapsed), 'elapsed_seconds': elapsed,
              'validated': False, 'whole_wing_validated': False, 'locked_label_files_opened': []}
    baseline.write_json(output / 'comparison.json', report)
    baseline.write_csv(output / 'comparison.csv', [r for rs in variants.values() for r in rs])
    baseline.write_json(output / 'artifact_hashes.json', {p.relative_to(output).as_posix(): baseline.sha256(p)
                        for p in sorted(output.rglob('*')) if p.is_file() and p.name != 'artifact_hashes.json'})
    print(json.dumps(report['decision'], indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    run(parser.parse_args().output)
