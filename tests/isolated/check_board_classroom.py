"""One local institutional ZIP and a fresh 40-person class, with no real student data."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from math import ceil, isfinite
import os
from pathlib import Path
import re
import signal
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE),str(ROOT)]
import check_first_release as release
from check_course_board_records import receipt, verify
from scripts.maintenance import qa_run
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _read, _require, _cli_path

DRIVER = 'tests/isolated/board_load_lesson.py'
FILES = (*release.HARNESS, DRIVER, 'scripts/demo_python_class.py', 'tests/isolated/board_load_clients.py',
         'tests/isolated/institution_capacity.py', 'tests/isolated/institution_capacity_export.py',
         'tests/isolated/python_class_load.py')
IMAGES = ('first.png','second.png','published.png')


def validate(obs):
    assert obs['independent_ledger'] is obs['loopback_browser'] is True
    assert obs['students']==obs['logged_out']==obs['login']['students']==40
    assert obs['official_receipts']==obs['distinct_versions']==80
    for phase,scores in [('first',{'100':20,'60':20}),('second',{'0':20,'100':20})]:
        wave=obs[phase]
        assert wave['students']==wave['submissions']==40 and wave['replayed']==8
        assert wave['score_counts']==scores
    phases={'initial':(0,0,0,0),'connect':(40,0,0,0),'first':(40,40,0,40),'second':(40,40,40,80)}
    samples=obs['samples']
    assert [row['phase'] for row in samples]==[k for k in phases for row in samples if row['phase']==k]
    for phase in ('login','first','second'):
        row=obs[phase]
        for key in ('catalog_retries','result_retries','retries_429','retries_busy'):
            assert type(row[key]) is int and row[key]>=0
        for key in (('login_to_starter_seconds',) if phase=='login' else
                    ('receipt_seconds','receipt_to_publication_seconds','request_to_score_seconds')):
            delay=row[key]
            assert 0<=delay['p95']<=delay['max'] and isfinite(delay['max'])
    times=sorted(r['display_seconds'] for r in samples)
    assert times and 0<=times[0] and isfinite(times[-1])
    assert obs['display_seconds']==dict(p95=times[ceil(.95*len(times))-1],max=times[-1])
    assert all(a['at']<b['at'] for a,b in zip(samples,samples[1:]))
    previous=(0,0,0,0)
    for phase,end in phases.items():
        rows=[r for r in samples if r['phase']==phase]
        assert rows and (phase in ('initial','connect') or any(r['waiting'] for r in rows))
        for r in rows:
            assert set(r)=={'phase','at','display_seconds','accepted','submitted','resubmitted',
                            'published','waiting','errors'}
            assert all(type(r[k]) is int and r[k]>=0 for k in
                       ('accepted','submitted','resubmitted','published','waiting','errors'))
            assert r['errors']==0 and r['published']+r['waiting']==r['submitted']
            assert 0<=r['resubmitted']<=r['submitted']<=r['accepted']<=40
            now=(r['accepted'],r['submitted'],r['resubmitted'],r['published']+r['resubmitted'])
            assert all(a<=b<=c for a,b,c in zip(previous,now,end,strict=True))
            previous=now
        assert previous==end


def lesson(work):
    from check_board_mac_pair import env
    # Print only known step names or fault locations. No credentials or response bodies.
    with subprocess.Popen([sys.executable,'-IB',work/DRIVER],cwd=work,env=env(),start_new_session=True,
                          stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL) as proc:
        try:
            out,_=proc.communicate(timeout=1200)
        except BaseException:
            if proc.poll() is None:
                os.killpg(proc.pid,signal.SIGTERM)
                try:
                    proc.wait(20)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid,signal.SIGKILL)
            raise
    steps=[line for line in out.decode(errors='replace').splitlines()
           if re.fullmatch(r'PASS (?:roster|enrollment|connected|first|second|complete)'
                           r'|FAILED [a-z_]+\.py \d+ [A-Za-z0-9]+|HTTP \d{3}',line)]
    print(' · '.join(steps),flush=True)
    _require(proc.returncode==0 and steps==['PASS '+k for k in
             ('roster','enrollment','connected','first','second','complete')], 'Classroom trial interrupted')
    shots=work/'screens'
    assert {p.name for p in shots.iterdir()}=={'metrics.json',*IMAGES}
    obs=json.loads(_read(shots/'metrics.json',1<<18))
    validate(obs)
    return obs


def run(archive,pin,output):
    from check_first_course_board import preflight
    from check_board_mac_pair import digest, env
    from check_mac_pair import _size
    from institution_guard import exclusive_rehearsal
    preflight()
    source,info=release.read_archive(archive,pin)
    files,count=release.packaged_files(source,info['wheel_sha256'])
    harness={p:_read(ROOT/p,1<<20) for p in FILES}
    inputs={**files,**harness}
    assert len(inputs)==len(files)+len(harness)
    with exclusive_rehearsal(), qa_run.attempt(output,archive.parent,preserve_busy=True,
                                              mac_classroom=sys.platform=='darwin') as (work,report):
        release._stage(work,inputs)
        web=work/'web'
        release._run('npm ci',['npm','ci','--offline','--no-audit','--no-fund'],web,env())
        release._run('Next.js build',['npm','run','build'],web,env())
        assert (web/'.next/BUILD_ID').is_file()
        print('QA · '+info['edition']+' · 40 local clients',flush=True)
        obs=lesson(work)
        assert all((work/p).read_bytes()==raw for p,raw in inputs.items())
        assert all(_read(ROOT/p,1<<20)==raw for p,raw in harness.items())
        assert digest(archive)==pin
        images={}
        for name in IMAGES:
            raw=_read(work/'screens'/name,1<<20)
            assert raw.startswith(b'\x89PNG\r\n\x1a\n') and raw.endswith(b'IEND\xaeB`\x82')
            _write(output/name,raw)
            images[name]=sha256(raw).hexdigest()
            assert digest(output/name)==images[name]
        report.update(info,**obs,images=images,wheel_entries=count,passed=True,synthetic=True,
                      production_approved=False,local_https=True,google_signin=False,next_build=True,
                      temporary_bytes=_size(work),harness={k:sha256(v).hexdigest() for k,v in harness.items()})
    result=json.loads(_read(output/'summary.json',1<<18))
    _require(result==dict(report,scratch_removed=True) or result==dict(
        report,scratch_removed=False,retained_empty_directories=2),'Inspect retained scratch before proceeding')
    for stage in output.glob('work-*'):
        assert list(stage.iterdir())==[stage/'build'] and not any((stage/'build').iterdir())
    print('PASS · '+info['edition']+' · 80 receipts, 16 replays, 40 logouts',flush=True)


COMMIT='f199b2ad85c338aaf65f8ed2c83f99de96b45ca4'
PIN='2fa8baf15c4b7f276b73ae392c1ed7bcdbcaa08c8408693d75802b23da1e85e9'
RECORDS=ROOT/'docs/testing/assets/seat137'


def replay(media):
    # Verify the delivered archives and the paired cleanup receipts without staging a new installation.
    package=media/('Autograde-Portal-Review-'+COMMIT[:12])
    target=package/'candidate'
    verify(target,PIN)
    build=receipt(package)
    version=json.loads(_read(target/'portal/release.json',8192))
    assert build['candidate_sha256']==PIN and version['source_commit']==build['source_commit']==COMMIT
    assert version['trial'] is True and version['production_approved'] is False
    safety=receipt(RECORDS/'safety')
    assert safety['passed_cases']==96
    assert safety['modules']==['stable_run','qa_run','board_classroom_records']
    total=0
    samples=0
    for edition in ('standard','google'):
        folder=RECORDS/edition
        obs=receipt(folder,classroom=True)
        validate(obs)
        entry=version['editions'][edition]
        assert obs['source_commit']==COMMIT and obs['edition']==edition
        assert obs['archive_sha256']==entry['zip_sha256']==build['installers'][edition]
        assert obs['server_sha256']==entry['server_sha256'] and obs['wheel_sha256']==entry['wheel_sha256']
        assert obs['local_https'] is obs['synthetic'] is obs['next_build'] is True
        assert obs['google_signin'] is False
        assert obs['images']=={name:sha256(_read(folder/name,1<<20)).hexdigest() for name in IMAGES}
        assert obs['harness']=={p:sha256(_read(ROOT/p,1<<20)).hexdigest() for p in FILES}
        samples+=len(obs['samples'])
        total+=obs['temporary_bytes']
        print(edition,len(obs['samples']),'회 대조 · 공식 접수 80건 · 중복 요청 16건 · 로그아웃 40명')
    query=receipt(RECORDS/'query')
    installation=json.loads(_read(target/'source/inputs.json',1<<18))['inputs']['installation']
    for path in ('src/autograde/instructor_assignment_catalog.py','src/autograde/instructor_course_board_browser.py'):
        assert installation[path]==sha256(_read(ROOT/path,1<<20)).hexdigest()
    assert query['updated']==installation['src/autograde/instructor_assignment_catalog.py']
    assert query['same_results'] is True and len(query['reads'])==6
    for a,b in zip(query['reads'][:3],query['reads'][3:],strict=True):
        assert a['scope']==b['scope'] and a['history']==0 and b['history']==11000
        assert b['updated']<=a['updated']*2 and b['updated']<b['previous']
    regression=receipt(RECORDS/'regression')
    assert regression['unique_tests']==790 and regression['failures']==regression['errors']==regression['skipped']==0
    chrome=receipt(RECORDS/'browser')
    assert chrome['views']==16 and chrome['real_poll'] and chrome['stable_refresh_layout']
    retry=receipt(RECORDS/'interruption')
    assert all(retry[k] is True for k in ('auto_resumed','manual_recovered','offline_recovered',
                                          'paused_request_interrupted','stale_marked'))
    reading=receipt(RECORDS/'reading')
    assert reading['guide']==sha256(_read(ROOT/'docs/guide/board-capacity.html',1<<16)).hexdigest()
    assert reading['offline'] and reading['keyboard'] and not reading['external_requests']
    assert reading['samples']==samples
    assert reading['views']==20
    print('두 설치판과 시험 기록 일치 · 두 판의 임시 파일 합계',total,'바이트')


if __name__=='__main__':
    if not __debug__:
        raise SystemExit('Assertions required')
    os.umask(0o077)
    parser=ArgumentParser(description=__doc__,allow_abbrev=False)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--verify',metavar='MEDIA',type=_cli_path,help='Check saved results and both ZIPs only')
    mode.add_argument('--archive',type=_cli_path,help='Run one new synthetic class from this trusted ZIP')
    parser.add_argument('--sha256')
    parser.add_argument('--output',type=_cli_path)
    args=parser.parse_args()
    if args.verify and args.sha256 is None and args.output is None:
        replay(args.verify)
    elif args.archive and args.sha256 and args.output:
        run(args.archive,args.sha256,args.output)
    else:
        parser.error('Use --verify MEDIA or --archive FILE --sha256 PIN --output NEW_FOLDER')
