"""Package a standalone classroom check using only the reviewed public student lab."""
from __future__ import annotations

import argparse
import ast
from base64 import b64encode
from hashlib import sha256
import gzip
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
STATIC = HERE / 'portal_field'
sys.path.insert(0, str(HERE))
try:
    import build_portal_delivery as delivery
finally:
    sys.path.pop(0)

RELEASE = "R10.39"
LAB = delivery.RELEASES[RELEASE]["student"]
RUNNER = HERE.parent / 'src/autograde/workshops/faculty/studio_runner.js'
RUNNER_HASH = '021e92bd62610d426ccff4f7cfd552ae3aa3f6004a69302a69c7850e6eb19388'


def _json(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(',', ':')).replace('<', r'\u003c')


def _pin(script):
    return "'sha256-" + b64encode(sha256(script.encode()).digest()).decode() + "'"


def _text(file):
    return delivery._read(file, 256 * 1024).decode().replace('\r\n', '\n')


def _page(name, code, /, *, bridge='', page=None, **fields):
    css = _text(STATIC / (name + '.css'))
    policy = ("default-src 'none'; form-action 'none'; connect-src 'none'; base-uri 'none'; "
              "style-src " + _pin(css) + "; script-src " + _pin(code))
    if bridge:
        if not bridge.startswith('<script>') or not bridge.endswith('</script>'):
            raise ValueError("실행 프레임을 확인하세요.")
        policy += " " + _pin(bridge[8:-9]) + " 'wasm-unsafe-eval'; frame-src 'self'; worker-src blob:"
    if page is None:
        page = _text(STATIC / (name + '.html'))
    for marker, text in dict(CSP=policy, STYLE=css, CODE=code, **fields).items():
        key = '@@' + marker + '@@'
        if page.count(key) != 1:
            raise ValueError('필수 영역을 확인하세요. ' + marker)
        page = page.replace(key, text)
    if page.count('<script>') != 1 or page.count('</style>') != 1:
        raise ValueError('화면 구성 파일을 확인하세요.')
    return page.encode()


def _runtime(raw):
    delivery._entry('student', raw, RELEASE)
    return _public_runtime(raw)


def _public_runtime(raw):
    """Project the runtime only, after the release-specific handout pin succeeds."""
    with ZipFile(BytesIO(raw)) as archive:
        page = archive.read('Autograde-Python-Lab.html')
    payload = page.split(b'<script type="application/json" id="data">')[1].split(b'</script>', 1)[0]
    data = json.loads(payload)
    return {k: data[k] for k in ('worker', 'bridge', 'assets', 'notices', 'version', 'pyodide')}


def _station_copy():
    # Reuse the station's Korean copy without importing a probe or any of its dependencies.
    source = ast.parse(_text(HERE / 'portal_station.py'))
    copy = {}
    for statement in source.body:
        if isinstance(statement, ast.Assign) and len(statement.targets) == 1:
            key = getattr(statement.targets[0], 'id', None)
            if key in {'LABELS', 'TIPS'}:
                copy[key] = ast.literal_eval(statement.value)
    if set(copy) != {'LABELS', 'TIPS'}:
        raise ValueError('실습실 연결 점검의 항목과 조치 문구를 확인하세요.')
    return _json(copy)


def render(raw):
    return _render(_runtime(raw))


def _render(lab, *, customize=None, isolated=False):
    runner = _text(RUNNER)
    if sha256(runner.encode()).hexdigest() != RUNNER_HASH:
        raise ValueError('점검용 실행기의 검토 버전을 확인하세요.')
    probes = _text(STATIC / 'probes.js')
    if isolated:
        scheduler = _text(RUNNER.with_name('case_runner.js'))
        frame, marker, _ = runner.partition('async function simulate(')
        sentinel = 'sys._autograde_desk_probe = True'
        if (sha256(scheduler.encode()).hexdigest() != 'ad088c651dcc29566a1faf6b7ef62455a14e51deda10eaebebbc4b62c1421064'
                or not marker or frame.count('function runBatch(') != 1 or probes.count(sentinel) != 1):
            raise ValueError('입력별 실행기와 점검 예제를 확인하세요.')
        runner = frame.replace('function runBatch(', 'function runOneInput(') + scheduler
        probes = probes.replace(sentinel, 'assert not hasattr(sys, "_autograde_desk_probe")\n' + sentinel)
    shared = '\n'.join(['function pythonProbes(data) {', runner, probes, 'return runChecks;', '}'])
    client = '\n'.join(['"use strict";', 'const data=JSON.parse(document.getElementById("runtime").textContent);',
                        shared, _text(STATIC / 'seat.js')])
    seat = _page('seat', client, bridge=lab['bridge'], RUNTIME=_json(lab))
    if seat.count(b'@@ROOM@@') != 1:
        raise ValueError('실습실 회차 설정을 확인하세요.')
    # Bind the template, including the runtime, to the hashed controller.
    # Check before decompression. The only substitution is a validated anonymous room.
    packed = BytesIO()
    with gzip.GzipFile(fileobj=packed, mode='wb', compresslevel=6, mtime=0) as stream:
        stream.write(seat)
    content = packed.getvalue()
    page = _text(STATIC / 'room.html')
    controller = {name: _text(STATIC / (name + '.js')) for name in ('network', 'model', 'readiness', 'room')}
    if customize:
        page = customize(page, controller)
    program = '\n'.join(['"use strict";', f'const TEMPLATE_HASH="{sha256(content).hexdigest()}";',
                         shared, f'const stationText={_station_copy()};', *controller.values()])
    return _page('room', program, page=page, bridge=lab['bridge'], NOTICES=_json(lab['notices']),
                 BUNDLE=b64encode(content).decode())


def build(lab, output):
    output = output.absolute()
    if output.suffix != '.html' or output.parent.resolve(strict=True) != output.parent or os.path.lexists(output):
        raise ValueError('기존 폴더 안에 새 HTML 경로를 지정하세요.')
    raw = render(delivery._read(lab.absolute(), LAB[1]))
    with os.fdopen(os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as file:
        file.write(raw)
    return dict(release=RELEASE, sha256=sha256(raw).hexdigest(), bytes=len(raw),
                public_lab_sha256=LAB[2], production_approved=False)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description='Python 수업용 오프라인 실습실 점검 화면 만들기')
    p.add_argument('--lab', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    try:
        print(json.dumps(build(args.lab, args.output)))
    except (OSError, ValueError) as error:
        p.error(str(error))
