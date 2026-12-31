"""One Mac extraction, two independent portal ZIPs, synthetic IDE submissions only."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import platform
import re
import runpy
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE),str(ROOT)]
import check_first_release as release
from check_course_board_records import CANDIDATE, COMMIT, receipt, verify
from institution_guard import exclusive_rehearsal
from scripts.maintenance import qa_run, stable_run
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _read, _require, _cli_path


MAC = '49a917e77c37e6f472d1b1a026b38f3033ee193527491e3e334fb43e250effdf'
CDHASH = '6c84a145fb114600fb319ce1d8af403efdc51bdc322580bf27c29daf247a9679'
DRIVER = 'tests/isolated/board_mac_lesson.py'
FILES = (*release.HARNESS, DRIVER, 'tests/isolated/board_mac_student.py',
         'tests/isolated/board_seat_enrollment.py', 'tests/isolated/test_mac_seat_turnover.py',
         'tests/isolated/test_python_mac_desktop.py', 'tests/isolated/python_mac_desktop.mjs',
         'scripts/ide/demo-macos-seat.mjs')
IMAGES = ('board-A.png','board-B.png','score-1.png','score-2.png','score-3.png','score-4.png')


def digest(path):
    assert path.is_file() and path.resolve(strict=True) == path
    with path.open('rb') as stream:
        return file_digest(stream,'sha256').hexdigest()


def validate(record):
    _require(record['gui_sessions']==record['integrated_zsh']==record['empty_on_exit']==2
             and record['unique_receipts']==record['cross_checks']==4 and record['code_versions_a']==3
             and all(record[k] is True for k in ('fresh_starter','previous_path_absent',
                         'automatic_acceptance','portal_scores','dashboard_history')), 'IDE or course data mismatch')
    _require([(r['seat'],r['score'],r['previous_best']) for r in record['results']]==
             [('A',100,None),('A',60,100),('A',0,100),('B',100,None)], 'IDE score mismatch')
    expected = [('A','accepted',1,0,0),('A','graded',1,1,0),('A','graded',1,1,1),('A','graded',1,1,1),
                ('B','accepted',2,1,1),('B','graded',2,2,1)]
    _require(record['board']==[dict(seat=s,stage=k,accepted=a,submitted=p,missing=2-p,resubmitted=r,
                                    waiting=0,errors=0,published=p) for s,k,a,p,r in expected],
             'Instructor board mismatch')


def env():
    keep = ('PATH','HOME','LANG','USER','LOGNAME','TMPDIR','DOCKER_CONTEXT','DOCKER_CONFIG','XDG_RUNTIME_DIR')
    return dict({k:os.environ[k] for k in keep if k in os.environ}, NEXT_TELEMETRY_DISABLED='1',
                npm_config_offline='true',npm_config_userconfig=os.devnull,npm_config_audit='false',npm_config_fund='false')


def lesson(work, bundle):
    # Do not echo subprocess logs, which could include the private account and claim fields.
    proc = subprocess.run([sys.executable,'-IB',work/DRIVER,bundle],cwd=work,env=env(),timeout=600,
                          stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
    steps = [line for line in proc.stdout.decode(errors='replace').splitlines()
             if re.fullmatch(r'READY (?:faculty|enrolled|assignment|complete)|OBSERVED [AB] (?:accepted|graded) [1-6]'
                             r'|FAILED [a-z_]+\.py \d+ [A-Za-z]+',line)]
    print(' · '.join(steps), flush=True)
    _require(proc.returncode==0 and steps[-1:]==['READY complete'], 'Local Mac trial interrupted')
    shots = work/'screens'
    assert {p.name for p in shots.iterdir()} == {'class.json',*IMAGES}
    obs = json.loads(_read(shots/'class.json',16384))
    validate(obs)
    assert [r['capture'] for r in obs['results']]==list(IMAGES[2:])
    assert all(digest(shots/r['capture'])==r['sha256'] for r in obs['results'])
    return obs


def one(edition, candidate, bundle, output):
    from check_mac_pair import _signature, _size
    index = json.loads(_read(candidate/'portal/release.json',8192))['editions'][edition]
    archive = candidate/'portal'/index['file']
    source, info = release.read_archive(archive,index['zip_sha256'])
    files,count = release.packaged_files(source,info['wheel_sha256'])
    assert info['source_commit']==COMMIT and info['edition']==edition and _signature(bundle)==CDHASH
    harness = {p:_read(ROOT/p, 1<<20) for p in FILES}
    inputs = {**files,**harness}
    assert len(inputs)==len(files)+len(harness)
    with qa_run.attempt(output, candidate, preserve_busy=True, mac_classroom=True) as (work, report):
        release._stage(work,inputs)
        web = work/'web'
        release._run('npm ci',['npm','ci','--offline','--no-audit','--no-fund'],web,env())
        release._run('Next.js build',['npm','run','build'],web,env())
        assert (web/'.next/BUILD_ID').is_file()
        print('QA · '+edition+' Mac classroom',flush=True)
        obs = lesson(work,bundle)
        assert all((work/p).read_bytes()==raw for p,raw in inputs.items())
        assert all(_read(ROOT/p,1<<20)==raw for p,raw in harness.items())
        assert digest(archive)==index['zip_sha256'] and _signature(bundle)==CDHASH
        images = {}
        for name in IMAGES:
            raw = _read(work/'screens'/name, 1<<20)
            assert raw.startswith(b'\x89PNG\r\n\x1a\n') and raw.endswith(b'IEND\xaeB`\x82')
            _write(output/name,raw)
            pin = sha256(raw).hexdigest()
            assert digest(output/name)==pin
            images[name]=pin
        report.update(info, **obs, images=images, wheel_entries=count, passed=True, synthetic=True,
                      production_approved=False, local_https=True, google_signin=False, next_build=True,
                      mac_sha256=MAC, mac_cdhash=CDHASH, temporary_bytes=_size(work),
                      harness={k:sha256(v).hexdigest() for k,v in harness.items()})
    result = json.loads(_read(output/'summary.json',65536))
    _require(result==dict(report,scratch_removed=True) or result==dict(
        report,scratch_removed=False,retained_empty_directories=2),'Inspect retained scratch before proceeding')
    for stage in output.glob('work-*'):
        assert list(stage.iterdir())==[stage/'build'] and not any((stage/'build').iterdir())
    print('PASS · '+edition+' · 4 receipts, 2 empty seats',flush=True)
    return result


def run(media, output):
    from check_first_course_board import preflight
    from check_mac_pair import _signature, _size
    assert (sys.platform=='darwin' and platform.machine()=='arm64' and sys.version_info[:2]==(3,12)
            and sys.flags.isolated and sys.dont_write_bytecode and os.getuid()==os.geteuid()!=0)
    assert media==media.resolve(strict=True) and output==output.resolve() and not os.path.lexists(output)
    assert output.parent==ROOT/'build/ide-trials' and re.fullmatch('[a-zA-Z0-9_-]{1,32}',output.name)
    preflight()
    candidate=media/f'Autograde-Portal-Review-{COMMIT[:12]}'/'candidate'
    archive=media/'Autograde-IDE-Mac-0.5.42-49a917e7/Autograde IDE.app.zip'
    verify(candidate,CANDIDATE)
    assert digest(archive)==MAC
    trial=runpy.run_path(str(ROOT/'scripts/ide/check-python-mac-trial.py'))
    with exclusive_rehearsal():
        output.mkdir(mode=0o700)
        with stable_run.attempt(output/'shared',media) as (work,report):
            bundle=trial['unpack'](archive,MAC,work,'0.5.42')
            assert _signature(bundle)==CDHASH
            print('PASS · pinned Mac app',flush=True)
            for edition in ('standard','google'):
                one(edition,candidate,bundle,output/edition)
            verify(candidate,CANDIDATE)
            assert digest(archive)==MAC==digest(work/'pinned.zip') and _signature(bundle)==CDHASH
            report.update(passed=True,production_approved=False, synthetic=True,extractions=1,
                          mac_sha256=MAC, mac_cdhash=CDHASH, candidate_sha256=CANDIDATE,
                          temporary_bytes=_size(work), source_commit=COMMIT)
        assert json.loads(_read(output/'shared/summary.json',8192))==dict(report,scratch_removed=True)
        print('PASS · Mac extraction removed',flush=True)


def replay(media):
    """Validate retained, redacted evidence without loading the app, databases or test services."""
    folder = ROOT / 'docs/testing/assets/seat136'
    candidate = media / f'Autograde-Portal-Review-{COMMIT[:12]}' / 'candidate'
    verify(candidate, CANDIDATE)
    index = json.loads(_read(candidate / 'portal/release.json', 8192))
    shared = receipt(folder / 'shared')
    assert digest(media/'Autograde-IDE-Mac-0.5.42-49a917e7/Autograde IDE.app.zip') == MAC
    assert shared['source_commit'] == index['source_commit'] == COMMIT
    assert shared['candidate_sha256'] == CANDIDATE and shared['mac_cdhash'] == CDHASH
    assert shared['mac_sha256'] == MAC and shared['extractions'] == 1 and shared['synthetic'] is True
    for edition in ('standard', 'google'):
        path = folder / edition
        data = receipt(path, classroom=True)
        validate(data)
        item = index['editions'][edition]
        assert data['edition'] == edition and data['source_commit'] == COMMIT
        assert data['archive_sha256'] == item['zip_sha256'] and data['server_sha256'] == item['server_sha256']
        assert data['wheel_sha256'] == item['wheel_sha256'] and data['mac_cdhash'] == CDHASH
        assert data['mac_sha256'] == MAC and data['google_signin'] is False
        assert all(data[k] is True for k in ('next_build','local_https','synthetic'))
        assert data['harness'] == {name:digest(ROOT/name) for name in FILES}
        assert data['images'] == {name:digest(path/name) for name in IMAGES}
        assert [r['capture'] for r in data['results']] == list(IMAGES[2:])
        assert all(data['images'][r['capture']] == r['sha256'] for r in data['results'])
    guide = receipt(folder / 'guide')
    assert guide['guide_sha256'] == digest(ROOT / 'docs/guide/mac-course-board.html')
    assert guide['steps'] == 7 and guide['variants'] == 2 and guide['views'] == 16
    assert guide['external_requests'] == 0
    assert all(guide[k] is True for k in ('printer_layout','keyboard','offline',
                                         'invalidated_later_steps','cleared_on_reload'))
    assert receipt(folder/'guide-cleanup')['verified_replacement_sha256'] == guide['guide_sha256']
    print('Mac IDE 0.5.42 · 포털 두 판 · 제출 8건 · 좌석 정리 4회 · 점검표 기록 일치')


if __name__ == '__main__':
    if not __debug__:
        raise SystemExit('Assertions required')
    os.umask(0o077)
    parser=ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument('--media', type=_cli_path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--verify',action='store_true',help='Verify saved records without launching anything')
    mode.add_argument('--output',type=_cli_path,help='New directory under build/ide-trials for a real Mac run')
    options=parser.parse_args()
    if options.verify:
        replay(options.media)
    else:
        run(options.media, options.output)
