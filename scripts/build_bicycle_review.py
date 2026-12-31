"""Compile the pinned institutional and desktop evaluation evidence, locally and offline."""
from __future__ import annotations

import argparse
from base64 import b64encode
from collections import Counter
import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import re
import sys
import tarfile
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import verify_bicycle_delivery as check

LABELS = {
    'mac-app': 'Mac 시연 앱',
    'standard/ubuntu-amd64': '표준판 · Ubuntu x86-64',
    'standard/macos-arm64': '표준판 · Mac ARM64',
    'google/ubuntu-amd64': 'Google 연동판 · Ubuntu x86-64',
    'google/macos-arm64': 'Google 연동판 · Mac ARM64',
}
APP_SOURCE = 'Contents/Resources/Room/Autograde-Institution-Python/source/'
PREFIX = 'Autograde-Institution-Python/source/'
CFG = ('web/package.json', 'web/package-lock.json', 'web/tsconfig.json', 'web/next.config.ts',
       'config/nginx-autograde-next.locations.conf.example',
       'config/nginx-autograde-portal.conf.example', 'release/Autograde-Python-Lab.zip')
GROUPS = {'npm': 69, 'npm-nested': 149, 'python': 22, 'server': 1, 'browser': 13,
          'mac-web': 15, 'mac-web-nested': 147, 'mac-browser': 13,
          'mac-grader': 125, 'mac-native': 39, 'mac-python': 35}
HERE = Path(__file__).resolve().parent
require = check.require


def digest(data):
    return sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + '\n').encode()


def inventory(archive, app, sizes):
    """All tar members, plus the service and web code that actually match the desktop build."""
    result = {}
    common = {p.removeprefix(APP_SOURCE) for p in app
              if p.startswith((APP_SOURCE+'src/autograde/', APP_SOURCE+'web/src/'))}
    backend = {p.removeprefix('src/') for p in common if p.startswith('src/')}
    require(len(backend) == sizes.backend and len(common) == sizes.backend + sizes.web,
            '공통 모듈을 모두 확인할 수 없습니다.')
    with tarfile.open(archive, 'r:gz') as tar:
        for member in tar:
            name = check.relative(member.name)
            require(member.isfile() and name not in result and member.size <= 32 << 20,
                    '기관 설치본에 확인되지 않은 항목이 있습니다.')
            data = tar.extractfile(member).read()
            result[name] = digest(data)
            if name.endswith('.whl'):
                with ZipFile(BytesIO(data)) as wheel:
                    names = [n for n in wheel.namelist() if n.startswith('autograde/')]
                    require(len(names) == sizes.backend and set(names) == backend, '서버 모듈 목록 불일치')
                    for item in names:
                        require(digest(wheel.read(item)) == app[APP_SOURCE + 'src/' + item], '앱과 휠이 다릅니다.')
    require(sum(n.endswith('.whl') for n in result) == 1,
            '공통 모듈을 모두 확인할 수 없습니다.')
    for name in (*common, *CFG):
        require(app[APP_SOURCE + name] == result[PREFIX + name], '공통 소스가 다릅니다.')
    return result


def _validate(rows, files):
    seen = set()
    keys = set()
    for row in rows:
        for field in ('group', 'name', 'version', 'origin', 'evidence', 'note', 'declared'):
            require(isinstance(row[field], str), '필수 텍스트 항목이 없습니다.')
        require(row['name'] and row['origin'] and re.fullmatch('[a-f0-9]{64}', row['evidence']),
                '구성품의 지문과 출처를 확인하세요.')
        for field in ('issues', 'targets', 'notices'):
            require(isinstance(row[field], list) and all(isinstance(x, str) and x for x in row[field]),
                    '목록이 올바르지 않습니다.')
        require(row['targets'] and set(row['targets']) <= LABELS.keys()
                and len(set(row['targets'])) == len(row['targets']), '적용 환경 불일치')
        key = (row['group'], row['name'], row['version'], row['origin'], row['evidence'], tuple(sorted(row['targets'])))
        require(key not in keys, '중복된 구성품 근거입니다.')
        keys.add(key)
        for path in row['notices']:
            require(path in files and files[path] and path == 'notices/' + digest(files[path]) + '.txt',
                    '고지 파일의 내용이나 이름이 다릅니다.')
            files[path].decode('utf-8')
            seen.add(path)
        row['flags'] = [key for key, miss in (
            ('notice', not row['notices']), ('version', not row['version']),
            ('review', bool(row['issues']))) if miss]
    require(seen == set(files), '연결되지 않은 파일이 있습니다.')
    for pos, row in enumerate(rows, 1):
        row['id'] = 'part-%04d' % pos
    counts = Counter(key for row in rows for key in row['targets'])
    require(Counter(row['group'] for row in rows) == GROUPS and len(seen) == 349, '구성품 또는 고지 누락')
    require(counts['mac-app'] == 374 and all(counts[key] == (241 if key.startswith('standard') else 249)
            for key in LABELS if key != 'mac-app'), '설치 기준별 행 수가 다릅니다.')


def lab_notices(resources, rows, files):
    def entries(data):
        return json.loads(data.partition(b'id="data">')[2].partition(b"</script>")[0])["notices"]

    source = resources / 'Room/Autograde-Institution-Python/source'
    with ZipFile(source / CFG[-1]) as z:
        stock = entries(z.read('Autograde-Python-Lab.html'))
    extra = json.loads((source / 'src/autograde/workshops/faculty/studio_notices.json').read_bytes())
    actual = entries((resources / 'Practice.html').read_bytes())
    require(len(stock) == 9 and len(extra) == 5 and stock + extra == actual, '실습 보충 고지 불일치')
    lines = ['Autograde Python · 학생용 브라우저 실습 고지 원문',
             '설치용 템플릿 9개와 학생용 보충 5개를 순서대로 대조했습니다.',
             '내부 검토용이며 전체 설치본의 재배포 조건은 별도 확인하세요.']
    indexes = []
    for n, item in enumerate(actual, 1):
        kind = '설치용 템플릿' if n <= len(stock) else '학생용 보충'
        text = item['text'].encode()
        pin = digest(text)
        key = 'notices/' + pin + '.txt'
        require(files.get(key) == text, '실습 고지 지문 불일치')
        match = [row for row in rows if key in row['notices'] and row['group'] in ('mac-browser', 'browser')]
        require(sorted(r['group'] for r in match) == ['browser', 'mac-browser'], '실습 고지 연결 오류')
        for row in match:
            row['note'] += f" {kind} 고지 {n}번."
        indexes.append(dict(title=item['title'], source=kind, notice=key, components=[r['id'] for r in match]))
        lines += ['', '=' * 64, f"{n}. {item['title']} · {kind}", item['url'], 'SHA-256 ' + pin, '', item['text']]
    return indexes, ('\n'.join(lines) + '\n').encode()


# Keep the reviewed release export and the standalone comparison in sync.
sbom = check.sbom


def safe_cell(value):
    return "'" + value if re.match(r'^[\s\ufeff]*[=+\-@]', value) else value


def export_csv(rows, labels=LABELS):
    output = StringIO(newline='')
    writer = csv.writer(output)
    writer.writerow(('검토 번호', '구분', '구성품', '버전', '적용 환경', '표기', '확인할 내용', '출처', '근거 SHA-256', '고지 원문', '비고'))
    for row in rows:
        fields = (row['id'], row['group'], row['name'], row['version'] or '미확인',
                  ' / '.join(labels[t] for t in row['targets']), row['declared'],
                  ' / '.join(row['issues']), row['origin'], row['evidence'], ' / '.join(row['notices']), row['note'])
        writer.writerow(map(safe_cell, fields))
    return output.getvalue().encode('utf-8-sig')


def follow_up(rows):
    output = StringIO(newline='')
    writer = csv.writer(output)
    writer.writerow(('구분', '구성품', '버전', '검토 번호', '배포 위치 수', '확인할 내용', '담당자', '처리 결과', '근거 문서', '검토일'))
    grouped = {}
    for row in rows:
        if not row['notices']:
            grouped.setdefault((row['name'], row['version']), []).append(row)
    for (name, version), items in sorted(grouped.items()):
        own = items[0]['group'] == 'server'
        task = ('기관에 제공할 소스와 실행 파일의 범위 확인' if own else
                '각 배포 위치에 해당하는 버전의 저작권 고지와 사용 조건 원문 대조')
        writer.writerow(map(safe_cell, ('자체 서버' if own else '외부 구성품', name, version,
                                     ' / '.join(item['id'] for item in items), str(len(items)),
                                     task, '', '', '', '')))
    return output.getvalue().encode('utf-8-sig')


# Frozen text from previous internal handoffs. Never import or
# run these bytes here. Adding a pair to the latest verifier must not modify
# any previously issued review archive or require the old output folders.
PRIOR_VERIFIERS = {
    ('1.5.0', 'R10.49.36'): '13a45983af3e67adeead14c3c550feee89f6a8d66d70eccafd10da9135793eba',
    ('1.6.0', 'R10.49.37'): '86841627790e2347d638576536d4bc2dfb7d1203cbf773d58bd411abe0b3d8da',
    ('1.7.0', 'R10.49.38'): '10e0184b25335ff0e46b7595d990488aa22e1665126791e73e0847db12591d90',
    ('1.8.0', 'R10.49.39'): '06172edbcef03f695b244246448ddc8a0f8c261ffada7f2ef70e1675cfad1f79',
    ('1.9.0', 'R10.49.40'): '6601d0e5d2c3539b749a6cd24168e89a5dd16e3a327726aaa06742de13659f7f',
    ('1.10.0', 'R10.49.41'): '10ecc9d4a45ae490558cb8a634ef3efe81088093de04f1740bf12cc730fbd9fe',
    ('1.11.0', 'R10.49.43'): 'd338a10a05a8c01c94910ebe90bb0d5b66cab3b95928f9eb97d2739c9eec97a5',
}


def verifier(version):
    if version in PRIOR_VERIFIERS:
        name = version[0].removesuffix('.0') + '-' + version[1] + '.py'
        with ZipFile(HERE / 'distribution_inputs/bicycle-verifiers.zip') as archive:
            text = archive.read(name)
        require(digest(text) == PRIOR_VERIFIERS[version], '기존 검증기 파일이 변경됐습니다.')
        return text
    require(version == check.QUIZ_RELEASE, '지원하는 검증기를 확인하세요.')
    return (HERE / 'verify_bicycle_delivery.py').read_bytes()


def release_text(filename, report):
    version = report['mac_version'], report['release']
    require(version in check.PAIRS.values(), '등록된 검토 버전이 아닙니다.')
    sizes = check.SIZES[version]
    text = (HERE / filename).read_text(encoding='utf-8')
    if version in check.FACULTY_RELEASES:
        scope = ("Mac 앱의 교수자 시연 자료 6개는 부분 구성품 목록에서 Mac 앱의 하위 파일로 확인할 수 있습니다. "
                 "시연 실습과 학생용 내려받기 자료가 같은 실행 환경과 고지 14개를 사용하는지 대조했습니다. "
                 "수업용 예제는 다를 수 있습니다. 교수자용 자료에는 정답이 포함되어 있습니다.")
        if version == check.SECTION_RELEASE:
            scope += (" 분반 수업 전용 파일 7개와 두 수업의 점검 기록을 대조했습니다. "
                      "빠른 시연에 표시한 동시 제출 실측은 이전 기관판 R10.49.39에서 수집했습니다. "
                      "R10.49.40의 성능은 설치할 장비에서 별도로 확인하세요.")
        elif version in check.PRACTICE_RELEASES:
            shared = 370 if version == check.QUIZ_RELEASE else 367
            scope += (" 첫 수업 안내 파일과 분반 수업 전용 파일 7개를 확인했습니다. "
                      f"앱과 두 기관판에서 공통 수업 파일 {shared}개를 대조했습니다. "
                      "빠른 시연의 동시 제출 기록은 이전 기관판 R10.49.40을 Ubuntu ARM64 가상 머신에서 시험한 결과입니다. "
                      "첫 수업 안내의 40명 시험은 개발용 Mac의 모의 계정으로 진행했습니다. "
                      f"{version[1]}의 수업 규모와 응답 시간은 실제 설치 장비와 수업망에서 확인하세요.")
        if version in check.WORKBOOK_RELEASES:
            scope = scope.replace("시연 자료 6개", "시연 자료 9개")
            scope += (" 수업 묶음의 기본 세 문제와 등록용 파일, 바로가기와 채점 점검 기록을 확인했습니다. "
                      "교수자용 ZIP은 학생에게 배포하지 마세요.")
        if version == check.QUIZ_RELEASE:
            scope += (" 교수자와 학생 화면을 전환하는 파일 2개를 확인했습니다. "
                      "R10.49.43에서 사용한 오프라인 교수자 자료의 문제 22개가 이번 수업 서버의 예제와 일치합니다. "
                      "교수자용 자료와 서버에는 정답과 비공개 테스트가 포함됩니다.")
        if version in check.PRACTICE_RELEASES:
            scope += f" 별도로 받은 Python-Class.html을 앱의 시연 자료와 대조할 때는 SHA-256 {check.TOUR_SHA256}을 확인하세요."
        if filename == 'bicycle_review.md':
            text += '\n' + scope + ' 전체 의존성 검토와 상용 배포 승인은 남아 있습니다.\n'
        elif filename == 'bicycle_review.html':
            anchor = '<p id="totals"></p>'
            require(text.count(anchor) == 1, '검토 범위 표시 위치를 확인하세요.')
            text = text.replace(anchor, '<p>' + scope + '</p>' + anchor)
    return (text
            .replace('%%APP_COUNT%%', f'{sizes.mac:,}').replace('%%STANDARD_COUNT%%', f'{sizes.standard:,}')
            .replace('%%GOOGLE_COUNT%%', f'{sizes.google:,}')
            .replace('%%MAC%%', version[0].removesuffix('.0')).replace('%%SERVER%%', version[1]))


def render(report):
    template = release_text('bicycle_review.html', report)
    if (report['mac_version'], report['release']) in check.FACULTY_RELEASES:
        # On file:// Chrome ignores download on links to local JSON and
        # Markdown, replacing the open review. Offer the exact bytes inline
        # so downloading does not discard the current search or filters.
        for name, media, content in (
            ('software.cdx.json', 'application/json', encode(sbom(report))),
            ('README.md', 'text/markdown', release_text('bicycle_review.md', report).encode()),
        ):
            anchor = f'href="{name}" download'
            require(template.count(anchor) == 1, '검토 자료 다운로드 링크를 확인하세요.')
            source = b64encode(content).decode('ascii')
            template = template.replace(anchor, f'href="data:{media};base64,{source}" download="{name}"')
    script = (HERE / 'bicycle_review.js').read_text(encoding='utf-8')
    data = json.dumps(report, ensure_ascii=True, separators=(',',':')).replace('<', r'\u003c')
    body = 'const inventory=' + data + ';\n' + script
    pin = b64encode(sha256(body.encode()).digest()).decode()
    require('</script' not in body.lower(), '화면 데이터가 올바르지 않습니다.')
    return template.replace('%%CSP%%', pin).replace('%%APP%%', body).encode()


def manifest(files):
    return ''.join(f'{digest(data)}  {name}\n' for name, data in sorted(files.items())).encode()


def collect(mac: Path, institution: Path, reference: Path):
    artifacts, (mac_version, release), pins = check.compare_releases(mac, institution)
    sizes = check.SIZES[mac_version, release]
    app = check.compare_app(mac, sizes.mac)
    check.verify_folder(reference, pins['reference'])
    inventories = {'mac-app': app}
    for edition in sizes.servers:
        inventories[edition] = inventory(institution/'server'/(edition+'.tar.gz'), app, sizes)
    require({k: len(v) for k,v in inventories.items()} == sizes.files, '배포 파일 개수 불일치')
    resources = mac / check.APP / 'Contents/Resources'
    from scripts import bicycle_native_review, bicycle_server_review, bicycle_web_review
    files = {}
    rows = []
    for module, args in ((bicycle_server_review, (institution, reference)),
                         (bicycle_web_review, (resources, reference)),
                         (bicycle_native_review, (resources,))):
        rows.extend(module.collect(*args, files))
    _validate(rows, files)
    require(not any(s in encode(rows) for s in (b'/Users/', b'/private/var/', b'/home/')),
            '자료에 빌드 장비의 로컬 경로가 들어 있습니다.')
    notices, text = lab_notices(resources, rows, files)
    labels = {**LABELS, 'mac-app': 'Mac 시연 앱 ' + mac_version.removesuffix('.0')}
    report = dict(schema='autograde.bicycle-review.v1', release=release, mac_version=mac_version,
                  production_approved=False, license_review_complete=False, complete_sbom=False,
                  components=rows, labels=labels, artifacts=artifacts,
                  file_counts={k: len(v) for k,v in inventories.items()}, notice_count=len(files),
                  lab_notices=notices, pinned_inputs={
                      **pins,
                      'mac-trial-setup': bicycle_native_review.demo.PINS[bicycle_native_review.demo.SETUP],
                      'mac-web-offline': bicycle_web_review.runtime.ARCHIVE,
                  })
    versions = mac_version, release
    if versions in check.FACULTY_RELEASES:
        report['faculty'] = check.faculty_inputs(mac, app, versions)
    if versions in check.SECTION_BUILDS:
        report['sections'] = check.section_inputs(mac, app, versions)
    if versions in check.PRACTICE_RELEASES:
        report['practice'] = check.practice_inputs(mac, app, inventories, versions)
    if versions in check.WORKBOOK_RELEASES:
        report['workbook'] = check.workbook_inputs(mac, app, versions)
    files['lab-notices.txt'] = text
    for edition, entries in inventories.items():
        files[f'inventory/{edition}.json'] = encode(entries)
    files.update({'review.json': encode(report), 'software.cdx.json': encode(sbom(report)),
                  'components.csv': export_csv(rows, labels), 'follow-up.csv': follow_up(rows),
                  'START.html': render(report),
                  'verify.py': verifier((mac_version, release)),
                  'README.md': release_text('bicycle_review.md', report).encode()})
    files['SHA256SUMS'] = manifest(files)
    return files


def publish(files, output):
    """Stage the whole handoff in a private directory, without replacing a prior delivery."""
    output = output.absolute()
    archive = output.with_name(output.name + '.zip')
    require(not os.path.lexists(output) and not os.path.lexists(archive), '새 출력 경로를 지정하세요.')
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        root = Path(tmp)/'review'
        tmpzip = Path(tmp)/'review.zip'
        with ZipFile(tmpzip, 'x') as z:
            for name, data in sorted(files.items()):
                path = root / check.relative(name)
                path.parent.mkdir(exist_ok=True, parents=True, mode=0o700)
                path.write_bytes(data)
                info = ZipInfo(name, date_time=(2026, 12, 26, 0, 0, 0))
                info.external_attr = 0o100600 << 16
                z.writestr(info, data, compress_type=ZIP_DEFLATED, compresslevel=9)
        with ZipFile(tmpzip) as z:
            require(z.namelist() == sorted(files) and all(z.read(p) == data for p,data in files.items()),
                    'ZIP을 다시 읽을 수 없습니다.')
        check.verify_folder(root, digest(files['SHA256SUMS']))
        os.link(tmpzip, archive)
        try:
            root.rename(output)
        except BaseException:
            archive.unlink()
            raise
    return {'manifest_sha256': digest(files['SHA256SUMS']), 'zip_sha256': check.fingerprint(archive),
            'files': len(files), 'production_approved': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('mac', 'installation', 'reference', 'output'):
        parser.add_argument('--'+arg, type=Path, required=True)
    args = parser.parse_args()
    require(__debug__ and sys.flags.isolated and sys.dont_write_bytecode, 'python -IB로 실행하세요.')
    result = publish(collect(args.mac, args.installation, args.reference), args.output)
    print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
