"""Offline campaign lifecycle: freeze -> run once -> replay from raw evidence."""
import argparse
import csv
import datetime
import importlib.metadata
import os
from pathlib import Path
import platform
import subprocess
import sys
import time

import assess
import common as c


def utc():
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def verify_hashes(base, hashes):
    bad = []
    for name,value in hashes.items():
        path = base/name
        if not path.is_file() or c.sha(path)!=value:
            bad.append(name)
    return bad


def freeze():
    if (c.HERE/'freeze.json').exists() or (c.HERE/'results').exists():
        raise ValueError('Protocol already frozen or campaign output exists; no refreeze')
    if c.sha(c.EXE)!=c.EXE_HASH:
        raise ValueError('Executable hash changed')
    p = c.read_json(c.HERE/'protocol.json')
    assert len(list(c.matrix(p)))==315
    test = subprocess.run([sys.executable,'-B','-m','pytest',str(c.HERE/'test_gate.py'),'-q','-p','no:cacheprovider'],
                          capture_output=True,text=True,cwd=c.ROOT)
    (c.HERE/'pre_execution_tests.txt').write_text(test.stdout+'\n'+test.stderr,encoding='utf-8')
    print(test.stdout,flush=True)
    if test.returncode:
        raise ValueError('Pre-execution tests failed')
    geometry = c.geometry_check(c.points())
    c.write_json(c.HERE/'geometry_preflight.json',geometry)
    for name,points in [('geometry.dat',c.points()),('reflected_geometry.dat',c.reflect(c.points()))]:
        (c.HERE/name).write_text(c.export(points),encoding='ascii')
    protected = c.protected_inventory()
    c.write_json(c.HERE/'protected_before.json',protected)
    files = [f for f in c.HERE.rglob('*') if f.is_file() and '__pycache__' not in f.parts]
    c.write_json(c.HERE/'freeze.json',{'frozen_utc':utc(),'aerodynamic_points_executed_before_freeze':0,
        'files':{f.relative_to(c.HERE).as_posix():c.sha(f) for f in sorted(files)},
        'executable_sha256':c.EXE_HASH,'python':sys.version,'platform':platform.platform(),
        'packages':{k:importlib.metadata.version(k) for k in ('numpy','matplotlib','pytest')},
        'protected_count':len(protected), 'generator_sha256':c.sha(c.ROOT/'backend/geometry/naca_generator.py'),
        'configuration_sha256':c.sha(c.ROOT/'backend/config.py')})
    print('FROZEN',c.sha(c.HERE/'freeze.json'),'protected',len(protected),flush=True)


def check_freeze(live_executable=True):
    lock = c.read_json(c.HERE/'freeze.json')
    bad = verify_hashes(c.HERE,lock['files'])
    if live_executable and c.sha(c.EXE)!=lock['executable_sha256']:
        bad.append('executable')
    bad += verify_hashes(c.ROOT,c.read_json(c.HERE/'protected_before.json'))
    if bad:
        raise ValueError('Protected/frozen file mismatch: '+repr(bad))
    return lock


def run_process(args,command,folder,timeout):
    """Direct file streams preserve partial output after timeout or interruption."""
    state = {'exit_code':None,'execution_status':'launch_failed','process_id':None}
    start = time.perf_counter()
    proc = None
    with (folder/'stdout.txt').open('wb') as out,(folder/'stderr.txt').open('wb') as err:
        try:
            proc = subprocess.Popen(args,stdin=subprocess.PIPE,stdout=out,stderr=err,cwd=folder,
                env=c.environment(folder),creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
            state['process_id'] = proc.pid
            proc.communicate(command.encode('ascii'),timeout=timeout)
            state.update(exit_code=proc.returncode,execution_status='completed')
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate()
            state.update(exit_code=proc.returncode,execution_status='timeout')
        except KeyboardInterrupt:
            if proc:
                proc.kill()
                proc.communicate()
                state['exit_code'] = proc.returncode
            state['execution_status'] = 'interrupted'
        except OSError as exc:
            state['error'] = str(exc)
        finally:
            if proc and proc.poll() is None:
                proc.kill()
                proc.wait()
    state['runtime_seconds'] = time.perf_counter()-start
    return state


def one(spec,folder,p,remaining,stopped=False):
    c.fresh(folder)
    (folder/'foil.dat').write_text(c.export(c.reflect(c.points()) if spec['reflected'] else c.points()),encoding='ascii')
    (folder/'commands.txt').write_text(c.commands(spec),encoding='ascii')
    meta = {'attempted':False,'execution_status':'unattempted','runtime_seconds':0.,'exit_code':None,
            'started_utc':None,'executable_sha256':c.EXE_HASH,'timeout_seconds':None}
    if remaining <= 0 or stopped:
        meta['reason'] = 'campaign stopped' if stopped else 'campaign budget exhausted'
    else:
        if c.sha(c.EXE)!=c.EXE_HASH:
            raise ValueError('Executable changed during campaign')
        meta.update(attempted=True,execution_status='running',started_utc=utc(),
                    timeout_seconds=min(p['process_timeout_seconds'],remaining))
        c.write_json(folder/'metadata.json',meta)
        meta.update(run_process([str(c.EXE)],c.commands(spec),folder,meta['timeout_seconds']))
    c.write_json(folder/'metadata.json',meta)
    return assess.parse_attempt(folder,spec,meta)


def reconstruct(source,p):
    rows = []
    for spec in c.matrix(p):
        folder = source/spec['id']
        if (folder/'metadata.json').exists():
            meta = c.read_json(folder/'metadata.json')
            if meta['execution_status']=='running':
                meta['execution_status'] = 'interrupted_unfinalized'
        else:
            meta = {'attempted':False,'execution_status':'unattempted','runtime_seconds':0.,'exit_code':None,
                    'reason':'missing metadata after interruption','executable_sha256':None}
        rows.append(assess.parse_attempt(folder,spec,meta))
    return rows


def csv_write(path,rows):
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with path.open('w',newline='',encoding='utf-8') as f:
        writer = csv.DictWriter(f,fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: __import__('json').dumps(v,sort_keys=True) if isinstance(v,(dict,list)) else v for k,v in row.items()})


def plots(output,rows,p):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    import numpy as np
    plt.rcParams.update({'font.size':9,'svg.hashsalt':'xfoil-section-polar-v1'})
    directory = c.fresh(output/'plots')
    flags,_ = assess.discontinuities(rows,p)
    for group,nodes,reflected in p['groups']:
        fig,axs = plt.subplots(4,3,figsize=(14,13),sharex=True)
        for j,speed in enumerate(p['speeds']):
            selected = {r['alpha']:r for r in rows if r['group']==group and r['speed']==speed}
            for i,key in enumerate(assess.METRICS):
                values = [selected[a]['mapped'][key] if a in selected and selected[a]['accepted'] else np.nan for a in p['incidences']]
                ax=axs[i,j]
                ax.plot(p['incidences'],values,'o-',lw=1,ms=3)
                flagged=[f['alpha'] for f in flags if f['group']==group and f['speed']==speed and f['quantity']==key]
                if flagged:
                    ax.scatter(flagged,[selected[a]['mapped'][key] for a in flagged],facecolors='none',edgecolors='red',s=60,label='automatic flag')
                    ax.legend(fontsize=7)
                ax.grid(alpha=.25)
                ax.set_ylabel(key if key!='ld' else 'signed Cl/Cd')
                ax.set_title(f'{speed:g} m/s; Re={p["reynolds"][j]:.4f}')
                if i==3:
                    ax.set_xlabel('Inverted reference incidence (deg)')
        fig.suptitle(f'{group}: {nodes} nodes; unsmoothed; invalid/missing points are gaps'+ ('; reflection sign-mapped' if reflected else ''))
        fig.tight_layout(rect=(0,0,1,.97))
        fig.savefig(directory/f'{group}.png',dpi=130)
        fig.savefig(directory/f'{group}.svg',metadata={'Date':None})
        plt.close(fig)
    fig,axs=plt.subplots(5,1,figsize=(14,12),sharex=True)
    for ax,(group,nodes,_) in zip(axs,p['groups']):
        grid=np.full((3,21),np.nan)
        for j,speed in enumerate(p['speeds']):
            for i,a in enumerate(p['incidences']):
                r=next((r for r in rows if r['group']==group and r['speed']==speed and r['alpha']==a),None)
                if r and r.get('last_iteration') is not None:
                    grid[j,i]=r['last_iteration']
                if r and not r['accepted']:
                    ax.text(i,j,'X',ha='center',va='center',color='red',fontweight='bold')
                elif r and r.get('warning_count'):
                    ax.text(i,j,'w',ha='center',va='center',color='white')
        im=ax.imshow(grid,aspect='auto',vmin=0,vmax=200,cmap='viridis')
        ax.set_yticks(range(3),[f'Re {re:.0f}' for re in p['reynolds']])
        ax.set_title(f'{group}, {nodes} nodes: last iteration; X invalid, w warnings, blank missing telemetry')
    axs[-1].set_xticks(range(21),p['incidences'],rotation=45)
    axs[-1].set_xlabel('Inverted reference incidence (deg)')
    fig.colorbar(im,ax=axs.ravel().tolist(),label='Last reported iteration',fraction=.025,pad=.02)
    fig.savefig(directory/'difficulty.png',dpi=130,bbox_inches='tight')
    plt.close(fig)


def report(output,rows,p,executed,audit_ok,visual=None):
    result = assess.decision(rows,p,executed,audit_ok,visual)
    c.write_json(output/'ledger.json',rows)
    csv_write(output/'ledger.csv',rows)
    c.write_json(output/'decision.json',result)
    csv_write(output/'panel_comparisons.csv',[dict(speed=x['speed'],alpha=x['alpha'],quantity=k,**v) for x in result['comparisons'] for k,v in x['panel'].items()])
    csv_write(output/'convergence_difficulty.csv',[{k:r.get(k) for k in ('id','group','nodes','alpha','reynolds','speed','attempted','accepted','last_iteration','classification','warning_count','warning_counts','runtime_seconds','failure_reasons')} for r in rows])
    plots(output,rows,p)
    recommendations={'A':'proceed to multi-geometry XFOIL qualification','B':'XFOIL usable only over a restricted range and requires a new protocol','C':'do not proceed until the numerical issue is resolved'}
    lines=[f'# Engineering decision: {result["status"]}', '',
           f'Full-grid coverage claim: **{result["coverage_claim"]}**.',
           f'**Recommendation {result["recommendation"]}: {recommendations[result["recommendation"]]}.**','',
           'This gate concerns only the 63 sampled section operating points. No experimental accuracy, whole-wing validity, unsampled-condition reliability or GP-training suitability follows.', '',
           '| Group | Attempted | Accepted / required |','|---|---:|---:|']
    for g,v in result['coverage'].items():
        lines.append(f'| {g} | {v["attempted"]} | {v["accepted"]} / 63 |')
    lines += ['', '## Fine-panel maxima', '', '| Quantity | Difference | Limit | Speed | Incidence | Compared |','|---|---:|---:|---:|---:|---:|']
    for k,v in result['fine_maxima'].items():
        lines.append(f'| {k} | {v["value"]:.9g} | {v["limit"]} | {v["speed"]} | {v["alpha"]} | {v["compared"]}/63 |' if v else f'| {k} | unavailable | | | | 0/63 |')
    panels=[(x,k,v) for x in result['comparisons'] for k,v in x['panel'].items()]
    lines += ['', 'L/D differences are relative to max(abs(primary signed L/D), 1). Other differences are absolute.', '',
              f'Panel settling across all required comparisons: **{result["panel_settling"]}**. Non-monotonic quantity/point cases: {sum(v["non_monotonic"] for _,_,v in panels)}. Not-settling cases: {sum(v["not_settling"] for _,_,v in panels)}. Fine-limit violations: {sum(v["unstable"] for _,_,v in panels)}. Unstable missing point comparisons: {sum(x["panel_unstable_missing_comparison"] for x in result["comparisons"])}.',
              'Every signed increment, rounding allowance and flag is retained in panel_comparisons.csv. Contracting oscillations are flagged but may pass. No formal asymptotic convergence order is claimed.', '', '## Reflection and reproducibility','']
    reflected=[x for x in result['comparisons'] if x['reflection']]
    lines += [f'Reflection comparisons: {len(reflected)}/63; failures: {sum(not x["reflection"]["passed"] for x in reflected)}. Independent repeats matching all seven saved values: {sum(x["repeat"] for x in result["comparisons"])}/63.']
    for k in (*assess.METRICS,'top','bottom'):
        worst=max(reflected,key=lambda x:x['reflection']['differences'][k]) if reflected else None
        if worst:
            lines.append(f'- Maximum mapped {k} difference: {worst["reflection"]["differences"][k]:.9g}, speed {worst["speed"]}, incidence {worst["alpha"]}.')
    lines += ['', 'Raw/reflected/mapped coefficients and swapped transition identities are retained in decision.json.', '', '## Polar quality and visual review','',
              f'Automatic flags: {len(result["polar_flags"])}; unresolved: {len(result["unresolved_polar_flags"])}. All 15 sets/endpoints visually reviewed: {result["visual_review_complete"]}.',
              str((visual or {}).get('notes','Visual review pending; no PASS until completed.')),'', '## Failed and fragile points','',
              f'Invalid/missing points: {len(result["failed_points"])}; accepted warning/near-limit points: {len(result["fragile_points"])}. Complete locations/reasons are below and in ledger.csv; difficulty.png maps iterations, warnings and failures.','']
    for r in result['failed_points']:
        lines.append(f'- {r["id"]} (alpha {r["alpha"]}, speed {r["speed"]}): '+ '; '.join(r['reasons']))
    for r in result['fragile_points']:
        lines.append(f'- {r["id"]}: {r["classification"]}, iteration {r["iterations"]}, warnings {r["warnings"]}.')
    lines += ['', '## Frozen assumptions and provenance','',
              'Mach 0; Ncrit 9; trips x/c=1 on both surfaces; 200 iterations; independent cold processes; 10 seconds/point and 900 seconds/campaign. Defaults, executable and pre-execution code/test hashes are in protocol.json and freeze.json. Generator reference chord=1, physical reference chord=0.25 m; XFOIL geometric chord(s) are recorded per attempt, with no normalization.',
              f'freeze.json SHA256: `{c.sha(c.HERE/"freeze.json")}`.',
              f'protocol.json SHA256: `{c.sha(c.HERE/"protocol.json")}`.',
              f'Executable SHA256: `{c.EXE_HASH}`.',
              'These transition/compressibility choices are modelling assumptions, not experimentally matched conditions. No production or previous evidence changes are required.', '']
    (output/'REPORT.md').write_text('\n'.join(lines),encoding='utf-8')
    return result


def seal(output):
    c.write_json(output/'artifact_hashes.json',{f.relative_to(output).as_posix():c.sha(f) for f in sorted(output.rglob('*')) if f.is_file() and f.name!='artifact_hashes.json'})


def run():
    check_freeze()
    p=c.read_json(c.HERE/'protocol.json')
    # Geometry failure precedes output creation and any solver process.
    c.geometry_check(c.points())
    output=c.fresh(c.HERE/'results')
    c.write_json(output/'execution_start.json',{'started_utc':utc(),'freeze_sha256':c.sha(c.HERE/'freeze.json'),
                 'executable_sha256':c.sha(c.EXE),'requested':315})
    start=time.perf_counter()
    stopped=False
    rows=[]
    try:
        for spec in c.matrix(p):
            row=one(spec,output/spec['id'],p,p['campaign_seconds']-(time.perf_counter()-start),stopped)
            rows.append(row)
            stopped |= row['execution_status']=='interrupted'
            if len(rows)%21==0:
                print(spec['group'],spec['speed'],'accepted',sum(r['accepted'] for r in rows[-21:]),'/21',flush=True)
    except (KeyboardInterrupt,Exception) as exc:
        stopped=True
        c.write_json(output/'interruption.json',{'error':repr(exc),'utc':utc()})
    elapsed=time.perf_counter()-start
    rows=reconstruct(output,p)
    preservation=verify_hashes(c.ROOT,c.read_json(c.HERE/'protected_before.json'))
    c.write_json(output/'execution_end.json',{'ended_utc':utc(),'elapsed_seconds':elapsed,'stopped':stopped,
                 'protected_changed':preservation,'requested':315,'attempted':sum(r['attempted'] for r in rows)})
    result=report(output,rows,p,True,not preservation)
    seal(output)
    print(result['status'],result['recommendation'],result['coverage'],flush=True)


def replay(destination,visual_path=None):
    check_freeze(live_executable=False)
    source=c.HERE/'results'
    p=c.read_json(c.HERE/'protocol.json')
    bad=[]
    if (source/'artifact_hashes.json').exists():
        bad=verify_hashes(source,c.read_json(source/'artifact_hashes.json'))
    else:
        bad=['missing final artifact manifest (interrupted/unauditable campaign)']
    destination=Path(destination).resolve()
    if destination.parent!=c.HERE:
        raise ValueError('Replay output must be a new immediate child of benchmark directory')
    output=c.fresh(destination)
    rows=reconstruct(source,p)
    visual=c.read_json(visual_path) if visual_path else None
    if visual:
        c.write_json(output/'visual_review.json',visual)
    result=report(output,rows,p,(source/'execution_start.json').exists(),not bad,visual)
    saved=c.read_json(source/'ledger.json') if (source/'ledger.json').exists() else None
    original=assess.decision(rows,p,(source/'execution_start.json').exists(),not bad)
    original_saved=c.read_json(source/'decision.json') if (source/'decision.json').exists() else None
    c.write_json(output/'replay_verification.json',{'raw_hash_failures':bad,'ledger_exact_match':rows==saved,
        'original_decision_exact_match':original==original_saved,'protected_changed':verify_hashes(c.ROOT,c.read_json(c.HERE/'protected_before.json')),
        'source_manifest_sha256':c.sha(source/'artifact_hashes.json') if (source/'artifact_hashes.json').exists() else None,
        'solver_processes_started':0,'freeze_sha256':c.sha(c.HERE/'freeze.json')})
    seal(output)
    print(result['status'],result['recommendation'],'raw failures',bad,'ledger exact',rows==saved,'decision exact',original==original_saved)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['freeze','run','replay'])
    parser.add_argument('--output',type=Path)
    parser.add_argument('--visual',type=Path)
    args=parser.parse_args()
    if args.action=='freeze':
        freeze()
    elif args.action=='run':
        run()
    else:
        if args.output is None:
            parser.error('replay needs --output; raw results are never overwritten')
        replay(args.output,args.visual)
