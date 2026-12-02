"""Fail-closed parsing and decision checks without running XFOIL."""
import copy
import json
from pathlib import Path
import sys
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from validation import xfoil_gate2 as gate
from validation import xfoil_gate2_audit as audit


def test_development_only_input_guard(monkeypatch):
    real = Path.open
    def guarded(path, *args, **kwargs):
        name = path.as_posix().lower()
        assert not any(x in name for x in ('locked_validation.jsonl', '/raw/nasa/', '/raw/ostowari/'))
        return real(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'open', guarded)
    _, _, rows, _ = gate.load_inputs()
    assert len(rows) == 36
    assert sum(r['reference_cd'] is not None for r in rows) == 15


@pytest.mark.parametrize('text,stdout,code', [
    ('', 'XFOIL Version 6.99', 0),
    ('2 .4 .01 .001 0 .4 .5', 'XFOIL Version 6.99\nVISCAL: Convergence failed', 0),
    ('2 nan .01 .001 0 .4 .5', 'XFOIL Version 6.99', 0),
    ('3 .4 .01 .001 0 .4 .5', 'XFOIL Version 6.99', 0),
    ('2 .4 -.01 .001 0 .4 .5', 'XFOIL Version 6.99', 0),
    ('2 .4 .01 .001 0 .4 .5', 'XFOIL Version 6.99', 1),
])
def test_failed_polar_never_becomes_prediction(text, stdout, code):
    with pytest.raises(ValueError):
        gate.parse_polar(text, stdout, 2, code)


def test_signed_ld_and_pressure_drag_separation():
    r = gate.parse_polar('-2 -.4 .01 .002 0 .4 .5', 'XFOIL Version 6.99', -2, 0)
    assert r['prediction_ld'] == -40
    assert r['prediction_cd'] == .01


def test_export_preserves_full_precision_and_reflection():
    normal = [tuple(map(float, line.split())) for line in gate.export_geometry().splitlines()[1:]]
    reflected = [tuple(map(float, line.split())) for line in gate.export_geometry(True).splitlines()[1:]]
    source = gate.baseline.generate_naca4(4, 40, 15, n_panels=300, cosine=True, invert=False)
    assert normal == list(zip(source.x_coords, source.y_coords))
    assert reflected == [(x, -y) for x, y in reversed(normal)]
    assert len(normal) == 601


def perfect_variants(base, protocol):
    variants = {}
    for spec in protocol['variants']:
        rows = copy.deepcopy(base)
        for r in rows:
            r['elapsed_seconds'] = .1
            if r['accepted']:
                r['prediction_cl'] = r['reference_cl']
                if r['reference_cd'] is not None:
                    r['prediction_cd'] = r['reference_cd']
                    r['prediction_ld'] = r['reference_ld']
        variants[spec['name']] = rows
    return variants


def test_missing_baseline_point_fails_even_if_remaining_predictions_perfect():
    p, _, base, _ = gate.load_inputs()
    variants = perfect_variants(base, p)
    assert gate.decision(base, variants, p, 18)['recommendation'] == 'GO'
    next(r for r in variants['primary'] if r['accepted'])['accepted'] = False
    d = gate.decision(base, variants, p, 18)
    assert d['recommendation'] == 'STOP'
    assert not next(c for c in d['checks'] if c['name'] == 'primary:coverage')['passed']


def test_existing_output_is_preserved(tmp_path):
    (tmp_path / 'keep').write_text('original')
    with pytest.raises(ValueError, match='nonempty'):
        gate.baseline.ensure_empty(tmp_path)
    assert (tmp_path / 'keep').read_text() == 'original'


def test_terminal_audit_distinguishes_both_local_marching_warnings():
    stdout = ('XFOIL Version 6.99\nMRCHUE: Convergence failed at 91\n'
              'MRCHDU: Convergence failed at 57\nPoint written to save file polar.dat')
    assert audit.terminal_polar('2 .4 .01 .001 0 .4 .5', stdout, 2)['prediction_cl'] == .4
    with pytest.raises(ValueError):
        audit.terminal_polar('2 .4 .01 .001 0 .4 .5', stdout+'\nVISCAL:  Convergence failed', 2)
    with pytest.raises(ValueError):
        audit.terminal_polar('2 .4 .01 .001 0 .4 .5', 'XFOIL Version 6.99', 2)


def test_saved_audit_reproduces_without_reserved_labels_or_solver(monkeypatch, tmp_path):
    real = Path.open
    def guarded(path, *args, **kwargs):
        assert not any(x in path.as_posix().lower() for x in ('locked_validation.jsonl', '/raw/nasa/', '/raw/ostowari/'))
        return real(path, *args, **kwargs)
    monkeypatch.setattr(Path, 'open', guarded)
    monkeypatch.setattr(gate.subprocess, 'run', lambda *a, **k: pytest.fail('Audit must not rerun solver'))
    audit.audit(gate.DIRECTORY/'results', tmp_path)
    expected = gate.DIRECTORY/'terminal-audit-v2'
    for name in ('audit.json','comparison.csv','artifact_hashes.json'):
        assert (tmp_path/name).read_bytes() == (expected/name).read_bytes()


def test_saved_results_denominators_and_independent_error_arithmetic():
    result = json.loads((gate.DIRECTORY/'terminal-audit-v2/audit.json').read_text())
    _, _, base, _ = gate.load_inputs()
    ids = {r['run'] for r in base if r['accepted'] and r['reference_cd'] is not None}
    rows = [r for r in result['variants']['primary'] if r['run'] in ids]
    assert len(rows) == 11 and all(r['accepted'] for r in rows)
    assert len(result['settings_checks']) == 180 and all(r['passed'] for r in result['settings_checks'])
    for key in ('cd','ld'):
        wape = 100*sum(abs(r['prediction_'+key]-r['reference_'+key]) for r in rows)/sum(abs(r['reference_'+key]) for r in rows)
        assert result['decision']['head_to_head']['primary']['xfoil'][key]['wape_pct'] == pytest.approx(wape)
    for variants in result['variants'].values():
        assert len(variants) == 36 and sum(r['reference_cd'] is None for r in variants) == 21
        for row in variants:
            if not row['accepted']:
                assert all(row['prediction_'+key] is None for key in ('cl','cd','ld'))
    assert result['decision']['recommendation'] == 'STOP'
