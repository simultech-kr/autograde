#!/bin/bash
# Diagnostic only, never an acceptance receipt. No host socket or host file mount.
set -euo pipefail
umask 077
cd "$HOME"
export LANG=C.UTF-8 TERM=dumb PYTHONUNBUFFERED=1
[[ $(id -u) == 1000 && -b /dev/vdb && -b /dev/vdc ]]
[[ "$(ls /sys/class/net)" == lo && "$(uname -m)" == "x86_64" ]]
[[ -z "$(docker image ls -q)" && -z "$(docker ps -aq)" ]]
test "$(df --output=avail -B1 /tmp | tail -1)" -ge 8589934592
kit="$HOME/media54/Autograde-Practice-R10.49.54-standard-ubuntu-amd64.pyz"
echo "DIAGNOSTIC BEGIN"
python3.12 -ISB "$kit" --preflight --json > pre.json
python3.12 -ISB -c 'import json; d=json.load(open("pre.json")); assert d["ok"] and d["code"]=="needs_grader"'
# Replay the signed-off inputs and baseline waits. No package is edited.
python3.12 -ISB - "$kit" 2>/dev/null <<'OUTER'
import os, runpy, sys, tempfile, subprocess, hashlib
from pathlib import Path

kit = Path(sys.argv[1])
assert hashlib.file_digest(kit.open("rb"), "sha256").hexdigest() == "62df139d1634b40832d674043080bc8b849b5fc5de15dfe02ad55267ae450bc9"
app = runpy.run_path(str(kit))
pack = app['PACK']
app['prerequisites']('amd64', kit, Path.cwd() / 'result')
with tempfile.TemporaryDirectory(prefix='ag-practice-', dir='/tmp') as tmp:
    work = Path(tmp)
    app['unpack'](kit, work, pack)
    env = dict(PATH=os.environ['PATH'], LANG='C.UTF-8', HOME=tmp, TMPDIR=tmp,
               PIP_CONFIG_FILE=os.devnull, NEXT_TELEMETRY_DISABLED='1', PYTHONDONTWRITEBYTECODE='1')
    app['station'](sys.executable, work, pack, env, '--verify-only')
    app['grader'](sys.executable, work, pack, env, '--verify-only')
    app['engine'](env)
    py = app['qa_python'](work, env)
    app['missing_image'](env, pack)
    app['grader'](py, work, pack, env, '--install')
    app['station'](py, work, pack, env)
    with tempfile.TemporaryDirectory(prefix='ag-tools-', dir='/tmp') as folder:
        path = work / 'station.pyz'
        runpy.run_path(str(path))['unpack'](path, Path(folder))
        # The original child is executed with its real flags. Only fixed event
        # names, timing, allowlisted traceback coordinates and the exit code leave it.
        subprocess.run([py, '-IB', '-c', r"""
import os,re,runpy,sys,tempfile,subprocess,time
from pathlib import Path
from contextlib import ExitStack

root,archive = map(Path, sys.argv[1:])
s = runpy.run_path(str(root / 'scripts/check_portal_classroom.py'))
target,members = s['installer'](archive,'standard')
env = s['check_station'](target,(root, Path.cwd(),archive.parent))
with tempfile.TemporaryDirectory(prefix='ag-station-', dir='/tmp') as temp:
    work=Path(temp)
    kits=work/'kits'
    kits.mkdir(mode=0o700)
    for name,body in members.items():
        s['receive']._write((work if name in (s['SETUP'],s['OPERATE']) else kits)/name,body)
    command = [sys.executable,'-IB', s['TRIAL'], '--release','54','--edition','standard','--kits',kits,
               '--tool',work/s['SETUP'],'--sha256',s['release'].SETUP_PIN,'--operations',work/s['OPERATE'],
               '--operations-sha256',s['release'].OPERATIONS_PIN,'--output',work/'verified.json']
    assert 'AG_QA_X86_TCG' not in env
    markers = {'standard · check':'check','standard · install':'install','standard · inspect':'inspect',
               'Fresh installation · MFA':'first_login','Fresh installation · course claim':'submission',
               'standard · same-path replacement':'replace','Recovered installation ·':'resubmit'}
    modules = {'check_setup_first_class.py','check_fast_classroom_upgrade.py','demo_python_class.py',
               'operations_round_trip.py','test_python_institution_install.py','test_python_dashboard_upgrade.py',
               'faculty_live.py','subprocess.py','client.py','socket.py','ssl.py','shutil.py','check_menu_fit_assets.py'}
    errors = {'TimeoutExpired','TimeoutError','RuntimeError','CalledProcessError','FileNotFoundError',
              'ValueError','AssertionError','OSError','SSLError','ConnectionError','ConnectionRefusedError',
              'RemoteDisconnected','HTTPError','JSONDecodeError','KeyError','PermissionError'}
    then=time.monotonic()
    def event(*parts):
        print('DIAG',int(time.monotonic()-then),*parts,flush=True)
    with subprocess.Popen(command, cwd=work, env=dict(env, HOME=temp, TMPDIR=temp), stdin=subprocess.DEVNULL,
                          stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) as child:
        for data in child.stderr:
            line=data.decode('utf-8','replace').rstrip()
            for prefix,key in markers.items():
                if line.startswith(prefix):
                    event('stage',key)
            loc=re.fullmatch(r'  File "([^"]+)", line ([0-9]{1,6}), in .*',line)
            if loc and Path(loc[1]).name in modules:
                event('at',Path(loc[1]).name,int(loc[2]))
            reason=line.partition(':')[0].split('.')[-1]
            if reason in errors:
                event('error',reason)
        status=child.wait()
    event('exit',status)
    if status == 0:
        s['receipt']((work/'verified.json').read_bytes(),'standard',target)
        event('matched')
""",folder,work/pack['installer']], cwd=work, env=env, stdin=subprocess.DEVNULL, check=True)
OUTER
test -z "$(docker ps -aq)"
test -z "$(find /tmp \( -name 'ag-practice-*' -o -name 'ag-tools-*' -o -name 'ag-station-*' -o -name 'ag-setup-*' -o -name 'ag-first-*' \) -print -quit)"
echo "DIAGNOSTIC END"
